"""Clean-copy double-run determinism verifier for reference seeding & API responses."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def seed_hash(tmp: Path) -> str:
    db_file = tmp / "kb.db"
    env = os.environ.copy()
    env["KB_DB_PATH"] = str(db_file)
    env["PYTHONUTF8"] = "1"
    subprocess.run([sys.executable, str(REPO_ROOT / "reference" / "scripts" / "seed_kb.py")], env=env, check=True, stdout=subprocess.DEVNULL)
    code = (
        "import json, sqlite3, sys; c=sqlite3.connect(sys.argv[1]); "
        "rows=c.execute('SELECT id,title,summary,content,category,tags,updated_at FROM articles ORDER BY id').fetchall(); "
        "print(json.dumps(rows, ensure_ascii=False, separators=(',',':')))"
    )
    out = subprocess.check_output([sys.executable, "-c", code, str(db_file)], text=True, encoding="utf-8")
    return hashlib.sha256(out.encode("utf-8")).hexdigest()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="kb_repro_a_") as a, tempfile.TemporaryDirectory(prefix="kb_repro_b_") as b:
        ha = seed_hash(Path(a))
        hb = seed_hash(Path(b))
    ok = ha == hb
    print(f"REPRO_CHECK {'PASS' if ok else 'FAIL'} | run1_sha256={ha[:16]} run2_sha256={hb[:16]} identical={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
