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
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "tabs-wide.mjs"
WIDTHS = (1100, 1280)
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def _measure(url: str, width: int) -> dict:
    out = subprocess.check_output(
        ["node", str(DRIVER), url, str(width)],
        text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
    )
    return json.loads(out.strip().splitlines()[-1])


@pytest.fixture
def wide_pages(conn, monkeypatch):
    """Feed and entry pages rendered at 1100px and 1280px, with tab and bar measurements."""
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "A question", "detail": "body", "control": {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}}, "ask"),
        engine="claude", session_id="s-1", cwd="/x/lindris-monorepo-backend-long-name",
    )
    store.create_entry(conn, "post", validate_request({"title": "An update"}, "post"), script="cron", cwd="/x/ana")
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        return {
            (kind, w): _measure(f"{base}{path}", w)
            for kind, path in (("feed", "/"), ("entry", f"/e/{entry['id']}"))
            for w in WIDTHS
        }
    finally:
        server.shutdown()
        server.server_close()


def test_bar_is_one_line_at_1280_and_picker_clears_tabs_at_1100(wide_pages):
    for (kind, width), m in wide_pages.items():
        if kind == "entry":
            assert m["split"], f"wide split layout was not active at {width}px"
        assert [t["label"].split("\n")[0] for t in m["tabs"]] == ["To answer", "Updates", "Runs", "Done"], (kind, width, m["tabs"])
        strip = m["strip"]
        assert strip["scrollWidth"] <= strip["clientWidth"], (kind, width, strip)
        assert m["bar"]["height"] <= 60, (kind, width, m["bar"])
        assert m["select"]["right"] <= m["tabs"][0]["left"], (kind, width, m["select"], m["tabs"][0])
        assert m["tabs"][-1]["right"] <= m["tools"]["left"], (kind, width, m["tabs"][-1], m["tools"])
        for tab in m["tabs"]:
            assert tab["right"] <= strip["right"], (kind, width, tab, strip)
            assert tab["top"] >= m["bar"]["top"] and tab["bottom"] <= m["bar"]["bottom"], (kind, width, tab, m["bar"])
