"""Reference FastAPI backend fixing CORS, WAL concurrency, FTS5 safety, probes, and sub-path SPA."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_allowed_origins, get_auto_init, get_db_path
from .db import build_safe_fts_query, check_readiness, get_conn, init_db, run_with_retry
from .models import ArticleCreate, ArticleUpdate

DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalize_tags(tags: list[str]) -> str:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in tags:
        t = raw.strip().lower()
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return ",".join(cleaned)


def _row_to_dict(row, snippet: str | None = None) -> dict:
    tags = [t for t in (row["tags"] or "").split(",") if t]
    out = {
        "id": int(row["id"]),
        "title": row["title"],
        "summary": row["summary"],
        "content": row["content"],
        "category": row["category"],
        "tags": tags,
        "updated_at": row["updated_at"],
    }
    if snippet is not None:
        out["snippet"] = snippet
    return out


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if get_auto_init():
        init_db(get_db_path())
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="Team KB Search Service (Reference)", version="1.0.0", lifespan=lifespan)

    allowed = get_allowed_origins()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
        max_age=600,
    )

    @application.get("/healthz")
    def healthz():
        return {"status": "alive"}

    @application.get("/readyz")
    def readyz():
        ok, payload = check_readiness(get_db_path())
        return JSONResponse(status_code=200 if ok else 503, content=payload)

    @application.get("/api/meta")
    def get_meta():
        conn = get_conn(get_db_path())
        try:
            rows = conn.execute("SELECT category, tags FROM articles").fetchall()
            cats = sorted({r["category"] for r in rows if r["category"]})
            tags = sorted({t for r in rows for t in (r["tags"] or "").split(",") if t})
            return {"categories": cats, "tags": tags, "total_articles": len(rows)}
        finally:
            conn.close()

    @application.get("/api/articles")
    def list_articles(
        q: str = Query(default=""),
        tag: str = Query(default=""),
        category: str = Query(default=""),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        db_path = get_db_path()
        query_raw = q.strip()
        tag_val = tag.strip().lower()
        cat_val = category.strip()

        def _exec() -> dict:
            conn = get_conn(db_path)
            try:
                clauses: list[str] = []
                params: list = []
                if cat_val:
                    clauses.append("a.category = ?")
                    params.append(cat_val)
                if tag_val:
                    clauses.append("(',' || LOWER(a.tags) || ',') LIKE ? ESCAPE '\\'")
                    params.append(f"%,{_like_escape(tag_val)},%")

                if not query_raw:
                    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                    total = int(conn.execute(f"SELECT COUNT(*) FROM articles a {where}", params).fetchone()[0])
                    rows = conn.execute(
                        f"SELECT a.* FROM articles a {where} ORDER BY a.id DESC LIMIT ? OFFSET ?",
                        [*params, limit, offset],
                    ).fetchall()
                    return {
                        "items": [_row_to_dict(r, r["summary"] or r["content"][:140]) for r in rows],
                        "total": total,
                        "limit": limit,
                        "offset": offset,
                        "query": query_raw,
                    }

                # First use safe LIKE when punctuation-sensitive substrings (C++, quotes, apostrophes) are present,
                # or combine FTS5 tokenized matching with exact substring fallback for CJK/symbol accuracy.
                has_special = any(ch in query_raw for ch in "+#'\"-.:/\\")
                has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in query_raw)
                fts_q = build_safe_fts_query(query_raw)

                if not has_special and not has_cjk and fts_q:
                    where_parts = ["articles_fts MATCH ?", *clauses]
                    where = f"WHERE {' AND '.join(where_parts)}"
                    total = int(
                        conn.execute(
                            f"SELECT COUNT(*) FROM articles a JOIN articles_fts f ON a.id = f.rowid {where}",
                            [fts_q, *params],
                        ).fetchone()[0]
                    )
                    rows = conn.execute(
                        f"""
                        SELECT a.*, snippet(articles_fts, 2, '[', ']', '...', 24) AS snip
                        FROM articles a
                        JOIN articles_fts f ON a.id = f.rowid
                        {where}
                        ORDER BY bm25(articles_fts), a.id DESC
                        LIMIT ? OFFSET ?
                        """,
                        [fts_q, *params, limit, offset],
                    ).fetchall()
                    if total > 0:
                        return {
                            "items": [_row_to_dict(r, r["snip"] or r["summary"]) for r in rows],
                            "total": total,
                            "limit": limit,
                            "offset": offset,
                            "query": query_raw,
                        }

                # Exact substring match (case-insensitive) for CJK, C++, "wal-mode", O'Reilly, or zero-FTS fallback.
                # Strip surrounding quotes if user wrapped a phrase.
                needle = query_raw.strip('"').strip("'")
                like_val = f"%{_like_escape(needle)}%"
                where_parts = [
                    "(LOWER(a.title) LIKE LOWER(?) ESCAPE '\\' OR LOWER(a.summary) LIKE LOWER(?) ESCAPE '\\' OR LOWER(a.content) LIKE LOWER(?) ESCAPE '\\' OR LOWER(a.tags) LIKE LOWER(?) ESCAPE '\\')",
                    *clauses,
                ]
                where = f"WHERE {' AND '.join(where_parts)}"
                match_params = [like_val, like_val, like_val, like_val, *params]
                total = int(conn.execute(f"SELECT COUNT(*) FROM articles a {where}", match_params).fetchone()[0])
                rows = conn.execute(
                    f"SELECT a.* FROM articles a {where} ORDER BY a.id DESC LIMIT ? OFFSET ?",
                    [*match_params, limit, offset],
                ).fetchall()
                return {
                    "items": [_row_to_dict(r, r["summary"] or r["content"][:140]) for r in rows],
                    "total": total,
                    "limit": limit,
                    "offset": offset,
                    "query": query_raw,
                }
            finally:
                conn.close()

        return run_with_retry(_exec)

    @application.get("/api/articles/{article_id}")
    def get_article(article_id: int):
        conn = get_conn(get_db_path())
        try:
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Article not found")
            return _row_to_dict(row)
        finally:
            conn.close()

    @application.post("/api/articles", status_code=201)
    def create_article(payload: ArticleCreate):
        title = payload.title.strip()
        content = payload.content.strip()
        if not title or not content:
            raise HTTPException(status_code=422, detail="title and content must not be blank")
        tags_str = _normalize_tags(payload.tags)
        ts = _now_iso()

        def _exec() -> dict:
            conn = get_conn(get_db_path())
            try:
                cur = conn.execute(
                    "INSERT INTO articles(title, summary, content, category, tags, updated_at) VALUES (?,?,?,?,?,?)",
                    (title, payload.summary.strip(), content, payload.category.strip() or "general", tags_str, ts),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM articles WHERE id = ?", (cur.lastrowid,)).fetchone()
                return _row_to_dict(row)
            finally:
                conn.close()

        return run_with_retry(_exec)

    @application.put("/api/articles/{article_id}")
    def update_article(article_id: int, payload: ArticleUpdate):
        def _exec() -> dict:
            conn = get_conn(get_db_path())
            try:
                existing = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
                if not existing:
                    raise HTTPException(status_code=404, detail="Article not found")
                title = payload.title.strip() if payload.title is not None else existing["title"]
                content = payload.content.strip() if payload.content is not None else existing["content"]
                if not title or not content:
                    raise HTTPException(status_code=422, detail="title and content must not be blank")
                tags_val = _normalize_tags(payload.tags) if payload.tags is not None else existing["tags"]
                cat_val = payload.category.strip() if payload.category is not None else existing["category"]
                sum_val = payload.summary.strip() if payload.summary is not None else existing["summary"]
                conn.execute(
                    "UPDATE articles SET title=?, summary=?, content=?, category=?, tags=?, updated_at=? WHERE id=?",
                    (title, sum_val, content, cat_val or "general", tags_val, _now_iso(), article_id),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
                return _row_to_dict(row)
            finally:
                conn.close()

        return run_with_retry(_exec)

    @application.delete("/api/articles/{article_id}")
    def delete_article(article_id: int):
        def _exec() -> dict:
            conn = get_conn(get_db_path())
            try:
                cur = conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
                conn.commit()
                if cur.rowcount == 0:
                    raise HTTPException(status_code=404, detail="Article not found")
                return {"deleted": True, "id": article_id}
            finally:
                conn.close()

        return run_with_retry(_exec)

    if DIST_DIR.is_dir():
        assets_dir = DIST_DIR / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @application.get("/{full_path:path}")
        def spa_fallback(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            root_resolved = DIST_DIR.resolve()
            candidate = (root_resolved / full_path).resolve()
            try:
                candidate.relative_to(root_resolved)
                if full_path and candidate.is_file():
                    headers = {"Cache-Control": "public, max-age=31536000, immutable"} if "assets" in candidate.parts else {}
                    return FileResponse(str(candidate), headers=headers)
            except ValueError:
                pass
            return FileResponse(str(root_resolved / "index.html"), headers={"Cache-Control": "no-cache"})

    return application


app = create_app()
