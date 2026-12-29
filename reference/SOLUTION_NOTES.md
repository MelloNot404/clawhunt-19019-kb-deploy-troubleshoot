# Reference Solution Notes (`#19019`)

## Root Causes & Minimal Surgical Fixes

1. **CORS Preflight & Credential Policy (`backend/app/config.py`, `backend/app/main.py`)**
   - **Defect**: `allow_origins=["*"]` combined with `allow_credentials=True` violates browser CORS rules and ignores `ALLOWED_ORIGINS`.
   - **Fix**: `parse_allowed_origins()` parses comma-separated origins, strips whitespace/trailing slashes, discards `*`, and passes an explicit allowlist to `CORSMiddleware` with `allow_credentials=True` and `max_age=600`. Disallowed origins never receive `Access-Control-Allow-Origin`.

2. **Sub-path Reverse Proxy Deployment (`frontend/vite.config.ts`, `frontend/src/basePath.ts`, `frontend/src/api.ts`)**
   - **Defect**: Hardcoded `base: "/"` and `fetch("/api/...")` broke static JS/CSS loading and API requests under `/kb/`.
   - **Fix**: Vite builds with `base: process.env.VITE_BASE_PATH || "./"`; `src/basePath.ts` computes the runtime API base from `window.location.pathname` (supporting optional `VITE_API_BASE` override), so the exact same compiled `dist/` serves cleanly at both `/` and `/kb/`. Backend SPA fallback rejects unknown `/api/*` paths with `404` and validates resolved paths via `Path.relative_to()` to prevent path traversal.

3. **SQLite WAL Concurrency & FTS5 Safety (`backend/app/db.py`, `backend/app/main.py`)**
   - **Defect**: Default `DELETE` journal mode and `timeout=0.05` caused `database is locked` errors under 16 concurrent writes; raw FTS5 `MATCH` crashed on `C++`, `"wal-mode"`, and `O'Reilly`.
   - **Fix**: Every connection enables `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and `PRAGMA synchronous=NORMAL`. Writes and searches wrap SQLite calls in bounded exponential backoff (`run_with_retry`). Search tokenizes safe FTS5 queries for plain Latin terms and falls back to escaped parameterized substring matching for CJK and punctuation-sensitive inputs (`C++`, `"wal-mode"`, `O'Reilly`). Atomic triggers synchronize `articles_fts` on `INSERT`/`UPDATE`/`DELETE`.

4. **Liveness vs Readiness Probes (`backend/app/db.py`, `backend/app/main.py`)**
   - **Defect**: `/readyz` blindly returned `200 {"status": "ok"}` even when the database file or `articles_fts` table did not exist.
   - **Fix**: `/healthz` returns `200 {"status": "alive"}`. `/readyz` opens the database read-only and verifies file presence, `journal_mode == "wal"`, and queryability of both `articles` and `articles_fts`, returning `503` with structured diagnostics (`reason`, `journal_mode`, `fts_ready`) when unready and `200` when fully initialized.

## Frontend Quality Highlights
- Clean editorial slate/indigo design with light/dark theme persisted in `localStorage` (`kb_theme_v1`).
- Responsive layout verified at `1440x900`, `768x1024`, and `375x812` (`scrollWidth <= innerWidth`).
- Debounced search with `AbortController` race cancellation, tag/category chips, article detail reader, accessible Create/Edit modal (`role="dialog"`, `aria-modal="true"`, `Esc` close, focus return), delete confirmation, empty/loading/error states, and live `/readyz` status pill.
