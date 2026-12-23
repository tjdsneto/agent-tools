from __future__ import annotations

import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent_inbox import artifacts, db, store
from agent_inbox.constants import FRAME_PORT, HTTP_PORT
from agent_inbox.errors import NotFoundError

DEFAULT_UI_ORIGIN = f"http://127.0.0.1:{HTTP_PORT}"


class QueuedServer(ThreadingHTTPServer):
    """A page with many attachments asks for all of them at once. Python's default listen backlog
    of 5 refuses the rest of that burst, which Tailscale Serve turns into a 502 and the page into a
    picture that never shows. The kernel caps this at kern.ipc.somaxconn (128 on macOS)."""

    request_queue_size = 128


def _ancestors() -> str:
    raw = os.environ.get("INBOX_UI_ORIGIN", DEFAULT_UI_ORIGIN)
    configured = [p.strip().rstrip("/") for p in raw.split(",") if p.strip()]
    ancestors: list[str] = []
    for origin in (
        *configured,
        DEFAULT_UI_ORIGIN,
        f"http://localhost:{HTTP_PORT}",
        "http://inbox.home",
        "https://inbox.home",
    ):
        if origin not in ancestors:
            ancestors.append(origin)
    return " ".join(ancestors)


# The frame reports its content height so the entry page can grow the iframe and
# drop the inner scrollbar. A sandboxed frame without same-origin can't be measured
# from outside, so this is the only way. Measure from element boxes, not scrollHeight:
# once the parent grows the iframe, scrollHeight can match the viewport and ratchet up.
_HEIGHT = """<script>
(function () {
  let last = 0;
  const report = () => {
    const body = document.body;
    if (!body) return;
    let bottom = 0;
    for (const el of body.children) {
      const r = el.getBoundingClientRect();
      if (r.height) bottom = Math.max(bottom, r.bottom);
    }
    const style = getComputedStyle(body);
    const h = Math.ceil(bottom + (parseFloat(style.paddingBottom) || 0) + (parseFloat(style.marginBottom) || 0)) + 2;
    if (!Number.isFinite(h) || h <= 0 || h === last) return;
    last = h;
    parent.postMessage({ inbox: "height", value: h }, "*");
  };
  addEventListener("load", report);
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(report).observe(document.body);
  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(report).observe(document.documentElement, { childList: true, subtree: true, attributes: true });
  }
  report();
})();
</script>
"""

# The frame can only name a choice. The page around it checks the sender and the value,
# and only pre-selects: the answer is still the form's to send.
_BRIDGE = """<script>
document.addEventListener("click", (e) => {
  const el = e.target.closest && e.target.closest("[data-choice]");
  if (el) parent.postMessage({ inbox: "choice", value: el.getAttribute("data-choice") }, "*");
});
</script>
"""


_ARTIFACT_BRIDGE = """<script>
document.addEventListener("click", (e) => {
  const el = e.target.closest && e.target.closest("[data-artifact]");
  if (!el) return;
  e.preventDefault();
  parent.postMessage({ inbox: "artifact", value: el.getAttribute("data-artifact") }, "*");
});
</script>
"""


def bridged(entry: dict) -> bool:
    control = entry.get("control") or {}
    return bool(control.get("bridge")) and control.get("type") in ("choice", "multi") and entry.get("state") == "open"


# The page around the frame supplies the ground. A border, a scrollbar, or a white
# canvas is what makes the frame read as a box.
_GROUND = """<style>
html, body { margin: 0; background: transparent; color-scheme: light dark; }
html { overflow: hidden; }
.inbox-artifact {
  display: inline-flex; align-items: center; min-height: 44px; padding: 8px 14px;
  border: 1px solid #d1d5db; border-radius: 10px; background: #ffffff; color: #2563eb;
  font: 600 15px/1.3 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; cursor: pointer;
}
@media (prefers-color-scheme: dark) {
  .inbox-artifact { border-color: #3d434d; background: #1c2027; color: #60a5fa; }
}
</style>
"""


def _document(html: str, bridge: bool = False) -> bytes:
    page = "<!doctype html>\n<meta charset=\"utf-8\">\n<base target=\"_blank\">\n"
    page += _GROUND + _HEIGHT + _ARTIFACT_BRIDGE + (_BRIDGE if bridge else "") + (html or "")
    return page.encode()


class FrameHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        from agent_inbox.boot import ready
        if not ready.is_set():
            self._bytes(503, b"inbox is updating entry ids")
            return
        path = self.path.split("?", 1)[0]
        file = re.fullmatch(r"/h/([^/]+)/a/([^/]+)", path)
        if file:
            self._artifact(file.group(1), file.group(2))
            return
        match = re.fullmatch(r"/h/([^/]+)", path)
        if not match:
            self._bytes(404, b"not found")
            return
        try:
            with db.connect() as conn:
                entry = store.get_entry(conn, match.group(1))
        except NotFoundError:
            self._bytes(404, b"not found")
            return
        page = artifacts.render(store.current_html(entry) or "", entry["id"], entry.get("artifacts") or [])
        payload = _document(page, bridged(entry))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Content-Security-Policy",
            f"frame-ancestors {_ancestors()}; sandbox allow-scripts allow-popups",
        )
        self.send_header("X-Frame-Options", "ALLOWALL")
        self.end_headers()
        self.wfile.write(payload)

    def _artifact(self, entry_id: str, name: str) -> None:
        """A stored file, by entry and name only: no path on disk is ever read here."""
        with db.connect() as conn:
            try:
                entry_id = store.canonical_id(conn, entry_id)
            except NotFoundError:
                self._bytes(404, b"not found")
                return
            found = artifacts.meta(conn, entry_id, name)
            if found is None:
                self._bytes(404, b"not found")
                return
            size, etag = found["size"], f'"{found["sha256"]}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return
            span = _range(self.headers.get("Range"), size)
            if span == "bad":
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            start, end = span or (0, size - 1)
            payload = artifacts.read_range(conn, entry_id, name, start, end - start + 1) if size else b""
        self.send_response(206 if span else 200)
        self.send_header("Content-Type", found["mime"])
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Accept-Ranges", "bytes")
        if span:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "private, no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def _bytes(self, status: int, payload: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _range(header: str | None, size: int) -> tuple[int, int] | str | None:
    """One byte range from a Range header: None for the whole file, "bad" when it cannot be served."""
    if not header:
        return None
    m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", header)
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        suffix = int(m.group(2))
        if suffix == 0 or size == 0:
            return "bad"
        return max(size - suffix, 0), size - 1
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else size - 1
    if start >= size or end < start:
        return "bad"
    return start, min(end, size - 1)


def make_server(host: str = "127.0.0.1", port: int | None = None) -> ThreadingHTTPServer:
    if port is None:
        port = int(os.environ.get("INBOX_FRAME_PORT", str(FRAME_PORT)))
    return QueuedServer((host, port), FrameHandler)
