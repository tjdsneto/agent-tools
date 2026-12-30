"""The click bridge and the in-place picture refresh, in a real headless Chrome.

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
DRIVER = Path(__file__).parent / "browser" / "bridge.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def _spot(choice: str, left: int) -> str:
    return f'<div data-choice="{choice}" style="position:absolute;top:0;left:{left}px;width:120px;height:60px">{choice}</div>'


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_a_pick_from_the_frame_preselects_and_a_new_picture_keeps_the_answer(conn, monkeypatch):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")
    control = {"type": "choice", "bridge": True, "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
    e = store.create_entry(
        conn, "ask",
        validate_request({"title": "Which one?", "html": _spot("b", 0) + _spot("zzz", 150) + _spot("other", 300), "control": control}, "ask"),
        engine="claude", session_id="s-1",
    )
    driver = subprocess.Popen(
        ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, "CHROME": CHROME},
    )
    try:
        picks = json.loads(driver.stdout.readline())
        assert picks["fromElsewhere"] is None
        assert picks["foreignValue"] is None
        assert picks["implicitOther"] is None
        assert picks["matching"] == "b"
        assert picks["comment"] == "half typed"
        assert picks["href"] == f"{ui_origin}/e/{e['id']}"
        assert store.get_entry(conn, e["id"])["state"] == "open"

        reply = store.add_reply(conn, e["id"], "Moved the choices", html=_spot("a", 0))
        driver.stdin.write("go\n")
        driver.stdin.flush()
        caught = json.loads(driver.stdout.readline())
        assert caught["srcBefore"].endswith("?v=0")
        assert caught["srcAfter"].endswith(f"?v={reply['seq']}")
        assert caught["samePage"] is True
        assert caught["comment"] == "half typed"
        assert caught["picked"] == "a"
        assert "Moved the choices" in caught["thread"]
        assert store.get_entry(conn, e["id"])["state"] == "open"
        assert driver.wait(timeout=BROWSER) == 0
    finally:
        if driver.poll() is None:
            driver.terminate()
            try:
                driver.wait(timeout=5)
            except subprocess.TimeoutExpired:
                driver.kill()
                driver.wait()
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
