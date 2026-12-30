"""The feed's view tabs keep a 44px tap target and stay clear of the strip's fade on a phone.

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
DRIVER = Path(__file__).parent / "browser" / "tabs.mjs"
WIDTHS = (375, 390)
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.fixture
def measured(conn, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    # Exercise the backlog that originally clipped Done on the Activity page.
    monkeypatch.setattr(web, "tab_counts", lambda *_: (11, 1319))
    for title in ("ana/worker finished (schedule)", "ana/shipper failed: exit 1"):
        payload = validate_request({"title": title, "class": "activity"}, "post")
        store.create_entry(conn, "post", payload, script="autopilot", cwd="/work/ana")
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    widths = (*WIDTHS, 1280) if os.environ.get("ACTIVITY_SHOTS") else WIDTHS
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"http://127.0.0.1:{server.server_address[1]}/?activity=1", *map(str, widths)],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()
    return {int(k): v for k, v in json.loads(out.strip().splitlines()[-1]).items()}


def test_tabs_tap_target_is_44px(measured):
    for width in WIDTHS:
        tabs = measured[width]["tabs"]
        assert len(tabs) == 4, (width, tabs)
        for tab in tabs:
            assert tab["bottom"] - tab["top"] >= 36, (width, tab)
            assert tab["hitAbove"] and tab["hitBelow"], (width, tab)


def test_last_tab_clears_the_fade(measured):
    for width in WIDTHS:
        m = measured[width]
        done = m["tabs"][-1]
        assert done["label"] == "Done", (width, m)
        assert done["right"] <= m["strip"]["fadeStart"], (width, m)
        assert m["strip"]["scrollWidth"] <= m["strip"]["clientWidth"], (width, m)


def test_tabs_are_centered_when_wrapped_at_phone_widths(measured):
    for width in WIDTHS:
        m = measured[width]
        tabs = m["tabs"]
        strip = m["strip"]
        assert max(t["top"] for t in tabs) == min(t["top"] for t in tabs), (width, tabs)
        left_gap = tabs[0]["left"] - strip["left"]
        right_gap = strip["right"] - tabs[-1]["right"]
        assert abs(left_gap - right_gap) <= 2, (width, left_gap, right_gap, m)


def test_activity_refresh_keeps_the_group_open(measured):
    for width in WIDTHS:
        assert measured[width]["activity"] == {"expanded": True, "reloadOffered": True}
