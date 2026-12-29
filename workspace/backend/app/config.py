"""Initial workspace config (contains planted CORS/DB defaults)."""
import os
from pathlib import Path

DB_PATH = Path(os.getenv("KB_DB_PATH", "data/kb.db"))
AUTO_INIT = os.getenv("KB_AUTO_INIT", "1") == "1"
# BUG 1: wildcard CORS ignored env allowlist
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "*")
