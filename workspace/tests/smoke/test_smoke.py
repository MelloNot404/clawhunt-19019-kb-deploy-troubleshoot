"""Baseline smoke test (passes on single-threaded root requests)."""
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def test_smoke_root_crud(tmp_path):
    os.environ["KB_DB_PATH"] = str(tmp_path / "smoke.db")
    from app import config, db, main

    config.DB_PATH = tmp_path / "smoke.db"
    db.DB_PATH = config.DB_PATH
    main.DB_PATH = config.DB_PATH
    with TestClient(main.app) as client:
        assert client.get("/healthz").status_code == 200
        created = client.post(
            "/api/articles",
            json={"title": "Smoke Note", "summary": "ok", "content": "hello kb", "category": "devops", "tags": ["smoke"]},
        )
        assert created.status_code == 201
        aid = created.json()["id"]
        assert client.get(f"/api/articles/{aid}").status_code == 200
        assert client.delete(f"/api/articles/{aid}").status_code == 200
