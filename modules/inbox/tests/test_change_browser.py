"""Line comments on a change's diff page in a real headless Chrome, at phone and desktop width (0177 E-5).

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
from change_fixture import make_change

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "change.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.mark.parametrize("width", [390, 1280])
def test_line_comment_survives_a_reload_and_goes_with_request_changes(conn, monkeypatch, tmp_path, width):
    fx = make_change(tmp_path)
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "Approve the change?", "control": {"type": "approve"}, "change": fx.field()}, "ask"),
        engine="claude", session_id="s-1",
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{origin}/e/{entry['id']}/change", str(width)],
            text=True, timeout=45, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        server.shutdown()
    data = json.loads(out)
    for step in ("opened", "withBox", "withCard", "reloadFit"):
        assert data[step]["sw"] <= data[step]["w"] == width, (step, data[step])
    assert data["selected"] == [5, 6, 7]
    assert data["boxAt"] == "a.py:5\u20137"
    assert data["saved"] == ["a.py:5\u20137 why this?"]
    assert data["card"] == "a.py:5\u20137"
    assert data["reloaded"] == ["a.py:5\u20137 why this?"] and data["cardAfterReload"] == "why this?"
    assert data["landed"] == "/"
    answer = store.get_entry(conn, entry["id"])["answer"]
    assert answer["value"] == "revise" and answer["comment"] is None
    assert answer["comments"] == [
        {"path": "a.py", "side": "new", "start": 5, "end": 7, "commit": fx.c2, "text": "why this?"}
    ]
