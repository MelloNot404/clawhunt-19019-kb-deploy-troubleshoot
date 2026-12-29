# Sources, Provenance & License Grant (`#19019`)

## 1. Originality Statement
- **100% original source code**: Every backend module (`workspace/`, `reference/`, `alt_solution/`), reverse proxy (`proxy/reverse_proxy.py`), React 18 + Vite + TypeScript frontend, black-box verifier (`verifier/`), Playwright E2E suite (`verifier/e2e/kb_subpath.spec.mjs`), mutant calibration harness, and tooling script in this repository was written fresh for ClawHunt order `#19019`.
- **100% synthetic data**: All 24 bilingual runbook articles in `scripts/seed_kb.py` are original synthetic engineering notes. Zero real production data, customer records, personal data (PII), or live credentials appear anywhere in this repository.

## 2. AI Model Training & Evaluation Grant
Licensed under the **MIT License** (see [LICENSE](LICENSE)). The grant explicitly covers:
- AI model training, fine-tuning, RL/agent evaluation, and benchmark redistribution;
- Derivative modification, repackaging, and commercial or research use;
- Subject only to keeping the MIT copyright and license notice.

## 3. Third-Party Open-Source Dependencies
All third-party dependencies are pinned in `requirements.txt` (Python) and `package-lock.json` (npm) and enumerated machine-readably in [sbom_licenses.json](sbom_licenses.json):
- **Python (PyPI)**: `fastapi`, `uvicorn`, `starlette`, `pydantic`, `pydantic-core`, `httpx`, `pytest`, `anyio`, `click`, `h11`, `certifi`, `idna` (permissive MIT/BSD/Apache-2.0 licenses).
- **JavaScript (npm)**: `react`, `react-dom`, `vite`, `@vitejs/plugin-react`, `typescript`, `@types/react`, `@types/react-dom`, `playwright-core` (permissive MIT/Apache-2.0 licenses).
- **Database**: Python standard library `sqlite3` (FTS5 + WAL, public domain).

## 4. Hygiene & Audit
Automated check `python scripts/audit_package.py --verify` verifies:
- Zero API keys, bearer tokens, private keys, or credential strings.
- Zero hardcoded machine-local absolute paths (except OS browser lookup candidates inside `verifier/e2e/kb_subpath.spec.mjs` and the scanner regex itself).
- Complete SHA-256 checksum coverage in `SHA256SUMS.txt`.
