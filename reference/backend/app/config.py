"""Reference backend configuration with strict CORS allowlist parsing."""
from __future__ import annotations

import os
from pathlib import Path


def parse_allowed_origins(raw: str) -> list[str]:
    origins: list[str] = []
    seen: set[str] = set()
    for part in (raw or "").split(","):
        cleaned = part.strip().rstrip("/")
        if not cleaned or cleaned == "*":
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            origins.append(cleaned)
    return origins


def get_db_path() -> Path:
    return Path(os.getenv("KB_DB_PATH", "data/kb.db"))


def get_auto_init() -> bool:
    return os.getenv("KB_AUTO_INIT", "1").strip() != "0"


def get_allowed_origins() -> list[str]:
    return parse_allowed_origins(os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8080,http://localhost:5173"))
