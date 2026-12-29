"""Initial broken FastAPI app (reproduces CORS, WAL, FTS5, and probe bugs)."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import AUTO_INIT, DB_PATH
from .db import get_conn, init_db
from .models import ArticleCreate, ArticleUpdate

DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_dict(row, snippet: str | None = None) -> dict:
    tags = [t for t in (row["tags"] or "").split(",") if t]
    out = {
        "id": row["id"],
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if AUTO_INIT:
        init_db(DB_PATH)
    yield


app = FastAPI(title="Team KB Search (Workspace - Broken)", lifespan=lifespan)

# BUG 1: wildcard origin combined with allow_credentials=True
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
def healthz():
    return {"status": "alive"}


@app.get("/readyz")
def readyz():
    # BUG 4: always returns 200 without verifying DB/WAL/FTS5
    return {"status": "ok"}


@app.get("/api/meta")
def get_meta():
    conn = get_conn(DB_PATH)
    try:
        rows = conn.execute("SELECT category, tags FROM articles").fetchall()
        cats = sorted({r["category"] for r in rows})
        tags = sorted({t for r in rows for t in (r["tags"] or "").split(",") if t})
        return {"categories": cats, "tags": tags, "total_articles": len(rows)}
    finally:
        conn.close()


@app.get("/api/articles")
def list_articles(
    q: str = Query(default=""),
    tag: str = Query(default=""),
    category: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    conn = get_conn(DB_PATH)
    try:
        clauses: list[str] = []
        params: list = []
        if q.strip():
            # BUG 3b: raw FTS5 match crashes on C++, quotes, or dashes
            rows = conn.execute(
                """
                SELECT a.* FROM articles a
                JOIN articles_fts f ON a.id = f.rowid
                WHERE articles_fts MATCH ?
                ORDER BY a.id DESC LIMIT ? OFFSET ?
                """,
                (q.strip(), limit, offset),
            ).fetchall()
            return {
                "items": [_row_to_dict(r) for r in rows],
                "total": len(rows),
                "limit": limit,
                "offset": offset,
                "query": q,
            }
        if category.strip():
            clauses.append("category = ?")
            params.append(category.strip())
        if tag.strip():
            clauses.append("(',' || tags || ',') LIKE ?")
            params.append(f"%,{tag.strip()},%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = conn.execute(f"SELECT COUNT(*) FROM articles {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM articles {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return {
            "items": [_row_to_dict(r) for r in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
            "query": q,
        }
    finally:
        conn.close()


@app.get("/api/articles/{article_id}")
def get_article(article_id: int):
    conn = get_conn(DB_PATH)
    try:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Article not found")
        return _row_to_dict(row)
    finally:
        conn.close()


@app.post("/api/articles", status_code=201)
def create_article(payload: ArticleCreate):
    conn = get_conn(DB_PATH)
    try:
        tags_str = ",".join(dict.fromkeys(t.strip() for t in payload.tags if t.strip()))
        cur = conn.execute(
            "INSERT INTO articles(title, summary, content, category, tags, updated_at) VALUES (?,?,?,?,?,?)",
            (payload.title.strip(), payload.summary.strip(), payload.content.strip(), payload.category.strip(), tags_str, _now_iso()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


@app.put("/api/articles/{article_id}")
def update_article(article_id: int, payload: ArticleUpdate):
    conn = get_conn(DB_PATH)
    try:
        existing = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Article not found")
        tags_val = (
            ",".join(dict.fromkeys(t.strip() for t in payload.tags if t.strip()))
            if payload.tags is not None
            else existing["tags"]
        )
        conn.execute(
            "UPDATE articles SET title=?, summary=?, content=?, category=?, tags=?, updated_at=? WHERE id=?",
            (
                payload.title.strip() if payload.title is not None else existing["title"],
                payload.summary.strip() if payload.summary is not None else existing["summary"],
                payload.content.strip() if payload.content is not None else existing["content"],
                payload.category.strip() if payload.category is not None else existing["category"],
                tags_val,
                _now_iso(),
                article_id,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


@app.delete("/api/articles/{article_id}")
def delete_article(article_id: int):
    conn = get_conn(DB_PATH)
    try:
        cur = conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Article not found")
        return {"deleted": True, "id": article_id}
    finally:
        conn.close()


if DIST_DIR.is_dir():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        candidate = (DIST_DIR / full_path).resolve()
        if candidate.is_file() and str(candidate).startswith(str(DIST_DIR.resolve())):
            return FileResponse(str(candidate))
        return FileResponse(str(DIST_DIR / "index.html"))
