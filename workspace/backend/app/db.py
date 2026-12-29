"""Initial workspace SQLite layer (contains planted lock contention & FTS5 bugs)."""
import sqlite3
from pathlib import Path

from .config import DB_PATH


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    # BUG 3: tiny timeout, no WAL mode, no busy_timeout -> database is locked under concurrency
    conn = sqlite3.connect(str(target), timeout=0.05, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | None = None) -> None:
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
            CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
                title, summary, content, tags,
                content='articles',
                content_rowid='id'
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
