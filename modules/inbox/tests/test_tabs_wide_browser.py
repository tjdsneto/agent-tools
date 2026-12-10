"""The entry page's view tabs all fit on a desktop viewport, with no right-edge clip.

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import store, web
from agent_inbox.validate import validate_request

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "tabs-wide.mjs"
WIDTH = 1280
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.fixture
def entry_page(conn, monkeypatch):
    """One entry page rendered at desktop width, with the tab measurements."""
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "A question", "detail": "body", "control": {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}}, "ask"),
        engine="claude", session_id="s-1",
    )
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"http://127.0.0.1:{server.server_address[1]}/e/{entry['id']}", str(WIDTH)],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=90,
        )
    finally:
        server.shutdown()
        server.server_close()
    return json.loads(out.strip().splitlines()[-1])


def test_entry_tabs_fit_at_1280(entry_page):
    m = entry_page
    assert m["split"], "wide split layout was not active at 1280px"
    assert [t["label"] for t in m["tabs"]] == ["Active", "Needs answer", "Info", "History", "Topics"], m["tabs"]
    strip = m["strip"]
    assert strip["scrollWidth"] <= strip["clientWidth"], strip
    for tab in m["tabs"]:
        assert tab["right"] <= strip["right"], (tab, strip)
