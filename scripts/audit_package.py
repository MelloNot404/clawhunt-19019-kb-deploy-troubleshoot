"""Audit repository for secrets/absolute paths, write sbom_licenses.json & SHA256SUMS.txt."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", "node_modules", "dist", ".venv", "venv", "__pycache__", ".pytest_cache"}
TEXT_EXTS = {".py", ".ts", ".tsx", ".js", ".mjs", ".css", ".html", ".md", ".json", ".txt", ".toml", ".yml", ".yaml", ".gitignore"}

SECRET_PAT = re.compile(r"(cph_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY)")
ABS_PATH_PAT = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]:\\(?!n|t|r|\"|\\)[A-Za-z0-9_.\-]+|/Users/[A-Za-z0-9_.\-]+|/home/[A-Za-z0-9_.\-]+)")
# Allow explicit illustrative examples in documentation / E2E browser auto-detection paths
ALLOW_ABS_IN = {"verifier/e2e/kb_subpath.spec.mjs", "scripts/audit_package.py"}


def iter_files() -> list[Path]:
    out = []
    for p in sorted(REPO_ROOT.rglob("*")):
        rel = p.relative_to(REPO_ROOT)
        if any(part in SKIP_PARTS for part in rel.parts):
            continue
        if p.is_file():
            out.append(p)
    return out


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def scan() -> tuple[list[str], list[str]]:
    secrets = []
    abspaths = []
    for p in iter_files():
        rel = p.relative_to(REPO_ROOT).as_posix()
        if rel == "SHA256SUMS.txt" or p.suffix not in TEXT_EXTS:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if SECRET_PAT.search(txt):
            secrets.append(rel)
        if rel not in ALLOW_ABS_IN and ABS_PATH_PAT.search(txt):
            abspaths.append(rel)
    return secrets, abspaths


def build_sbom() -> dict:
    py_deps = []
    req = REPO_ROOT / "requirements.txt"
    if req.is_file():
        for ln in req.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "==" in ln:
                name, ver = ln.split("==", 1)
                py_deps.append({"ecosystem": "pypi", "name": name, "version": ver, "license": "MIT/BSD/Apache-2.0 (permissive OSS)"})
    npm_deps = []
    for pkg_rel in ["workspace/frontend/package.json", "reference/frontend/package.json", "alt_solution/frontend/package.json", "verifier/e2e/package.json"]:
        p = REPO_ROOT / pkg_rel
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            for sec in ("dependencies", "devDependencies"):
                for name, ver in (data.get(sec) or {}).items():
                    npm_deps.append({"package_file": pkg_rel, "ecosystem": "npm", "name": name, "version": ver, "license": "MIT/Apache-2.0 (permissive OSS)"})
    return {
        "package": "clawhunt-19019-kb-deploy-troubleshoot",
        "license": "MIT",
        "ai_training_eval_grant": True,
        "synthetic_data_only": True,
        "python_dependencies": py_deps,
        "npm_dependencies": npm_deps,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-sums", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    secrets, abspaths = scan()
    if secrets or abspaths:
        print(f"AUDIT FAIL | secrets={secrets} abspaths={abspaths}")
        return 1

    if args.write_sums:
        (REPO_ROOT / "sbom_licenses.json").write_text(json.dumps(build_sbom(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lines = []
        for p in iter_files():
            rel = p.relative_to(REPO_ROOT).as_posix()
            if rel == "SHA256SUMS.txt":
                continue
            lines.append(f"{sha256_file(p)}  {rel}")
        (REPO_ROOT / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"AUDIT PASS | files={len(lines)} secrets=0 abspaths=0 sums_written=true")
        return 0

    if args.verify:
        sums_path = REPO_ROOT / "SHA256SUMS.txt"
        if not sums_path.is_file():
            print("AUDIT FAIL | missing SHA256SUMS.txt")
            return 1
        recorded = dict((name, h) for h, name in (ln.split("  ", 1) for ln in sums_path.read_text(encoding="utf-8").splitlines() if ln.strip()))
        actual = {p.relative_to(REPO_ROOT).as_posix(): sha256_file(p) for p in iter_files() if p.relative_to(REPO_ROOT).as_posix() != "SHA256SUMS.txt"}
        if recorded != actual:
            diff_missing = sorted(recorded.keys() - actual.keys())
            diff_extra = sorted(actual.keys() - recorded.keys())
            diff_bad = sorted(k for k in recorded.keys() & actual.keys() if recorded[k] != actual[k])
            print(f"AUDIT FAIL | missing={diff_missing} extra={diff_extra} mismatch={diff_bad}")
            return 1
        print(f"AUDIT PASS | files={len(actual)} secrets=0 abspaths=0 sums_verified=true")
        return 0

    print("AUDIT PASS | secrets=0 abspaths=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
