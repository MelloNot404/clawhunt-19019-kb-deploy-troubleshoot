# Mutants for Black-Box Verifier Calibration

`verifier/run_calibration.py` applies four isolated, targeted fault mutants to clean temporary copies of `reference/`:

1. **`mutant_wildcard_cors`**: Reverts `CORSMiddleware` to `allow_origins=["*"]` with `allow_credentials=True` (must fail CORS preflight checks).
2. **`mutant_fake_readyz`**: Hardcodes `/readyz` to always return `200 {"status": "ready"}` even when the database file is missing (must fail readiness probe check).
3. **`mutant_no_wal_lock`**: Removes `WAL` mode and `busy_timeout`, reducing connection timeout to `0.05s` (must fail readiness WAL check and/or 16-way concurrent write stress).
4. **`mutant_root_only_frontend`**: Hardcodes frontend `basePath.ts` and `vite.config.ts` to root `/` only (must fail `/kb/` sub-path static asset & API routing check).
