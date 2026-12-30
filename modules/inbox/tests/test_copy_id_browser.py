"""Copyable entry ids work in the feed, side pane and entry header without overflow or nested links.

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
DRIVER = Path(__file__).parent / "browser" / "copy-id.mjs"
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def test_copy_id_layout_navigation_isolation_and_http_fallback(conn, monkeypatch):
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

    primary = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Long question title that wraps across two lines so the footer id alignment stays clean",
            "control": CHOICE,
            "topic": "tp-copy",
        }, "ask"),
        engine="codex", script="autopilot",
        asker_identity={"attended": False, "agent": "worker", "item": "0165", "ana_session_id": "sess-live"},
        cwd="/x/agent-tools",
    )
    b1 = store.create_entry(
        conn, "ask",
        validate_request({"title": "Clean shared blocker?", "control": CHOICE, "blocker": "ana:dirty"}, "ask"),
        engine="claude", session_id="s-b1", cwd="/x/ana",
    )
    b2 = store.create_entry(
        conn, "ask",
        validate_request({"title": "Clean shared blocker?", "control": CHOICE, "blocker": "ana:dirty"}, "ask"),
        engine="claude", session_id="s-b2", cwd="/x/ana",
    )

    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{base}/", f"{base}/e/{primary['id']}"],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()

    m = json.loads(out.strip().splitlines()[-1])
    for width in ("390", "1280"):
        layout = m["layouts"][width]
        assert layout["docW"] <= layout["vw"], (width, layout)
        assert layout["nestedInteractive"] == 0, (width, layout)
        for item in layout["items"]:
            assert item["buttons"], (width, item)
            for btn in item["buttons"]:
                assert btn["right"] <= btn["bodyRight"] + 1, (width, btn)
                assert btn["right"] <= layout["vw"] + 1, (width, btn)
                assert btn["hitHeight"] >= 44, (width, btn)
                assert "monospace" in btn["fontFamily"].lower() or "menlo" in btn["fontFamily"].lower(), btn

    assert m["secureFeed"]["url"].endswith("/")
    assert m["secureFeed"]["checked"] is False
    assert m["secureFeed"]["copied"] == [m["firstFeedBtn"]["id"]]
    assert m["secureFeed"]["hasCopiedClass"] is True
    assert m["secureFeed"]["okText"] == "Copied"
    assert m["secureFeed"]["okShown"] is True
    assert m["secureFeed"]["statusText"] == f"Copied {m['firstFeedBtn']['id']}"

    assert m["clusterSecondBtn"]["count"] == 2
    assert m["clusterSecondBtn"]["id"] == b2["id"]
    assert m["fallbackFeed"]["url"].endswith("/")
    assert m["fallbackFeed"]["checked"] is False
    assert m["fallbackFeed"]["execCalls"] == [{"cmd": "copy", "ok": True, "selected": b2["id"]}]
    assert m["fallbackFeed"]["hasCopiedClass"] is True
    assert m["fallbackFeed"]["statusText"] == f"Copied {b2['id']}"

    assert m["entryLayout"]["docW"] <= m["entryLayout"]["vw"]
    assert m["entryLayout"]["nestedInteractive"] == 0
    assert m["metaBtn"]["id"] == primary["id"]
    assert m["metaBtn"]["right"] <= m["metaBtn"]["vw"] + 1
    assert f"/e/{primary['id']}" in m["metaCopied"]["url"]
    assert m["metaCopied"]["hasCopiedClass"] is True
    assert m["metaCopied"]["execCalls"][0] == {"cmd": "copy", "ok": True, "selected": primary["id"]}

    assert m["paneBtn"]["id"] == b1["id"]
    assert f"/e/{primary['id']}" in m["paneCopied"]["url"]
    assert m["paneCopied"]["hasCopiedClass"] is True
    assert m["paneCopied"]["execCalls"][-1] == {"cmd": "copy", "ok": True, "selected": b1["id"]}
