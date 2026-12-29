"""Lightweight sub-path reverse proxy (pure Python stdlib + httpx).

Strips the configured --prefix (default /kb) and forwards requests to --upstream.
Preserves Origin, Authorization, Access-Control-* headers, status codes, and body.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import httpx

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-encoding",
    "content-length",
}


def make_handler(upstream: str, prefix: str):
    norm_prefix = "/" + prefix.strip("/") if prefix.strip("/") else ""
    upstream_base = upstream.rstrip("/")
    shared_client = httpx.Client(
        timeout=20.0,
        follow_redirects=False,
        trust_env=False,
        verify=False,
        limits=httpx.Limits(max_connections=64, max_keepalive_connections=32),
    )

    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _forward(self) -> None:
            parsed = urlsplit(self.path)
            path = parsed.path
            if norm_prefix:
                if path == norm_prefix:
                    self.send_response(302)
                    self.send_header("Location", norm_prefix + "/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if not path.startswith(norm_prefix + "/"):
                    body = b"Not Found (outside proxy prefix)"
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                path = path[len(norm_prefix):]
            target = f"{upstream_base}{path}"
            if parsed.query:
                target += f"?{parsed.query}"

            req_headers = {
                k: v for k, v in self.headers.items()
                if k.lower() not in HOP_BY_HOP and k.lower() != "host"
            }
            req_headers["X-Forwarded-Prefix"] = norm_prefix or "/"
            req_headers["Accept-Encoding"] = "identity"

            content_len = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(content_len) if content_len > 0 else None

            try:
                resp = shared_client.request(
                    method=self.command,
                    url=target,
                    headers=req_headers,
                    content=body,
                )
                self.send_response(resp.status_code)
                for k, v in resp.headers.items():
                    if k.lower() in HOP_BY_HOP:
                        continue
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(resp.content)))
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    try:
                        self.wfile.write(resp.content)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                self.close_connection = True
            except httpx.HTTPError as exc:
                err = f"Bad Gateway: {exc}".encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)

        def do_GET(self) -> None:
            self._forward()

        def do_POST(self) -> None:
            self._forward()

        def do_PUT(self) -> None:
            self._forward()

        def do_DELETE(self) -> None:
            self._forward()

        def do_OPTIONS(self) -> None:
            self._forward()

        def do_HEAD(self) -> None:
            self._forward()

    return ProxyHandler


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--prefix", default="/kb")
    args = ap.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.upstream, args.prefix))
    print(f"Proxy listening on http://{args.host}:{args.port}{args.prefix.rstrip('/')}/ -> {args.upstream}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
