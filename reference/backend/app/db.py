"""Reference SQLite WAL + FTS5 layer with safe tokenization & retry handling."""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")

_TOKEN_RE = re.compile(r'[\w\u4e00-\u9fff]+', re.UNICODE)


def get_conn(db_path: Path, readonly: bool = False) -> sqlite3.Connection:
    target = Path(db_path)
    if readonly:
        uri = f"file:{target.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(target), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    if not readonly:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db(db_path: Path) -> None:
    conn = get_conn(db_path)
    try:
        conn.executescript(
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
            CREATE INDEX IF NOT EXISTS idx_articles_category ON articles(category);
            CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
                title, summary, content, tags,
                content='articles',
                content_rowid='id',
                tokenize='unicode61'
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
        conn.commit()
    finally:
        conn.close()


def run_with_retry(fn: Callable[[], T], retries: int = 8) -> T:
    delay = 0.02
    for attempt in range(retries):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 1.6, 0.25)
    raise RuntimeError("Unreachable retry loop")


def build_safe_fts_query(raw: str) -> str:
    """Convert arbitrary user input (incl. C++, quotes, dashes) into safe FTS5 MATCH query."""
    tokens = _TOKEN_RE.findall(raw or "")
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"*' for tok in tokens[:12])


def check_readiness(db_path: Path) -> tuple[bool, dict]:
    target = Path(db_path)
    if not target.is_file():
        return False, {
            "status": "not_ready",
            "reason": "database_file_missing",
            "journal_mode": None,
            "fts_ready": False,
        }
    conn = None
    try:
        conn = get_conn(target, readonly=True)
        jmode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        tables = {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
        }
        has_articles = "articles" in tables
        has_fts = "articles_fts" in tables
        if not has_articles or not has_fts:
            return False, {
                "status": "not_ready",
                "reason": "schema_incomplete",
                "journal_mode": jmode,
                "fts_ready": has_fts,
            }
        count = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        conn.execute("SELECT rowid FROM articles_fts LIMIT 1").fetchall()
        if jmode != "wal":
            return False, {
                "status": "not_ready",
                "reason": "wal_mode_required",
                "journal_mode": jmode,
                "fts_ready": True,
            }
        return True, {
            "status": "ready",
            "journal_mode": jmode,
            "fts_ready": True,
            "article_count": count,
        }
    except sqlite3.Error as exc:
        return False, {
            "status": "not_ready",
            "reason": f"sqlite_error:{type(exc).__name__}",
            "journal_mode": None,
            "fts_ready": False,
        }
    finally:
        if conn is not None:
            conn.close()
