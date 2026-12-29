"""Start backend + sub-path reverse proxy interactively for local inspection."""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=["workspace", "reference", "alt_solution"], default="reference")
    ap.add_argument("--base-path", default="/kb")
    ap.add_argument("--db", default="")
    args = ap.parse_args()

    target_dir = REPO_ROOT / args.target
    db_path = Path(args.db) if args.db else Path(tempfile.gettempdir()) / f"kb_{args.target}.db"
    env = os.environ.copy()
    env["KB_DB_PATH"] = str(db_path)
    env["KB_AUTO_INIT"] = "1"
    env["ALLOWED_ORIGINS"] = "http://127.0.0.1:8080,http://localhost:5173"
    env["PYTHONUTF8"] = "1"

    subprocess.run([sys.executable, str(target_dir / "scripts" / "seed_kb.py")], cwd=str(target_dir), env=env, check=True)
    app_arg = "app.main:app" if (target_dir / "backend" / "app" / "main.py").is_file() else "kb_service:app"
    api_port = free_port()
    proxy_port = free_port()

    api_p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", app_arg, "--host", "127.0.0.1", "--port", str(api_port)],
        cwd=str(target_dir / "backend"),
        env=env,
    )
    proxy_p = subprocess.Popen(
        [
            sys.executable,
            str(target_dir / "proxy" / "reverse_proxy.py"),
            "--host", "127.0.0.1",
            "--port", str(proxy_port),
            "--upstream", f"http://127.0.0.1:{api_port}",
            "--prefix", args.base_path,
        ],
        cwd=str(target_dir),
        env=env,
    )
    prefix = "/" + args.base_path.strip("/") if args.base_path.strip("/") else ""
    print(f"Open: http://127.0.0.1:{proxy_port}{prefix}/ (DB: {db_path})", flush=True)
    try:
        while api_p.poll() is None and proxy_p.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in (proxy_p, api_p):
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
