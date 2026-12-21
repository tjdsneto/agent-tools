#!/usr/bin/env python3
"""The chrome-bridge daemon: a long-poll command channel to a running Chrome.

The extension parks GET /poll; the daemon answers it as soon as a command is queued.
Replies and change events come back as POSTs. Nothing here is Chrome-specific beyond
the Origin allowlist — features live in the extension and in the callers.
"""
import argparse
import http.server
import json
import os
import pathlib
import select
import socket
import socketserver
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import auth
import bus as bus_mod
import journal

DEFAULT_PORT = 8787
# MUST stay under 30. Measured on Chrome 151: an MV3 service worker is killed at exactly
# 30.0s of no dispatched events, and outstanding I/O does not count — so a longer park
# kills the worker every cycle. A conventional 60s long-poll would break this design.
POLL_SECONDS = 25
CMD_CEILING_SECONDS = 90
VERSION = "1.0.0"
HOME_ENV = "AGT_CHROME_BRIDGE_HOME"


def default_home():
    """The folder holding this tool's data/: $AGT_CHROME_BRIDGE_HOME, else
    ${XDG_CONFIG_HOME:-~/.config}/agent-tools/chrome-bridge. Resolved at call time.

    The code lives in agent-tools; the token, extension id, port, journal and log live here,
    each at the same data/ path it always had, so a home linked to an older checkout keeps
    working with no data copied.
    """
    env = os.environ.get(HOME_ENV)
    if env:
        return pathlib.Path(env).expanduser()
    # `or`: an empty XDG_CONFIG_HOME means unset, matching ${XDG_CONFIG_HOME:-...} in bash.
    base = os.environ.get("XDG_CONFIG_HOME") or str(pathlib.Path.home() / ".config")
    return pathlib.Path(base).expanduser() / "agent-tools" / "chrome-bridge"


def default_data_dir():
    return default_home() / "data"


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # --- plumbing ---------------------------------------------------------
    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def _send(self, status, payload=None, echo_origin=False, extra=None):
        """Write a response.

        echo_origin is required for anything the extension reads. Measured in Task 0:
        with no host_permissions the extension's fetch is a genuine CORS request, so a
        response without Access-Control-Allow-Origin is unreadable to it. We echo the
        pinned origin and never `*` — a wildcard would open this daemon to every page in
        the browser, which is the exact threat the Origin check exists to stop.
        """
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if body:
            self.send_header("content-type", "application/json")
        # A 204 is bodyless by definition, so keep-alive framing stays unambiguous with no
        # content-length — which RFC 9110 forbids sending on a 204 anyway.
        if status != 204:
            self.send_header("content-length", str(len(body)))
        if status >= 400:
            # The auth rejections return *before* reading the request body, and on a
            # keep-alive connection those unread bytes get parsed as the next request
            # line. Measured: a 403 on /event with an undrained body made the following
            # request on that connection come back as "400 Bad request syntax". Ending
            # the connection is cheaper and safer than reading a body we just refused.
            # Applied to every >=400 for consistency, including the few that did already
            # consume their body.
            self.send_header("Connection", "close")
        if echo_origin:
            self.send_header(
                "Access-Control-Allow-Origin", f"chrome-extension://{self.server.extension_id}"
            )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _body(self):
        """The parsed JSON object, or None when the request framing is unusable.

        int('abc') used to raise straight out of the handler, which tore the connection
        down with no response at all — measured, the client saw an empty read rather than
        an error. Unusable framing is a 400, and a body that parses to something other
        than an object is an empty one, because every caller here does payload.get().

        No size cap: nothing reaches this method unauthenticated (a bad Origin or a bad
        token is answered before the body is touched), so an oversized body requires
        either the token or a forged Origin, i.e. a process already running as this user.
        """
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            return None
        if length <= 0:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _peer_gone(self):
        """True if the client hung up while we were parked.

        Measured on macOS loopback: a write to a socket whose peer has closed does NOT
        fail. The first send lands in the kernel buffer and reports success; EPIPE only
        surfaces on a *later* write, after the peer's RST has been processed. _send's two
        writes are back-to-back, so `except OSError` around it never fires and the
        commands drain() had already popped were silently lost — the CLI caller then sat
        out its whole 90s ceiling for a reply that could never come.

        Checking for EOF before committing is what actually catches the measured MV3
        case: the worker is killed at 30.0s of idle, so its FIN arrives long before the
        next command is queued.

        Still best-effort. TCP cannot confirm the extension *processed* a response, so a
        worker killed just after delivery loses its commands regardless; closing that gap
        needs an ack from the extension, which this protocol does not have.
        """
        try:
            if not select.select([self.connection], [], [], 0)[0]:
                return False
            # Readable with nothing to read is EOF. Readable *with* data means the client
            # pipelined another request, which is not a hang-up.
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def _query(self):
        from urllib.parse import parse_qs, urlparse

        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def _path(self):
        from urllib.parse import urlparse

        return urlparse(self.path).path

    def _from_extension(self):
        return auth.origin_ok(self.headers.get("Origin"), self.server.extension_id)

    def _from_cli(self):
        return auth.token_ok(self._query().get("token"), self.server.bridge_token)

    # --- routes -----------------------------------------------------------
    def do_GET(self):
        path = self._path()
        if path == "/health":
            # The extension reads /health as well (the popup's status line, and any
            # worker-side check), and without host_permissions those fetches are genuine
            # CORS requests — no echo means the extension gets the response but cannot
            # read it. /health itself stays unauthenticated so `chrome-bridge status` can
            # curl it with no Origin at all; the echo is built from the pinned extension
            # id, never reflected from the request, so a foreign origin gets no header.
            self._send(200, {
                "daemon_version": VERSION,
                "extension_version": self.server.extension_version,
                "extension_parked": self.server.parked > 0,
                "queue_depth": self.server.bus.pending_count(),
                "extension_id": self.server.extension_id,
                # monotonic, not wall clock: an NTP step must not make uptime jump or
                # go negative. "how long has it been up" is the first thing you want
                # when the bridge misbehaves after a laptop wake.
                "uptime_seconds": int(time.monotonic() - self.server.started_monotonic),
                # extension_parked answers "is a poll parked right now", which is false
                # for a few ms between 25s cycles. Callers deciding "is Chrome talking"
                # must use this instead, or status flaps.
                "last_poll_seconds_ago": (
                    None if self.server.last_poll_monotonic is None
                    else int(time.monotonic() - self.server.last_poll_monotonic)
                ),
            }, echo_origin=self._from_extension())
            return
        if path == "/poll":
            if not self._from_extension():
                self._send(403, {"error": "origin not allowed"})
                return
            # The extension declares which version is actually running. Recorded here so
            # /health can be compared against manifest.json on disk — the only reliable
            # way to spot an extension that needs reloading.
            declared = self._query().get("v")
            if declared:
                self.server.extension_version = declared
            with self.server.parked_lock:
                self.server.parked += 1
            try:
                commands = self.server.bus.drain(timeout=self.server.poll_seconds)
            finally:
                with self.server.parked_lock:
                    self.server.parked -= 1
                # The counter is back to 0 the instant this poll returns, and the
                # extension needs a moment to park the next one — so "is a poll parked"
                # is briefly false even when Chrome is perfectly healthy. Remember when
                # we last saw one instead; that is the question callers actually have.
                self.server.last_poll_monotonic = time.monotonic()
            if not commands:
                self._send(204, echo_origin=True)
                return
            # drain() has already popped these, so from here every exit must either
            # deliver them or put them back.
            if self._peer_gone():
                # The worker died mid-park (measured: MV3 kills it at 30.0s of idle, and
                # outstanding I/O does not count).
                self.server.bus.requeue(commands)
                self.close_connection = True
                return
            try:
                self._send(200, {"commands": commands}, echo_origin=True)
            except OSError as err:
                # Backstop for a hang-up in the gap _peer_gone() cannot see: the peer
                # dying between that check and this write. Fully handled — the commands
                # are safely back on the queue — so don't re-raise into socketserver's
                # handle_error(), which would dump a traceback for an expected race.
                self.server.bus.requeue(commands)
                sys.stderr.write(
                    f"bridge: poll hung up mid-write ({err}); "
                    f"{len(commands)} command(s) requeued\n"
                )
                self.close_connection = True
            return
        self._send(404, {"error": "no such endpoint"})

    def do_OPTIONS(self):
        """Answer CORS preflights.

        /reply and /event are POSTs with content-type: application/json, which is not
        CORS-safelisted, so the browser preflights them. Left unanswered, every reply and
        every journal event fails silently.
        """
        if not self._from_extension():
            self._send(403, {"error": "origin not allowed"})
            return
        self._send(204, echo_origin=True, extra={
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "content-type",
            "Access-Control-Max-Age": "600",
        })

    def do_POST(self):
        path = self._path()
        if path == "/cmd":
            if not self._from_cli():
                self._send(401, {"error": "bad or missing token"})
                return
            payload = self._body()
            if payload is None:
                self._send(400, {"error": "unusable content-length"})
                return
            name = payload.get("name")
            if not name:
                self._send(400, {"error": "missing command name"})
                return
            try:
                ticket = self.server.bus.submit(name, payload.get("args"))
            except bus_mod.QueueFull as err:
                self._send(503, {"error": f"queue full: {err}"})
                return
            reply = ticket.wait(timeout=CMD_CEILING_SECONDS)
            if reply is None:
                self._send(504, {"error": "timed out waiting for Chrome"})
                return
            self._send(200, reply)
            return

        if path in ("/reply", "/event"):
            if not self._from_extension():
                self._send(403, {"error": "origin not allowed"})
                return
            payload = self._body()
            if payload is None:
                self._send(400, {"error": "unusable content-length"})
                return
            if path == "/reply":
                resolved = self.server.bus.resolve(payload.get("id"), {
                    k: v for k, v in payload.items() if k != "id"
                })
                if not resolved:
                    # Nobody was waiting on that id — a stale reply, or one whose caller
                    # already timed out. The CLI still gets its 504, but without this the
                    # only symptom is a timeout with nothing anywhere naming the cause.
                    sys.stderr.write(
                        f"bridge: reply for unknown command id {payload.get('id')!r} "
                        "discarded (caller already gave up, or malformed id)\n"
                    )
                self._send(200, {"ok": True}, echo_origin=True)
                return
            written = journal.append(
                self.server.data_dir / "journal",
                payload,
                errors_path=self.server.data_dir / "journal.errors",
            )
            if written is None:
                sys.stderr.write("bridge: journal append FAILED (see journal.errors)\n")
            self._send(200, {"ok": True}, echo_origin=True)
            return

        self._send(404, {"error": "no such endpoint"})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(data_dir=None, extension_id=None, port=DEFAULT_PORT,
                poll_seconds=POLL_SECONDS):
    data_dir = pathlib.Path(data_dir) if data_dir else default_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        srv = Server(("127.0.0.1", port), Handler)
    except OSError as err:
        # A daemon that will not start must say why and on which port. The bare traceback
        # named neither, so a second `chrome-bridge start` looked like an unrelated crash.
        raise SystemExit(
            f"bridge: cannot listen on 127.0.0.1:{port} — {err}\n"
            f"Another bridge is probably already running: "
            f"lsof -nP -iTCP:{port} -sTCP:LISTEN"
        ) from err
    srv.data_dir = data_dir
    srv.started_monotonic = time.monotonic()
    # None until a poll arrives declaring one; an older extension omits ?v= entirely.
    srv.extension_version = None
    srv.extension_id = extension_id or os.environ.get("CHROME_BRIDGE_EXT_ID", "")
    srv.bridge_token = auth.ensure_token(data_dir / "token")
    srv.bus = bus_mod.Bus()
    # Overridable so tests do not have to sit through a real 25s park.
    srv.poll_seconds = poll_seconds
    srv.parked = 0
    srv.parked_lock = threading.Lock()
    srv.last_poll_monotonic = None
    (data_dir / "port").write_text(str(srv.server_address[1]), encoding="utf-8")
    return srv


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--extension-id", default=os.environ.get("CHROME_BRIDGE_EXT_ID"))
    parser.add_argument("--data-dir", default=None,
                        help=f"default: ${HOME_ENV}/data, else ~/.config/agent-tools/chrome-bridge/data")
    args = parser.parse_args(argv)

    if not args.extension_id:
        raise SystemExit(
            "bridge: no extension id. Pass --extension-id or set CHROME_BRIDGE_EXT_ID.\n"
            "Find it in chrome://extensions with Developer mode on."
        )
    srv = make_server(args.data_dir, args.extension_id, args.port)
    sys.stderr.write(
        f"bridge: listening on 127.0.0.1:{srv.server_address[1]} "
        f"for chrome-extension://{args.extension_id}\n"
    )
    srv.serve_forever()


if __name__ == "__main__":
    main()
