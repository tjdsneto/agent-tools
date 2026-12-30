"""The bar's project picker fits beside the title and the tools on a phone and on a wide screen.

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox.
SHOTS=<dir> also saves a screenshot of each page at each width there."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import quote

import pytest

from agent_inbox import store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "project-bar.mjs"
# 480 to 640 is where an entry page's bar shows the picker beside Back, Filters, List and Next;
# 1100 is where it becomes one row: back link and picker, tabs, tools.
WIDTHS = (375, 390, 480, 520, 560, 640, 1100, 1280)
# Wide enough to read "All projects" or the start of a long name.
MIN_PICKER = 120
LONG = "/x/lindris-monorepo-backend-long-name"
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.fixture
def measured(conn, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    store.create_entry(conn, "post", validate_request({"title": "Short"}, "post"), script="cron", cwd="/x/ana")
    # The worst case on a phone: a long project name beside a two-digit waiting count.
    asks = [
        store.create_entry(conn, "ask", validate_request({"title": f"Q{i}", "control": CHOICE}, "ask"),
                           engine="claude", session_id=f"s-{i}", cwd=LONG)
        for i in range(11)
    ]
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pages = ["all=/?project=all", f"long=/?project={quote(LONG, safe='')}", f"entry=/e/{asks[0]['id']}"]
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"http://127.0.0.1:{server.server_address[1]}", ",".join(map(str, WIDTHS)), *pages],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()
    return {int(k): v for k, v in json.loads(out.strip().splitlines()[-1]).items()}


def test_picker_fits_the_bar_at_every_width(measured):
    for width in WIDTHS:
        for label, m in measured[width].items():
            where = (width, label, m)
            assert m["docW"] <= m["vw"], where
            # No tab is cut off: the strip holds all four without scrolling.
            assert m["tabs"]["scrollWidth"] <= m["tabs"]["clientWidth"], where
            # The title or Back stays on one line: the picker gives way first.
            assert m["title"]["height"] <= 44, where
            if m["proj"]["display"] == "none":
                continue
            assert m["title"]["right"] <= m["select"]["left"], where
            assert m["select"]["right"] <= m["tools"]["left"], where
            assert m["tools"]["right"] <= m["vw"], where
            assert m["select"]["height"] >= 44, where
            # Never squeezed to a sliver: something else gives way first.
            assert m["select"]["right"] - m["select"]["left"] >= MIN_PICKER, where


def test_picker_shows_the_pick_and_follows_it(measured):
    for width in WIDTHS:
        assert measured[width]["all"]["picked"] == "All projects", width
        assert measured[width]["long"]["picked"] == "lindris-monorepo-backend-long-name", width


def test_phone_entry_bar_leaves_the_picker_to_the_feed(measured):
    for width in (375, 390):
        assert measured[width]["entry"]["proj"]["display"] == "none", measured[width]["entry"]
    for width in (480, 520, 560, 640, 1100, 1280):
        assert measured[width]["entry"]["proj"]["display"] != "none", measured[width]["entry"]
