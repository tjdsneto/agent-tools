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
        "http://inbox.localhost",
        "https://inbox.localhost",
    ):
        if origin not in ancestors:
            ancestors.append(origin)
    return " ".join(ancestors)


# The frame reports its content height so the entry page can grow the iframe and
# drop the inner scrollbar. A frame on another origin can't be measured from outside,
# so this is the only way. Measure from element boxes, not scrollHeight:
# once the parent grows the iframe, scrollHeight can match the viewport and ratchet up.
# It goes at the end of the page and starts once the body exists: run from the head,
# observe(document.body) threw, and the height never followed a resize or a rotation.
# The entry page can ask again ("measure") when it has heard nothing.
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
  const start = () => {
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(report).observe(document.body);
    if (typeof MutationObserver !== "undefined") {
      new MutationObserver(report).observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    }
    report();
  };
  addEventListener("load", report);
  addEventListener("resize", report);
  addEventListener("message", (e) => {
    if (e.source === parent && e.data && e.data.inbox === "measure") { last = 0; report(); }
  });
  if (document.body) start();
  else addEventListener("DOMContentLoaded", start);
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


# A text file opens in the entry page's viewer. So does an image, unless the frame is
# the whole tab or the click asks for a new tab: then its link opens the file itself.
_ARTIFACT_BRIDGE = """<script>
document.addEventListener("click", (e) => {
  const text = e.target.closest && e.target.closest("[data-artifact]");
  if (text) {
    e.preventDefault();
    parent.postMessage({ inbox: "artifact", value: text.getAttribute("data-artifact") }, "*");
    return;
  }
  const image = e.target.closest && e.target.closest("a[data-image]");
  if (!image || parent === window || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
  e.preventDefault();
  parent.postMessage({ inbox: "image", value: image.getAttribute("data-image") }, "*");
});
</script>
"""


# Tells the entry page he is using this one, so a live change never reloads it: a clip he paused would play
# again, and a page with steps would go back to its first. Playing counts without a press, for a page that
# starts its own clip. A press inside a hosted player never reaches this page; the entry page sees that one.
_USED = """<script>
["pointerdown", "keydown", "input", "play"].forEach((type) => addEventListener(type, () => {
  parent.postMessage({ inbox: "used" }, "*");
}, true));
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
/* A picture the inbox draws is a card with its file name, so a screenshot of a page
   never reads as more of the inbox page. */
.inbox-figure {
  margin: 0 0 16px; padding: 8px; border: 1px solid #d1d5db; border-radius: 12px; background: #f3f4f6;
}
.inbox-figure > a { display: block; cursor: zoom-in; }
.inbox-figure img, .inbox-figure video {
  display: block; max-width: 100%; height: auto; margin: 0 auto; border-radius: 6px; background: #ffffff;
  box-shadow: 0 0 0 1px rgba(17, 24, 39, .08);
}
.inbox-figure audio { display: block; width: 100%; }
.inbox-figure figcaption {
  display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 2px 12px;
  margin: 8px 2px 0; color: #6b7280; font: 400 13px/1.35 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
.inbox-figure figcaption b {
  min-width: 0; color: #111827; font: 600 13px/1.35 ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere;
}
@media (prefers-color-scheme: dark) {
  .inbox-artifact { border-color: #3d434d; background: #1c2027; color: #60a5fa; }
  .inbox-figure { border-color: #3d434d; background: #1c2027; }
  .inbox-figure img, .inbox-figure video { box-shadow: 0 0 0 1px rgba(229, 231, 235, .12); }
  .inbox-figure figcaption { color: #9ca3af; }
  .inbox-figure figcaption b { color: #e5e7eb; }
}
</style>
"""


def _document(html: str, bridge: bool = False) -> bytes:
    page = "<!doctype html>\n<meta charset=\"utf-8\">\n<base target=\"_blank\">\n"
    page += _GROUND + _USED + _ARTIFACT_BRIDGE + (_BRIDGE if bridge else "") + (html or "") + _HEIGHT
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
        items = entry.get("artifacts") or []
        html = store.current_html(entry)
        page = (
            artifacts.render(html, entry["id"], items) if html
            else artifacts.players(entry["id"], artifacts.unplaced(entry, items))
        )
        payload = _document(page, bridged(entry))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Content-Security-Policy",
            # allow-same-origin: the frame runs with this server's origin, never the inbox page's.
            # Without an origin, Claude's browser pane blocks the page and everything it loads. The
            # iframe's sandbox attribute applies too, so the page can still keep the frame without
            # one (web._frame_sandbox).
            f"frame-ancestors {_ancestors()}; sandbox allow-scripts allow-popups allow-same-origin",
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
