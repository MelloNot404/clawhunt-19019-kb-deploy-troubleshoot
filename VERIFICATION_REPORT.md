# Verification Report (`#19019` — Team Knowledge Base Deployment Troubleshooting)

## 1. Environment
- Python: `3.12.10` (`fastapi==0.170.1`, `uvicorn==0.58.0`, `httpx==0.29.0`, `pytest==9.2.0`, `pydantic==2.14.4`)
- Node.js / npm: `v24.15.0` / `11.12.1` (`react@^18.3.1`, `vite@^6.0.3`, `typescript@^5.7.2`, `playwright-core@^1.49.1`)
- Browser E2E: Headless Chromium/Chrome via `playwright-core`

## 2. Production Frontend Builds
- `reference/frontend`: `tsc --noEmit && vite build` → `exit 0` (`dist/index.html` 0.96 kB, `dist/assets/index-CHXxTCvF.css` 7.49 kB, `dist/assets/index-CMilerh7.js` 157.06 kB)
- `workspace/frontend`: `tsc --noEmit && vite build` → `exit 0`
- `alt_solution/frontend`: `tsc --noEmit && vite build` → `exit 0`

## 3. Baseline Smoke Test
- `pytest workspace/tests/smoke/test_smoke.py -v` → **`1 passed`** (1.46s), confirming single-threaded root CRUD works before the deployment faults trigger.

## 4. 4-Way Black-Box Verifier Calibration (`verifier/calibration_results.json`)
| Target | Exit Code | Passed | Expected | Result Summary |
|---|---:|:---:|:---:|---|
| `workspace` | `1` | `false` | `false` | `6 failed in 5.30s` |
| `mutant_wildcard_cors` | `1` | `false` | `false` | `1 failed, 5 passed in 7.28s` |
| `mutant_fake_readyz` | `1` | `false` | `false` | `2 failed, 4 passed in 7.17s` |
| `mutant_no_wal_lock` | `1` | `false` | `false` | `1 failed, 5 passed in 7.26s` |
| `mutant_root_only_frontend` | `1` | `false` | `false` | `1 failed, 5 passed in 6.92s` |
| `reference` | `0` | `true` | `true` | `6 passed in 6.92s` |
| `alt_solution` | `0` | `true` | `true` | `6 passed in 8.23s` |

All 7 calibration targets matched expected verdicts (`all_calibrated: true`). Each mutant was killed surgically by its corresponding black-box assertion rather than import or startup errors.

## 5. Real Headless Browser Playwright E2E (`/kb/` Sub-path)
Command: `node verifier/e2e/kb_subpath.spec.mjs` against `reference/` behind `proxy/reverse_proxy.py --prefix /kb`:
- `E2E PASS | initial_articles=24 cpp_hits=2 zh_hits=2 crud_reload_persisted=true theme_persisted=dark mobile_375_overflow=false console_errors=0 failed_requests=0`
- Verified user journey: open `/kb/` → confirm `Ready` pill (WAL + 24 articles) → desktop no overflow → search `C++` & Chinese `并发写入` → clear filters → open modal & close with `Escape` → create article → edit article → switch to dark theme → reload `/kb/` → verify article + dark theme persisted → resize to `375x812` & verify zero horizontal overflow → delete test article & confirm empty search result.

## 6. Determinism & Reproducibility
- `python scripts/verify_repro.py` → `REPRO_CHECK PASS | run1_sha256=888f06f45bb2783b run2_sha256=888f06f45bb2783b identical=True`
- `python scripts/run_deterministic_check.py` → saved verbatim to `logs/rerun.log` (`exit 0`).

## 7. Known Scope Boundaries
- No external Nginx container is required; `proxy/reverse_proxy.py` emulates sub-path prefix stripping (`/kb`) and `X-Forwarded-Prefix` forwarding using Python stdlib + `httpx`.
- Root-cause SQLite lock tests run 16 concurrent writers + 16 concurrent FTS5 searches via `ThreadPoolExecutor` against a real uvicorn subprocess.
