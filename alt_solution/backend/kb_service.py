"""Alternative valid implementation with completely different internal layout.

Uses a single-module FastAPI service, custom Starlette ASGI CORS middleware,
a standalone thread-locked SQLite repository class, and explicit LIKE+FTS5 hybrid search.
Proves the black-box verifier does not bind to reference/ internal symbols or file structure.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


class CustomAllowlistCORS:
    """Pure ASGI CORS middleware enforcing ALLOWED_ORIGINS allowlist."""

    def __init__(self, app: ASGIApp):
        self.app = app
        raw = os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8080,http://localhost:5173")
        self.origins = {p.strip().rstrip("/") for p in raw.split(",") if p.strip() and p.strip() != "*"}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin", "").rstrip("/")
        allowed = origin in self.origins

        if scope["method"] == "OPTIONS" and headers.get("access-control-request-method"):
            resp_headers: dict[str, str] = {"Vary": "Origin"}
            if allowed:
                resp_headers.update(
                    {
                        "Access-Control-Allow-Origin": origin,
                        "Access-Control-Allow-Credentials": "true",
                        "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
                        "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Requested-With",
                        "Access-Control-Max-Age": "600",
                    }
                )
            await JSONResponse({"ok": True}, status_code=200 if allowed else 403, headers=resp_headers)(scope, receive, send)
            return

        async def send_wrapper(message):
            if message["type"] == "http.response.start" and origin:
                mut = MutableHeaders(scope=message)
                mut.add_vary_header("Origin")
                if allowed:
                    mut["Access-Control-Allow-Origin"] = origin
                    mut["Access-Control-Allow-Credentials"] = "true"
            await send(message)

        await self.app(scope, receive, send_wrapper)


class KBRepo:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()

    def connect(self, ro: bool = False) -> sqlite3.Connection:
        if ro:
            c = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, timeout=6.0, check_same_thread=False)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(str(self.path), timeout=6.0, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=6000;")
        c.execute("PRAGMA foreign_keys=ON;")
        if not ro:
            c.execute("PRAGMA journal_mode=WAL;")
            c.execute("PRAGMA synchronous=NORMAL;")
        return c

    def bootstrap(self) -> None:
        with self._lock:
            c = self.connect()
            try:
                c.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS articles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        summary TEXT NOT NULL DEFAULT '',
                        content TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'general',
                        tags TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL
                    );
                    CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
                        title, summary, content, tags,
                        content='articles', content_rowid='id'
                    );
                    CREATE TRIGGER IF NOT EXISTS articles_ai AFTER INSERT ON articles BEGIN
                        INSERT INTO articles_fts(rowid, title, summary, content, tags)
                        VALUES (new.id, new.title, new.summary, new.content, new.tags);
                    END;
                    CREATE TRIGGER IF NOT EXISTS articles_ad AFTER DELETE ON articles BEGIN
                        INSERT INTO articles_fts(articles_fts, rowid, title, summary, content, tags)
                        VALUES ('delete', old.id, old.title, old.summary, old.content, old.tags);
                    END;
                    CREATE TRIGGER IF NOT EXISTS articles_au AFTER UPDATE ON articles BEGIN
                        INSERT INTO articles_fts(articles_fts, rowid, title, summary, content, tags)
                        VALUES ('delete', old.id, old.title, old.summary, old.content, old.tags);
                        INSERT INTO articles_fts(rowid, title, summary, content, tags)
                        VALUES (new.id, new.title, new.summary, new.content, new.tags);
                    END;
                    """
                )
                c.commit()
            finally:
                c.close()

    def readiness(self) -> tuple[bool, dict]:
        if not self.path.exists():
            return False, {"status": "not_ready", "reason": "missing_db", "journal_mode": None, "fts_ready": False}
        try:
            c = self.connect(ro=True)
            try:
                jm = str(c.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
                objs = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')").fetchall()}
                if "articles" not in objs or "articles_fts" not in objs:
                    return False, {"status": "not_ready", "reason": "missing_tables", "journal_mode": jm, "fts_ready": "articles_fts" in objs}
                cnt = int(c.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
                c.execute("SELECT rowid FROM articles_fts LIMIT 1").fetchall()
                if jm != "wal":
                    return False, {"status": "not_ready", "reason": "not_wal", "journal_mode": jm, "fts_ready": True}
                return True, {"status": "ready", "journal_mode": jm, "fts_ready": True, "article_count": cnt}
            finally:
                c.close()
        except sqlite3.Error:
            return False, {"status": "not_ready", "reason": "sqlite_error", "journal_mode": None, "fts_ready": False}


def _repo() -> KBRepo:
    return KBRepo(Path(os.getenv("KB_DB_PATH", "data/kb.db")))


class CreateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1, max_length=20000)
    category: str = Field(default="general", min_length=1, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=20)


class UpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    tags: list[str] | None = Field(default=None, max_length=20)


def _fmt(row) -> dict:
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "summary": row["summary"],
        "content": row["content"],
        "category": row["category"],
        "tags": [t for t in (row["tags"] or "").split(",") if t],
        "updated_at": row["updated_at"],
        "snippet": row["summary"] or row["content"][:140],
    }


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("KB_AUTO_INIT", "1").strip() != "0":
        _repo().bootstrap()
    yield


app = FastAPI(title="KB Alt Implementation", lifespan=lifespan)
app.add_middleware(CustomAllowlistCORS)


@app.get("/healthz")
def healthz():
    return {"status": "alive"}


@app.get("/readyz")
def readyz():
    ok, info = _repo().readiness()
    return JSONResponse(status_code=200 if ok else 503, content=info)


@app.get("/api/meta")
def meta():
    c = _repo().connect()
    try:
        rows = c.execute("SELECT category, tags FROM articles").fetchall()
        return {
            "categories": sorted({r["category"] for r in rows if r["category"]}),
            "tags": sorted({t for r in rows for t in (r["tags"] or "").split(",") if t}),
            "total_articles": len(rows),
        }
    finally:
        c.close()


@app.get("/api/articles")
def search_articles(
    q: str = Query(default=""),
    tag: str = Query(default=""),
    category: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    c = _repo().connect()
    try:
        where: list[str] = []
        args: list = []
        if category.strip():
            where.append("category = ?")
            args.append(category.strip())
        if tag.strip():
            where.append("(',' || LOWER(tags) || ',') LIKE ? ESCAPE '\\'")
            args.append(f"%,{_esc(tag.strip().lower())},%")
        needle = q.strip().strip('"').strip("'")
        if needle:
            if re.fullmatch(r"[A-Za-z0-9\s]+", needle):
                fts = " AND ".join(f'"{t}"*' for t in needle.split()[:10])
                hits = c.execute(
                    f"SELECT a.* FROM articles a JOIN articles_fts f ON a.id=f.rowid WHERE articles_fts MATCH ? {'AND ' + ' AND '.join(where) if where else ''} ORDER BY a.id DESC",
                    [fts, *args],
                ).fetchall()
                if hits:
                    return {"items": [_fmt(r) for r in hits[offset:offset + limit]], "total": len(hits), "limit": limit, "offset": offset, "query": q}
            lk = f"%{_esc(needle)}%"
            where.append("(LOWER(title) LIKE LOWER(?) ESCAPE '\\' OR LOWER(summary) LIKE LOWER(?) ESCAPE '\\' OR LOWER(content) LIKE LOWER(?) ESCAPE '\\' OR LOWER(tags) LIKE LOWER(?) ESCAPE '\\')")
            args.extend([lk, lk, lk, lk])
        wsql = f"WHERE {' AND '.join(where)}" if where else ""
        total = int(c.execute(f"SELECT COUNT(*) FROM articles {wsql}", args).fetchone()[0])
        rows = c.execute(f"SELECT * FROM articles {wsql} ORDER BY id DESC LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        return {"items": [_fmt(r) for r in rows], "total": total, "limit": limit, "offset": offset, "query": q}
    finally:
        c.close()


@app.get("/api/articles/{aid}")
def get_one(aid: int):
    c = _repo().connect()
    try:
        row = c.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Not found")
        return _fmt(row)
    finally:
        c.close()


@app.post("/api/articles", status_code=201)
def create_one(body: CreateIn):
    if not body.title.strip() or not body.content.strip():
        raise HTTPException(status_code=422, detail="Blank title/content")
    tags = ",".join(dict.fromkeys(t.strip().lower() for t in body.tags if t.strip()))
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for i in range(10):
        c = _repo().connect()
        try:
            cur = c.execute(
                "INSERT INTO articles(title,summary,content,category,tags,updated_at) VALUES (?,?,?,?,?,?)",
                (body.title.strip(), body.summary.strip(), body.content.strip(), body.category.strip() or "general", tags, ts),
            )
            c.commit()
            row = c.execute("SELECT * FROM articles WHERE id=?", (cur.lastrowid,)).fetchone()
            return _fmt(row)
        except sqlite3.OperationalError:
            if i == 9:
                raise
            time.sleep(0.03 * (i + 1))
        finally:
            c.close()


@app.put("/api/articles/{aid}")
def update_one(aid: int, body: UpdateIn):
    c = _repo().connect()
    try:
        old = c.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Not found")
        tags = ",".join(dict.fromkeys(t.strip().lower() for t in body.tags if t.strip())) if body.tags is not None else old["tags"]
        c.execute(
            "UPDATE articles SET title=?,summary=?,content=?,category=?,tags=?,updated_at=? WHERE id=?",
            (
                body.title.strip() if body.title is not None else old["title"],
                body.summary.strip() if body.summary is not None else old["summary"],
                body.content.strip() if body.content is not None else old["content"],
                body.category.strip() if body.category is not None else old["category"],
                tags,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                aid,
            ),
        )
        c.commit()
        return _fmt(c.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone())
    finally:
        c.close()


@app.delete("/api/articles/{aid}")
def delete_one(aid: int):
    c = _repo().connect()
    try:
        cur = c.execute("DELETE FROM articles WHERE id=?", (aid,))
        c.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Not found")
        return {"deleted": True, "id": aid}
    finally:
        c.close()


if DIST.is_dir():
    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")

    @app.get("/{path:path}")
    def serve_spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        root = DIST.resolve()
        cand = (root / path).resolve()
        try:
            cand.relative_to(root)
            if path and cand.is_file():
                return FileResponse(str(cand))
        except ValueError:
            pass
        return FileResponse(str(root / "index.html"), headers={"Cache-Control": "no-cache"})
