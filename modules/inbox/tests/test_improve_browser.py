"""Phone and desktop browser check for the Improve split button and feedback dialog."""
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
DRIVER = Path(__file__).parent / "browser" / "improve.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)

CHOICE = {
    "type": "choice",
    "options": [
        {"id": "approve", "label": "Approve the new table", "recommended": True},
        {"id": "hold", "label": "Hold the redesign"},
    ],
}


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize("unreachable", [False, True])
def test_improve_split_button_and_dialog_on_phone_and_desktop(conn, monkeypatch, unreachable):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")

    monkeypatch.setattr("agent_inbox.improve.reach.resolve", lambda sid: None)
    monkeypatch.setattr(
        "agent_inbox.improve.start_crafter",
        lambda entry_id, round_num, brief: {
            "round": round_num, "pid": 99999, "msg": "m", "out": "o", "err": "e", "started_at": "now",
        },
    )
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)

    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve a separate lease for production picks?",
            "summary": "Workers need to retain a production pick between steps and recover it after a crash.",
            "detail": "The current step lease is cleared when a step finishes.",
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="s-1",
    )
    capture_dir = os.environ.get("CAPTURE_DIR")
    if unreachable:
        conn.execute(
            "UPDATE entries SET delivery = %s WHERE id = %s",
            (store._jsonb({"reachability": "unreachable"}), e["id"]),
        )
        if capture_dir:
            monkeypatch.setenv("CAPTURE_DIR", str(Path(capture_dir) / "unreachable"))
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}"],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
        data = json.loads(out)
        for vp in (data["desktop"], data["phone"]):
            base = vp["base"]
            assert base["sw"] <= base["w"]
            assert base["main"] and base["toggle"] and base["drop"]
            assert base["main"]["t"] == base["toggle"]["t"]
            assert base["main"]["r"] <= base["toggle"]["l"] + 1
            if unreachable:
                # Improve sits beside the wide Dismiss under the notice.
                assert base["wide"] is True and base["inChipLine"] is False
                assert base["toggle"]["r"] <= base["drop"]["l"]
                assert base["toggle"]["t"] == base["drop"]["t"]
            else:
                # Improve ends the chip line; Dismiss is in the bar's "…" menu above it.
                assert base["inChipLine"] is True and base["wide"] is False
                assert base["main"]["t"] >= base["barBottom"]
                assert base["drop"]["t"] < base["barBottom"]
            assert vp["menu"]["visible"] is True
            assert vp["menu"]["l"] >= 0 and vp["menu"]["r"] <= vp["menu"]["w"]
            assert vp["dialog"]["open"] is True
            assert vp["dialog"]["reviewOpen"] is False
            assert vp["dialog"]["hasTextarea"] is True
            assert vp["dialog"]["l"] >= 0 and vp["dialog"]["r"] <= vp["dialog"]["w"]

        rp = data["runningPhone"]
        assert "Improving… (round 1)" in rp["statusText"]
        # A round runs: no second one starts, but the menu still opens for Leave feedback.
        assert rp["mainDisabled"] is True and rp["againDisabled"] is True
        assert rp["toggleDisabled"] is False and rp["feedbackDisabled"] is False
        assert rp["sw"] <= rp["w"]
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
