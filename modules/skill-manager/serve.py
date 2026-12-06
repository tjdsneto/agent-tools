#!/usr/bin/env python3
"""Serve the React skill-manager SPA + out/app-data.json on :8801 (agent-skills.home)."""
from __future__ import annotations

import argparse
import mimetypes
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DIST = ROOT / "web" / "dist"
DEFAULT_PORT = 8801


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/api/data", "/api/app-data.json", "/data/app-data.json"):
            data_path = OUT / "app-data.json"
            if not data_path.is_file():
                self.send_error(503, "app-data.json missing — run bash regenerate.sh")
                return
            body = data_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        # SPA fallback: non-file routes → index.html
        rel = path.lstrip("/") or "index.html"
        candidate = (DIST / rel).resolve()
        try:
            candidate.relative_to(DIST.resolve())
        except ValueError:
            self.send_error(403)
            return
        if candidate.is_file():
            return super().do_GET()

        index = DIST / "index.html"
        if not index.is_file():
            self.send_error(503, "web/dist missing — run: cd web && npm run build")
            return
        body = index.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("SKILL_MANAGER_SERVE_QUIET"):
            return
        super().log_message(fmt, *args)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--bind", default="127.0.0.1")
    args = parser.parse_args()

    if not DIST.is_dir():
        print(f"error: {DIST} missing — cd web && npm install && npm run build", flush=True)
        return 1
    if not (OUT / "app-data.json").is_file():
        print("warning: out/app-data.json missing — run bash regenerate.sh", flush=True)

    httpd = ThreadingHTTPServer((args.bind, args.port), Handler)
    print(f"skill-manager UI http://{args.bind}:{args.port}/  (Tailnet: https://agent-skills.home/)", flush=True)
    httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
