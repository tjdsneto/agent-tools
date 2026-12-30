"""The list toolbar fits at 390px and 1280px, keeps 44px touch targets, and leaves the first row above the fold on a phone.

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
DRIVER = Path(__file__).parent / "browser" / "toolbar.mjs"
WIDTHS = (390, 1280)
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.fixture
def measured(conn, monkeypatch, fake_registry):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    fake_registry.replies["topic-path"] = [
        {"id": "tp-root", "title": "Inbox redesign", "kind": "intent"},
        {"id": "tp-tb", "title": "List toolbar", "kind": "topic"},
    ]
    store.create_entry(
        conn, "ask",
        validate_request({"title": "Clean ana's main checkout so approved issues can ship?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1", cwd="/x/agent-tools",
    )
    fake_registry.replies["topic-path"] = None
    store.create_entry(
        conn, "ask",
        validate_request({"title": "Second question waiting in the feed", "control": CHOICE}, "ask"),
        engine="codex", session_id="s-2", cwd="/x/am-videos",
    )
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"http://127.0.0.1:{server.server_address[1]}/", *map(str, WIDTHS)],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()
    return {int(k): v for k, v in json.loads(out.strip().splitlines()[-1]).items()}


def test_toolbar_fits_under_bar_without_overflow(measured):
    for width in WIDTHS:
        m = measured[width]
        assert m["docW"] <= m["vw"], (width, m)
        assert m["toolbar"]["top"] >= m["bar"]["bottom"] - 2, (width, m)
        assert m["toolbar"]["left"] >= 0 and m["toolbar"]["right"] <= m["vw"], (width, m)
        controls = m["controls"]
        assert len(controls) == 3, (width, controls)
        top_min = min(c["top"] for c in controls)
        bot_max = max(c["bottom"] for c in controls)
        # Single compact row: controls sit side by side without overlapping or spilling outside.
        assert bot_max - top_min <= 48, (width, controls)
        for i in range(len(controls) - 1):
            assert controls[i]["right"] <= controls[i + 1]["left"] + 1, (width, controls)
        for c in controls:
            assert c["left"] >= 0 and c["right"] <= m["vw"], (width, c)
            if c["tag"] == "SUMMARY":
                assert c["height"] >= 36 and c["hitAbove"] and c["hitBelow"], (width, c)
            else:
                assert c["height"] >= 44, (width, c)
        pop = m["filterPopover"]
        assert pop["left"] >= 0 and pop["right"] <= m["vw"], (width, pop)


def test_toolbar_keeps_first_row_above_the_fold_on_phone(measured):
    phone = measured[390]
    row = phone["firstRow"]
    assert row is not None, phone
    assert row["top"] >= phone["toolbar"]["bottom"], phone
    assert row["bottom"] <= phone["vh"], phone
