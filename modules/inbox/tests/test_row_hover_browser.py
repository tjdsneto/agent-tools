"""Hovering anywhere on a feed item highlights the full item edge-to-edge while keeping pane current highlight.

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agent_inbox import reach, store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "row-hover.mjs"
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def test_full_item_hover_and_pane_current_highlight(conn, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    last_ping = datetime.now(timezone.utc).isoformat()

    monkeypatch.setattr(
        reach,
        "session_origins",
        lambda entries: {
            "sess-live": {"state": "live", "last_ping": last_ping, "title": "Worker", "project": "agent-tools"},
        },
    )
    monkeypatch.setattr(reach, "REGISTRY_BOARD", "http://127.0.0.1:8765")

    with_pill = store.create_entry(
        conn, "ask",
        validate_request({"title": "Question with session pill", "control": CHOICE, "topic": "tp-test"}, "ask"),
        engine="codex", script="autopilot",
        asker_identity={"attended": False, "agent": "worker", "item": "0162", "ana_session_id": "sess-live"},
        cwd="/x/agent-tools",
    )
    store.create_entry(
        conn, "ask",
        validate_request({"title": "Blocked first", "control": CHOICE, "blocker": "dirty-main"}, "ask"),
        engine="claude", session_id="s-b1", cwd="/x/agent-tools",
    )
    store.create_entry(
        conn, "ask",
        validate_request({"title": "Blocked second", "control": CHOICE, "blocker": "dirty-main"}, "ask"),
        engine="claude", session_id="s-b2", cwd="/x/agent-tools",
    )
    plain = store.create_entry(
        conn, "ask",
        validate_request({"title": "Plain question without pill", "control": CHOICE, "topic": "tp-test"}, "ask"),
        script="cron", cwd="/x/agent-tools",
    )
    conn.execute("UPDATE entries SET script = NULL WHERE id = %s", (plain["id"],))

    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{base}/", f"{base}/e/{with_pill['id']}"],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()

    m = json.loads(out.strip().splitlines()[-1])
    assert "tokens" in m, out
    surf = m["tokens"]["surf"]
    line = m["tokens"]["line"]
    accent = m["tokens"]["accent"]

    assert m["restItem"]["bg"] != surf
    assert m["restItem"]["width"] == pytest.approx(m["listWidth"], abs=1)

    for label, state in (
        ("pick", m["hoverPick"]),
        ("row", m["hoverRow"]),
        ("pill", m["hoverPill"]),
        ("blocked", m["hoverBlocked"]),
        ("plain", m["hoverPlain"]),
    ):
        assert state["item"]["bg"] == surf, (label, state)
        assert state["item"]["width"] == pytest.approx(m["listWidth"], abs=1), (label, state)
        assert surf in state["kb"]["boxShadow"], (label, state)

    assert m["checkedAfterClick"] is True
    assert m["hoverPill"]["pill"]["borderTop"] == accent

    assert m["paneCurrentRest"]["rowBody"]["bg"] == line
    assert line in m["paneCurrentRest"]["kb"]["boxShadow"]
    assert m["paneCurrentHover"]["rowBody"]["bg"] == line
    assert line in m["paneCurrentHover"]["kb"]["boxShadow"]
    assert m["paneOtherHover"]["item"]["bg"] == surf
    assert surf in m["paneOtherHover"]["kb"]["boxShadow"]
    assert m["drawerCurrentHover"]["rowBody"]["bg"] == line
    assert line in m["drawerCurrentHover"]["kb"]["boxShadow"]
