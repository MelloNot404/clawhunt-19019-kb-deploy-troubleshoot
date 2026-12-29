"""Deterministic synthetic seeder for alt_solution."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "workspace" / "scripts"))

from kb_service import _repo  # noqa: E402
from seed_kb import ARTICLES  # noqa: E402

if __name__ == "__main__":
    r = _repo()
    r.bootstrap()
    c = r.connect()
    try:
        if c.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 0:
            for t, s, body, cat, tags in ARTICLES:
                c.execute(
                    "INSERT INTO articles(title,summary,content,category,tags,updated_at) VALUES (?,?,?,?,?,?)",
                    (t, s, body, cat, tags, "2026-12-01T00:00:00+00:00"),
                )
            c.commit()
        cnt = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        print(f"Seeded {cnt} articles into {os.getenv('KB_DB_PATH', 'data/kb.db')}")
    finally:
        c.close()
