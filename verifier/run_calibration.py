"""Run 4-way black-box calibration across workspace, 4 mutants, reference, and alt_solution.

Outputs verifier/calibration_results.json and exits 0 ONLY when:
  - workspace: FAIL
  - all 4 mutants: FAIL
  - reference: PASS
  - alt_solution: PASS
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PYTEST_FILE = REPO_ROOT / "verifier" / "test_deploy_fixes.py"
OUT_JSON = REPO_ROOT / "verifier" / "calibration_results.json"


def run_pytest(label: str, target_dir: Path) -> dict:
    env = os.environ.copy()
    env["KB_TARGET_DIR"] = str(target_dir)
    env["PYTHONUTF8"] = "1"
    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(PYTEST_FILE), "-q", "--tb=no"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    elapsed = round(time.time() - t0, 2)
    last_line = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()][-1] if proc.stdout.strip() else ""
    print(f"  -> {label}: exit={proc.returncode} ({elapsed}s) {last_line}", flush=True)
    return {
        "target": label,
        "exit_code": proc.returncode,
        "passed": proc.returncode == 0,
        "summary": last_line,
        "elapsed_s": elapsed,
    }


def make_mutant(base_ref: Path, dst: Path, kind: str) -> None:
    shutil.copytree(
        base_ref,
        dst,
        ignore=shutil.ignore_patterns("node_modules", "__pycache__", ".pytest_cache", "*.db*"),
    )
    # Keep sibling workspace/scripts/seed_kb.py accessible via relative path inside tmp_root
    ws_seed_dst = dst.parent / "workspace" / "scripts"
    if not (ws_seed_dst / "seed_kb.py").is_file():
        shutil.copytree(base_ref.parent / "workspace" / "scripts", ws_seed_dst, dirs_exist_ok=True)
    if kind == "mutant_wildcard_cors":
        p = dst / "backend" / "app" / "main.py"
        txt = p.read_text(encoding="utf-8")
        p.write_text(txt.replace("allow_origins=allowed,", 'allow_origins=["*"],'), encoding="utf-8")
    elif kind == "mutant_fake_readyz":
        p = dst / "backend" / "app" / "main.py"
        txt = p.read_text(encoding="utf-8")
        old = "ok, payload = check_readiness(get_db_path())\n        return JSONResponse(status_code=200 if ok else 503, content=payload)"
        assert old in txt
        p.write_text(txt.replace(old, 'return JSONResponse(status_code=200, content={"status": "ready"})'), encoding="utf-8")
    elif kind == "mutant_no_wal_lock":
        p = dst / "backend" / "app" / "db.py"
        txt = p.read_text(encoding="utf-8")
        txt = txt.replace('conn.execute("PRAGMA journal_mode=WAL;")', 'conn.execute("PRAGMA journal_mode=DELETE;")')
        txt = txt.replace('conn.execute("PRAGMA busy_timeout=5000;")', 'conn.execute("PRAGMA busy_timeout=0;")')
        txt = txt.replace("timeout=5.0", "timeout=0.05")
        p.write_text(txt, encoding="utf-8")
    elif kind == "mutant_root_only_frontend":
        idx = dst / "frontend" / "dist" / "index.html"
        txt = idx.read_text(encoding="utf-8")
        idx.write_text(txt.replace("./assets/", "/assets/"), encoding="utf-8")
    else:
        raise ValueError(kind)


def main() -> int:
    results = []
    expected_pass = {"reference", "alt_solution"}

    with tempfile.TemporaryDirectory(prefix="kb_calib_") as td:
        tmp_root = Path(td)
        # 1. workspace (must FAIL)
        results.append(run_pytest("workspace", REPO_ROOT / "workspace"))
        # 2. 4 targeted mutants (all must FAIL)
        for kind in [
            "mutant_wildcard_cors",
            "mutant_fake_readyz",
            "mutant_no_wal_lock",
            "mutant_root_only_frontend",
        ]:
            mdir = tmp_root / kind
            make_mutant(REPO_ROOT / "reference", mdir, kind)
            results.append(run_pytest(kind, mdir))
        # 3. reference (must PASS)
        results.append(run_pytest("reference", REPO_ROOT / "reference"))
        # 4. alt_solution (must PASS)
        results.append(run_pytest("alt_solution", REPO_ROOT / "alt_solution"))

    all_ok = True
    for r in results:
        want = r["target"] in expected_pass
        ok = r["passed"] == want
        r["expected_pass"] = want
        r["calibrated"] = ok
        if not ok:
            all_ok = False
        print(f"[{'OK' if ok else 'BAD'}] {r['target']:26s} exit={r['exit_code']} passed={str(r['passed']):5s} expected={str(want):5s} | {r['summary']}")

    OUT_JSON.write_text(json.dumps({"all_calibrated": all_ok, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
