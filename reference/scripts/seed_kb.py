"""Deterministic synthetic bilingual knowledge base seeder for reference solution."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "workspace" / "scripts"))

from app.db import get_conn, init_db  # noqa: E402
from seed_kb import ARTICLES  # noqa: E402


def seed(db_path: Path | None = None) -> int:
    target = Path(db_path) if db_path else Path(os.getenv("KB_DB_PATH", "data/kb.db"))
    init_db(target)
    conn = get_conn(target)
    try:
        existing = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        if existing > 0:
            return existing
        ts = "2026-12-01T00:00:00+00:00"
        for title, summary, content, category, tags in ARTICLES:
            conn.execute(
                "INSERT INTO articles(title, summary, content, category, tags, updated_at) VALUES (?,?,?,?,?,?)",
                (title, summary, content, category, tags, ts),
            )
        conn.commit()
        return int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
    finally:
        conn.close()


if __name__ == "__main__":
    target = Path(os.getenv("KB_DB_PATH", "data/kb.db"))
    count = seed(target)
    print(f"Seeded {count} articles into {target}")
