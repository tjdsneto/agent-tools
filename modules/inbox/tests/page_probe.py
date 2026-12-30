"""Entry pages in a real headless Chrome at a phone's and a desktop's width, for the browser tests.

Each page is loaded with visual/cdpshot.mjs, which emulates the width, fails when the page scrolls sideways,
and runs a probe in the page. With SHOTS set to a directory, the full-page PNGs land there (SHOT_SCHEME=dark
takes them in dark mode). The pages come from the web and frame handlers on free ports, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import artifacts, frame, store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SHOT = Path(__file__).parent / "visual" / "cdpshot.mjs"
FIXTURES = Path(__file__).parent / "fixtures"
WIDTHS = ((390, 844), (1280, 800))
needs_chrome = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def pages(conn, monkeypatch):
    """The web page's origin, its frame served beside it."""
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")
    yield origin
    for server in (ui, pic):
        server.shutdown()
        server.server_close()


def ask(conn, request: dict, files=()) -> dict:
    """An open question from a live session, with files (paths) attached."""
    entry = store.create_entry(
        conn, "ask", validate_request(request, "ask"),
        engine="claude", session_id="s-1", files=artifacts.to_items(list(files), None),
    )
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (entry["id"],))
    return entry


def probe(url: str, script: str, shot: str, width: int, height: int, *, then: str | None = None) -> dict | tuple[dict, dict]:
    """What script (an async expression) returns in the page at that width. shot names its PNG.

    With then, script leaves the page (posts a form, reloads) and then runs on the page that loads next: both results."""
    shots = Path(os.environ.get("SHOTS") or "/dev/null")
    env = {**os.environ, "CHROME": CHROME, "PROBE": script}
    if then:
        env["THEN"] = then
    if not os.environ.get("SHOTS"):
        env["NOSHOT"] = "1"
    proc = subprocess.run(
        ["node", str(SHOT), str(shots / f"{shot}-{width}.png"), url, str(width), str(height), os.environ.get("SHOT_SCHEME", "light")],
        capture_output=True, text=True, timeout=BROWSER, env=env,
    )
    said = dict(ln.split(" ", 1) for ln in proc.stdout.splitlines() if ln.startswith(("PROBE ", "THEN ")))
    assert set(said) == ({"PROBE", "THEN"} if then else {"PROBE"}), (proc.returncode, proc.stdout, proc.stderr)
    # cdpshot exits 3 when the page scrolls sideways or the viewport is not the one asked for.
    assert proc.returncode == 0, proc.stdout
    first = json.loads(said["PROBE"])
    return (first, json.loads(said["THEN"])) if then else first
