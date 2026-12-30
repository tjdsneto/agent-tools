"""The frame grows to its content height so the picture has no inner scrollbar.

Skipped when Chrome or Node is missing. Runs the web and frame handlers on free ports, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import frame, store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "height.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)

TALL = (
    '<div style="padding:16px">'
    '<h2 style="margin:0 0 12px">Tall picture</h2>'
    + "".join(f'<p style="margin:0 0 8px">Row {i}</p>' for i in range(40))
    + "</div>"
)


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_frame_grows_to_content_height(conn, monkeypatch):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")
    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Tall?",
            "html": TALL,
            "control": {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]},
        }, "ask"),
        engine="claude", session_id="s-1",
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}"],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
        result = json.loads(out.strip().splitlines()[-1])
        assert result["iframeHeight"] >= 500, result
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
