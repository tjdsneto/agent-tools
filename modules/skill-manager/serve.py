#!/usr/bin/env python3
"""Serve the React skill-manager SPA + out/app-data.json on :8801 (agent-skills.home)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import skill_fs

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DIST = ROOT / "web" / "dist"
TMP = ROOT / "tmp"
DEFAULT_PORT = 8801


def _json_response(handler: SimpleHTTPRequestHandler, code: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _localhost_only(handler: SimpleHTTPRequestHandler) -> bool:
    host = handler.client_address[0]
    return host in {"127.0.0.1", "::1"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/meta":
            data_path = OUT / "app-data.json"
            stamp = TMP / "last-refresh"
            created = None
            if data_path.is_file():
                try:
                    created = json.loads(data_path.read_text()).get("created_at")
                except Exception:
                    created = None
            _json_response(
                self,
                200,
                {
                    "created_at": created,
                    "last_refresh_unix": int(stamp.read_text().strip()) if stamp.is_file() else None,
                    "app_data_present": data_path.is_file(),
                    "agent_tools_skills": str(skill_fs.AGENT_TOOLS_SKILLS),
                },
            )
            return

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

        if path == "/api/skill-tree":
            if not _localhost_only(self):
                _json_response(self, 403, {"ok": False, "error": "localhost only"})
                return
            raw = (qs.get("dir") or [""])[0]
            if not raw:
                _json_response(self, 400, {"ok": False, "error": "dir required"})
                return
            payload = skill_fs.list_tree(Path(raw))
            _json_response(self, 200 if payload.get("ok") else 403, payload)
            return

        if path == "/api/skill-file":
            if not _localhost_only(self):
                _json_response(self, 403, {"ok": False, "error": "localhost only"})
                return
            raw_dir = (qs.get("dir") or [""])[0]
            rel = (qs.get("path") or [""])[0]
            if not raw_dir or not rel:
                _json_response(self, 400, {"ok": False, "error": "dir and path required"})
                return
            payload = skill_fs.read_file(Path(raw_dir), rel)
            _json_response(self, 200 if payload.get("ok") else 400, payload)
            return

        if path == "/api/skill-diff":
            if not _localhost_only(self):
                _json_response(self, 403, {"ok": False, "error": "localhost only"})
                return
            left = (qs.get("left") or [""])[0]
            right = (qs.get("right") or [""])[0]
            rel = (qs.get("path") or ["SKILL.md"])[0]
            if not left or not right:
                _json_response(self, 400, {"ok": False, "error": "left and right dirs required"})
                return
            payload = skill_fs.unified_diff(Path(left), Path(right), rel)
            _json_response(self, 200 if payload.get("ok") else 400, payload)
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

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/refresh":
            self.send_error(404)
            return
        if not _localhost_only(self):
            _json_response(self, 403, {"ok": False, "error": "refresh only from localhost"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        TMP.mkdir(parents=True, exist_ok=True)
        script = ROOT / "refresh.sh"
        try:
            proc = subprocess.run(
                ["bash", str(script), "--force"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
        except subprocess.TimeoutExpired:
            _json_response(self, 504, {"ok": False, "error": "refresh timed out"})
            return
        ok = proc.returncode == 0
        created = None
        data_path = OUT / "app-data.json"
        if data_path.is_file():
            try:
                created = json.loads(data_path.read_text()).get("created_at")
            except Exception:
                created = None
        _json_response(
            self,
            200 if ok else 500,
            {
                "ok": ok,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[-2000:],
                "stderr": (proc.stderr or "")[-2000:],
                "created_at": created,
            },
        )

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
