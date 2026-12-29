# Task: Team Knowledge Base Search Service — Deployment Troubleshooting

## Objective

You are taking over a **Team Knowledge Base Search Service** built with **FastAPI**, **SQLite FTS5**, and **React 18 + Vite + TypeScript**. It runs cleanly for a single user in dev mode on `/`, but fails when deployed behind a reverse proxy at a sub-path (`/kb/`) with cross-origin browser access and concurrent writers.

Fix the four deployment faults in `workspace/` while preserving all existing Knowledge Base search, tag filtering, and article CRUD functionality.

## Multi-Turn Engineering Context

1. **Round 1 — Sub-path Reverse Proxy & CORS Failures**
   - When served behind `proxy/reverse_proxy.py` at `/kb/`, static JS/CSS assets return `404` and API requests hit `/api/...` instead of `/kb/api/...`.
   - Cross-origin preflight (`OPTIONS`) requests fail browser credential rules because the backend combines wildcard `Access-Control-Allow-Origin: *` with `Access-Control-Allow-Credentials: true` instead of enforcing an explicit allowlist from `ALLOWED_ORIGINS`.
2. **Round 2 — Concurrent Write Locks & FTS5 Query Crashes**
   - Under 16 concurrent article creations alongside concurrent searches, SQLite throws `database is locked` (`500 Internal Server Error`).
   - Searches containing punctuation (e.g., `C++`, `"wal-mode"`, `O'Reilly`) crash FTS5 query parsing with `500` errors.
3. **Round 3 — Probe Readiness & Reload Persistence**
   - `/healthz` and `/readyz` return `200 {"status":"ok"}` even when the database file or `articles_fts` virtual table is missing or not initialized.
   - Users must be able to open `/kb/`, search bilingual (Chinese & English) articles, filter by tag/category, create/edit/delete articles, toggle light/dark theme, reload `/kb/`, and retain consistent state across both desktop and 375px mobile viewports.

## Required External Contracts

### Environment Variables
- `KB_DB_PATH`: Path to the SQLite database file (created/migrated via `scripts/seed_kb.py` or startup initialization).
- `KB_AUTO_INIT`: `"1"` (default) initializes schema on startup; `"0"` starts the HTTP server without creating tables so `/readyz` can report unready (`503`).
- `ALLOWED_ORIGINS`: Comma-separated list of permitted browser origins (e.g., `http://127.0.0.1:8080,https://kb.internal.example`). Whitespace and trailing slashes must be normalized.
- `VITE_BASE_PATH`: Build-time base path for frontend assets (`/` or `/kb/` or `./`).
- `KB_API_BASE`: Optional API path override. When unset, the frontend derives the API base dynamically from the runtime document base URL so the built app works at both `/` and `/kb/`.

### HTTP Endpoints (served directly and stripped under `/kb/`)
- `GET /healthz` → `200 {"status": "alive"}` (liveness; succeeds even when DB is uninitialized).
- `GET /readyz`:
  - Returns **`503`** with structured JSON diagnostics (`status: "not_ready"`, `reason`, `journal_mode`, `fts_ready`) when DB file is missing, unreadable, not in `wal` mode, or missing `articles`/`articles_fts`.
  - Returns **`200`** with `{"status": "ready", "journal_mode": "wal", "fts_ready": true, "article_count": <int>}` when fully ready.
- `GET /api/articles?q=<query>&tag=<tag>&category=<cat>&limit=<int>&offset=<int>` → paginated list with `items`, `total`, `limit`, `offset`, `query`. Must return `200` with safe tokenized FTS5 matching for Chinese, English, and punctuation queries (`C++`, `"wal-mode"`, `O'Reilly`).
- `GET /api/articles/{id}` → single article (`404` if missing).
- `POST /api/articles` → create article (`201`, `422` on invalid payload).
- `PUT /api/articles/{id}` → update article (`200`, `404` if missing, `422` on invalid payload).
- `DELETE /api/articles/{id}` → delete article (`200 {"deleted": true, "id": <int>}`, `404` if missing).
- `GET /api/meta` → returns `tags`, `categories`, and `total_articles` for filter UI.

### CORS Rules
- For an `OPTIONS` preflight or request whose `Origin` is in `ALLOWED_ORIGINS`: echo the exact origin in `Access-Control-Allow-Origin` (never `*`), include `Access-Control-Allow-Credentials: true`, and include `Access-Control-Max-Age: 600`.
- For an `Origin` NOT in `ALLOWED_ORIGINS`: do **not** emit `Access-Control-Allow-Origin`.

### SQLite Reliability Rules
- Enable `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys=ON` on every connection.
- Keep `articles` and `articles_fts` synchronized atomically via SQLite triggers across `INSERT`, `UPDATE`, and `DELETE`.
- Handle 16 concurrent `POST /api/articles` requests mixed with concurrent `GET /api/articles?q=...` searches with zero HTTP `500` errors and zero lost writes.

## Constraints
- Only open-source packages already listed in `requirements.txt` and `package.json` may be used.
- Do not modify `proxy/reverse_proxy.py` protocol expectations or break root (`/`) deployment while fixing `/kb/`.
- No real credentials, external network calls, or hardcoded absolute machine paths.
