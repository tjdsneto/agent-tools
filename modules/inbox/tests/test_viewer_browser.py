"""Phone-width in-entry text artifact viewer in a real headless Chrome.

Skipped when Chrome or Node is missing. Runs the web and frame handlers on free ports, not the live inbox."""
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
DRIVER = Path(__file__).parent / "browser" / "viewer.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Approve"}, {"id": "b", "label": "Hold"}]}


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_phone_viewer_opens_and_closes_text_without_navigation(conn, monkeypatch, tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("# Plan\n\n<script>window.__xss = 1;</script>\nLong_token_" + "x" * 120 + "\n")
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")

    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve rollout?",
            "summary": "Review [notes.md](artifact:notes.md) before approving.",
            "html": '<a href="artifact:notes.md" style="display:inline-block;padding:12px">notes.md</a>',
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="s-1",
        files=artifacts.to_items([str(notes)], None),
    )
    notes.unlink()
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}"],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
        data = json.loads(out)
        assert data["initialWidth"] == {"w": 390, "sw": 390}
        opened = data["opened"]
        assert opened["open"] is True
        assert opened["name"] == "notes.md"
        assert "<script>window.__xss = 1;</script>" in opened["text"]
        assert opened["xss"] == "undefined"
        assert opened["w"] == 390 and opened["sw"] <= 390
        assert opened["dialogLeft"] >= 0 and opened["dialogRight"] <= 390
        assert opened["closeHeight"] >= 44
        assert opened["href"] == data["hrefBefore"] and opened["samePage"] is True

        closed = data["closed"]
        assert closed["open"] is False
        assert closed["href"] == data["hrefBefore"] and closed["samePage"] is True
        assert closed["comment"] == "draft comment"

        from_frame = data["fromFrame"]
        assert from_frame is not None and from_frame["open"] is True
        assert from_frame["name"] == "notes.md" and from_frame["samePage"] is True
        assert "# Plan" in from_frame["text"]
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
