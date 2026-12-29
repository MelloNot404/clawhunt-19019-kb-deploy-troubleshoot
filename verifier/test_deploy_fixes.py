"""Independent black-box pytest verifier for ClawHunt #19019.

Does NOT import any internal module from workspace/, reference/, or alt_solution/.
Starts real uvicorn backend + sub-path reverse proxy subprocesses on ephemeral ports
and validates ONLY external HTTP contracts, CORS headers, probes, SQLite WAL state,
concurrent write/read reliability, bilingual/punctuation FTS5, and /kb/ static serving.
"""
from __future__ import annotations

import concurrent.futures
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TARGET_NAME = os.getenv("KB_TARGET", "reference")
TARGET_DIR = Path(os.getenv("KB_TARGET_DIR", str(REPO_ROOT / TARGET_NAME))).resolve()
ALLOWED_ORIGIN = "http://127.0.0.1:19080"
DISALLOWED_ORIGIN = "https://evil.example.org"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _uvicorn_app_arg(target_dir: Path) -> tuple[str, Path]:
    if (target_dir / "backend" / "app" / "main.py").is_file():
        return "app.main:app", target_dir / "backend"
    if (target_dir / "backend" / "kb_service.py").is_file():
        return "kb_service:app", target_dir / "backend"
    raise RuntimeError(f"Cannot locate FastAPI entrypoint in {target_dir}")


_SHARED_HTTP = httpx.Client(
    timeout=15.0,
    trust_env=False,
    verify=False,
    limits=httpx.Limits(max_connections=64, max_keepalive_connections=32),
)


class _ClientCM:
    def __enter__(self):
        return _SHARED_HTTP
    def __exit__(self, *args):
        return False


def _http():
    return _ClientCM()


def _wait_http(url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            with _http() as c:
                r = c.get(url, timeout=2.0)
                if r.status_code < 500:
                    return
        except Exception as exc:
            last_err = exc
        time.sleep(0.15)
    raise TimeoutError(f"Server did not become reachable at {url}: {last_err}")


def _start_stack(tmp_path: Path, auto_init: bool = True, seed: bool = True, db_name: str = "kb.db"):
    db_path = tmp_path / db_name
    env = os.environ.copy()
    env["KB_DB_PATH"] = str(db_path)
    env["KB_AUTO_INIT"] = "1" if auto_init else "0"
    env["ALLOWED_ORIGINS"] = f" {ALLOWED_ORIGIN}/ , http://localhost:5173 "
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["PYTHONUTF8"] = "1"

    app_arg, cwd = _uvicorn_app_arg(TARGET_DIR)
    seed_script = TARGET_DIR / "scripts" / "seed_kb.py"
    if seed and seed_script.is_file():
        subprocess.run([sys.executable, str(seed_script)], cwd=str(TARGET_DIR), env=env, check=True, timeout=20)

    api_port = _free_port()
    proxy_port = _free_port()
    api_url = f"http://127.0.0.1:{api_port}"
    proxy_url = f"http://127.0.0.1:{proxy_port}/kb"

    api_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", app_arg, "--host", "127.0.0.1", "--port", str(api_port), "--log-level", "warning"],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    proxy_script = TARGET_DIR / "proxy" / "reverse_proxy.py"
    proxy_proc = subprocess.Popen(
        [sys.executable, str(proxy_script), "--host", "127.0.0.1", "--port", str(proxy_port), "--upstream", api_url, "--prefix", "/kb"],
        cwd=str(TARGET_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_http(f"{api_url}/healthz")
        _wait_http(f"{proxy_url}/healthz")
    except Exception:
        api_proc.terminate()
        proxy_proc.terminate()
        raise
    return api_url, proxy_url, db_path, api_proc, proxy_proc


def _stop_procs(*procs) -> None:
    for p in procs:
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


@pytest.fixture(scope="module")
def ready_stack(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("kb_ready")
    api_url, proxy_url, db_path, api_p, proxy_p = _start_stack(tmp, auto_init=True, seed=True)
    yield {"api": api_url, "proxy": proxy_url, "db": db_path}
    _stop_procs(proxy_p, api_p)


def test_probes_uninitialized_returns_503(tmp_path):
    """AC 3 / Fault 4: /healthz stays 200 while /readyz returns 503 when DB is missing."""
    api_url, proxy_url, _db, api_p, proxy_p = _start_stack(tmp_path, auto_init=False, seed=False, db_name="missing.db")
    try:
        with _http() as c:
            h = c.get(f"{proxy_url}/healthz", timeout=5.0)
            assert h.status_code == 200
            r = c.get(f"{proxy_url}/readyz", timeout=5.0)
            assert r.status_code == 503, f"Expected 503 on missing DB, got {r.status_code}: {r.text}"
            body = r.json()
            assert body.get("status") == "not_ready"
            assert body.get("fts_ready") is False
    finally:
        _stop_procs(proxy_p, api_p)


def test_probes_ready_reports_wal_and_fts(ready_stack):
    """AC 3 / Fault 4: /readyz verifies WAL journal mode and FTS5 table."""
    with _http() as c:
        r = c.get(f"{ready_stack['proxy']}/readyz", timeout=5.0)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("status") == "ready"
    assert str(body.get("journal_mode", "")).lower() == "wal"
    assert body.get("fts_ready") is True
    assert int(body.get("article_count", 0)) >= 20


def test_cors_allowlist_and_disallowed_origin(ready_stack):
    """AC 3 / Fault 1: explicit allowlist echoes exact origin (never *) and omits disallowed."""
    with _http() as c:
        pre_ok = c.options(
            f"{ready_stack['proxy']}/api/articles",
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
            timeout=5.0,
        )
        assert pre_ok.status_code in (200, 204), f"Allowed preflight failed: {pre_ok.status_code} {pre_ok.text}"
        assert pre_ok.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN
        assert pre_ok.headers.get("access-control-allow-credentials") == "true"
        assert pre_ok.headers.get("access-control-max-age") == "600"

        pre_bad = c.options(
            f"{ready_stack['proxy']}/api/articles",
            headers={
                "Origin": DISALLOWED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
            timeout=5.0,
        )
        assert pre_bad.headers.get("access-control-allow-origin") != DISALLOWED_ORIGIN
        assert pre_bad.headers.get("access-control-allow-origin") != "*"

        get_bad = c.get(f"{ready_stack['proxy']}/api/articles", headers={"Origin": DISALLOWED_ORIGIN}, timeout=5.0)
        assert "access-control-allow-origin" not in {k.lower() for k in get_bad.headers.keys()}


def test_subpath_frontend_assets_and_spa(ready_stack):
    """AC 3 / Fault 2: /kb/ serves index.html and every referenced asset returns 200 (not HTML fallback)."""
    dist_index = TARGET_DIR / "frontend" / "dist" / "index.html"
    if not dist_index.is_file():
        pytest.fail(f"Frontend dist/index.html missing at {dist_index}")

    with _http() as c:
        page = c.get(f"{ready_stack['proxy']}/", timeout=5.0)
        assert page.status_code == 200
        html = page.text
        assert 'id="root"' in html

        import re
        refs = re.findall(r'(?:src|href)="([^"]+)"', html)
        assert refs, "Expected script/style asset references in index.html"
        for ref in refs:
            if ref.startswith(("http://", "https://", "data:")):
                continue
            assert not ref.startswith("/assets/"), f"Root-absolute asset path breaks /kb/ deployment: {ref}"
            asset_url = f"{ready_stack['proxy']}/{ref.lstrip('./')}" if ref.startswith("./") else f"http://127.0.0.1:{ready_stack['proxy'].split(':')[-1].split('/')[0]}{ref}"
            ar = c.get(asset_url, timeout=5.0)
            assert ar.status_code == 200, f"Asset failed under /kb/: {asset_url} -> {ar.status_code}"
            assert "text/html" not in ar.headers.get("content-type", ""), f"Asset fell back to HTML: {ref}"

        miss = c.get(f"{ready_stack['proxy']}/api/does-not-exist", timeout=5.0)
        assert miss.status_code == 404


def test_concurrent_writes_and_searches_under_wal(ready_stack):
    """AC 3 / Fault 3: 16 concurrent POST writes mixed with FTS5 GET searches have zero 500s or lost rows."""
    base = ready_stack["proxy"]
    with _http() as c:
        before_total = c.get(f"{base}/api/meta", timeout=5.0).json()["total_articles"]

    def do_write(i: int) -> int:
        with _http() as c:
            r = c.post(
                f"{base}/api/articles",
                json={
                    "title": f"Concurrent Stress Note {i:02d}",
                    "summary": "wal concurrency check",
                    "content": f"Stress payload token_{i:02d} running under WAL mode.",
                    "category": "devops",
                    "tags": ["stress", "wal"],
                },
                timeout=15.0,
            )
        assert r.status_code == 201, f"Write {i} failed: {r.status_code} {r.text}"
        return int(r.json()["id"])

    def do_search(i: int) -> int:
        with _http() as c:
            r = c.get(f"{base}/api/articles", params={"q": "WAL" if i % 2 == 0 else "C++"}, timeout=15.0)
        assert r.status_code == 200, f"Search {i} failed: {r.status_code} {r.text}"
        return r.status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        write_futs = [pool.submit(do_write, i) for i in range(16)]
        search_futs = [pool.submit(do_search, i) for i in range(16)]
        created_ids = [f.result() for f in write_futs]
        for f in search_futs:
            assert f.result() == 200

    assert len(set(created_ids)) == 16
    with _http() as c:
        after_total = c.get(f"{base}/api/meta", timeout=5.0).json()["total_articles"]
        assert after_total == before_total + 16
        for aid in created_ids:
            dr = c.delete(f"{base}/api/articles/{aid}", timeout=5.0)
            assert dr.status_code == 200


def test_bilingual_and_special_char_fts_and_crud_sync(ready_stack):
    """AC 3: C++, quotes, O'Reilly, Chinese queries work safely and CRUD stays FTS5-synced."""
    base = ready_stack["proxy"]
    with _http() as c:
        for q in ["C++", '"wal-mode"', "O'Reilly", "并发写入", "反向代理", "nonexistent_token_xyz_999"]:
            r = c.get(f"{base}/api/articles", params={"q": q}, timeout=5.0)
            assert r.status_code == 200, f"Query {q!r} crashed: {r.status_code} {r.text}"
            if q == "nonexistent_token_xyz_999":
                assert r.json()["total"] == 0
            else:
                assert r.json()["total"] >= 1, f"Expected >=1 hit for {q!r}, got 0"

        created = c.post(
            f"{base}/api/articles",
            json={
                "title": "UniqueAlphaDoc",
                "summary": "temp article",
                "content": "Initial body beta_token_one",
                "category": "engineering",
                "tags": ["alpha", "Temp"],
            },
            timeout=5.0,
        )
        assert created.status_code == 201
        aid = created.json()["id"]
        assert c.get(f"{base}/api/articles", params={"q": "beta_token_one"}, timeout=5.0).json()["total"] == 1

        updated = c.put(
            f"{base}/api/articles/{aid}",
            json={"content": "Updated body gamma_token_two"},
            timeout=5.0,
        )
        assert updated.status_code == 200
        assert c.get(f"{base}/api/articles", params={"q": "beta_token_one"}, timeout=5.0).json()["total"] == 0
        assert c.get(f"{base}/api/articles", params={"q": "gamma_token_two"}, timeout=5.0).json()["total"] == 1

        assert c.delete(f"{base}/api/articles/{aid}", timeout=5.0).status_code == 200
        assert c.get(f"{base}/api/articles/{aid}", timeout=5.0).status_code == 404
        assert c.get(f"{base}/api/articles", params={"q": "gamma_token_two"}, timeout=5.0).json()["total"] == 0

        bad = c.post(f"{base}/api/articles", json={"title": "", "content": "x"}, timeout=5.0)
        assert bad.status_code == 422
