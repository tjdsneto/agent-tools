from __future__ import annotations

import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from agent_registry import archive, ops, origins, session_inspect, store, topics, usage
from agent_registry.constants import DASHBOARD_DEFAULT_PORT, EXIT_IO
from agent_registry.models import is_stale, public_view
from agent_registry.project import project_key
from agent_registry.store import CorruptRegistryError

_STATIC_DIR = Path(__file__).parent / "static"
_ICONS = {
    "/favicon.svg": "image/svg+xml",
    "/favicon.ico": "image/x-icon",
    "/apple-touch-icon.png": "image/png",
}
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _request_hostname(value: str | None) -> str:
    if not value:
        return ""
    host = value.strip()
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end != -1 else host
    if host.count(":") == 1:
        name, port = host.split(":", 1)
        if port.isdigit():
            return name.lower()
    return host.lower()


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Quiet by default; dashboard is a local viewer.
        pass

    def handle(self) -> None:
        # The board closing mid-response is normal; any other error still
        # reaches the server's handle_error.
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            qs = parse_qs(parsed.query)
            sid = (qs.get("session", [""])[0] or "").strip()
            if sid:
                self._redirect(f"/session/{quote(sid, safe='')}")
                return
            self._serve_html()
        elif path == "/session" or path.startswith("/session/"):
            self._serve_static("session.html")
        elif path == "/api/session":
            self._serve_session(parsed.query)
        elif path == "/api/live":
            self._serve_live()
        elif path == "/api/sessions":
            self._serve_sessions(parsed.query)
        elif path == "/api/archive":
            self._serve_archive(parsed.query)
        elif path == "/inspect":
            self._serve_static("inspect.html")
        elif path == "/api/inspect":
            self._serve_inspect(parsed.query)
        elif path in _ICONS:
            self._serve_static(path.lstrip("/"), _ICONS[path])
        else:
            self.send_error(404, "Not Found")

    def _redirect(self, location: str, *, status: int = 302) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _build_session_payload(self, sid: str) -> dict[str, Any]:
        for s in store.load().sessions:
            if s.session_id == sid:
                view = public_view(s)
                view["project"] = project_key(s.directory) if s.directory else None
                view.update(topics.current(s.agent_type, s.session_id))
                view["state"] = "idle" if is_stale(s) or s.status == "idle" else "live"
                usage.attach_usage(view)
                return {"found": True, "session": view}
        for event in archive.list_events(limit=None):
            raw = event.get("session")
            if not isinstance(raw, dict) or raw.get("session_id") != sid:
                continue
            pub = archive.public_event(event)
            sess = dict(pub.get("session") or {})
            sess["state"] = "ended"
            sess["ended_at"] = pub.get("archived_at")
            sess["archive_reason"] = pub.get("reason")
            if sess.get("directory"):
                sess["project"] = project_key(sess["directory"])
            agent_type = str(sess.get("agent_type") or "")
            if agent_type:
                sess.update(topics.current(agent_type, sid))
            try:
                tokens = usage.tokens_for(sess)
            except Exception:
                tokens = None
            if isinstance(tokens, dict):
                sess["tokens"] = tokens
            return {"found": True, "session": sess}
        return {"found": False, "session_id": sid, "session": None}

    def _serve_session(self, query: str) -> None:
        qs = parse_qs(query)
        sid = (qs.get("id", [""])[0] or qs.get("session", [""])[0] or "").strip()
        if not sid:
            self._json({"error": "id is required"}, status=400)
            return
        try:
            payload = self._build_session_payload(sid)
        except CorruptRegistryError:
            self._json({"error": "Registry unavailable"}, status=503)
            return
        self._json(payload)

    def _serve_live(self) -> None:
        try:
            self._json(ops.live_views())
        except CorruptRegistryError:
            self._json(
                {"active": [], "stale": [], "attention": [], "corrupt": True}
            )

    def _serve_sessions(self, query: str) -> None:
        wanted = set(parse_qs(query).get("id", []))
        try:
            found = origins.lookup(wanted)
        except CorruptRegistryError:
            self._json({"error": "Registry unavailable"}, status=503)
            return
        self._json({"sessions": found})

    def _serve_html(self) -> None:
        self._serve_static("dashboard.html")

    def _serve_inspect(self, query: str) -> None:
        # Transcript text: refuse a page that reached this port under another name (DNS rebinding).
        if _request_hostname(self.headers.get("Host")) not in _LOOPBACK_HOSTS:
            self._json({"error": "host must be loopback"}, status=403)
            return
        qs = parse_qs(query)
        sid = (qs.get("session", [""])[0] or "").strip()
        if not sid or "/" in sid or "\\" in sid:
            self._json({"error": "session is required"}, status=400)
            return
        agent = (qs.get("agent", [""])[0] or "").strip().lower() or None
        origin = None
        try:
            origin = origins.lookup({sid}).get(sid)
        except CorruptRegistryError:
            origin = None
        if agent is None and origin:
            agent = str(origin.get("agent_type") or "").lower() or None
        try:
            result = session_inspect.inspect_session(sid, agent)
        except Exception as e:  # a malformed transcript must not take the board down
            self._json({"supported": False, "session_id": sid, "reason": f"Could not read the transcript: {e}"}, status=500)
            return
        result["origin"] = origin
        self._json(result)

    def _serve_static(self, name: str, content_type: str = "text/html; charset=utf-8") -> None:
        try:
            body = (_STATIC_DIR / name).read_bytes()
        except OSError as e:
            self.send_error(500, f"{name} missing: {e}")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_archive(self, query: str) -> None:
        qs = parse_qs(query)
        reason = qs.get("reason", [None])[0] or None
        limit_raw = qs.get("limit", [None])[0]
        limit: int | None = 100
        if limit_raw is not None:
            try:
                limit = int(limit_raw)
            except ValueError:
                self._json({"error": "invalid limit"}, status=400)
                return
            if limit < 0:
                self._json({"error": "limit must be >= 0"}, status=400)
                return
        try:
            events = []
            for e in archive.list_events(reason=reason, limit=limit):
                pub = archive.public_event(e)
                sess = pub.get("session")
                if isinstance(sess, dict) and sess.get("directory"):
                    sess["project"] = project_key(sess["directory"])
                events.append(pub)
        except archive.ValidationError as e:
            self._json({"error": str(e)}, status=400)
            return
        self._json({"events": events, "corrupt": archive.is_corrupt()})

    def _json(self, payload: Any, *, status: int = 200) -> None:
        self._json_bytes(json.dumps(payload).encode("utf-8"), status=status)

    def _json_bytes(self, body: bytes, *, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(host: str, port: int) -> HTTPServer:
    return HTTPServer((host, port), DashboardHandler)


def _find_free_port(host: str, port: int) -> HTTPServer:
    last_err: OSError | None = None
    for candidate in range(port, port + 11):
        try:
            return make_server(host, candidate)
        except OSError as e:
            last_err = e
            continue
    raise OSError(
        f"could not bind {host}:{port}..{port + 10}"
        + (f": {last_err}" if last_err else "")
    )


def _warn_if_non_loopback(host: str) -> None:
    if host not in _LOOPBACK_HOSTS:
        print(
            "WARNING: dashboard is bound to a non-loopback host.\n"
            "Anyone who can reach this port can read session paths and summaries.\n"
            f"Host: {host}",
            file=sys.stderr,
        )


def run_dashboard(
    host: str = "127.0.0.1",
    port: int = DASHBOARD_DEFAULT_PORT,
    *,
    open_browser: bool = True,
) -> None:
    _warn_if_non_loopback(host)
    try:
        httpd = _find_free_port(host, port)
    except OSError as e:
        print(f"agent-registry: {e}", file=sys.stderr)
        raise SystemExit(EXIT_IO) from e

    bound_port = httpd.server_address[1]
    url = f"http://{host}:{bound_port}/"
    print(f"agent-registry dashboard at {url}", flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard.", flush=True)
    finally:
        httpd.server_close()
