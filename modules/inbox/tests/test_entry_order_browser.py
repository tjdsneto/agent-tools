"""On a phone the question's first option and Send sit on the first screen, even with a long detail.

The detail, the agent's picture and attachments go in a Background disclosure under the answer: closed on a
phone, open from 760px up, on the page either way. Dismiss lives in the bar's "…" menu, and E still presses it.

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import frame, store, web
from agent_inbox.validate import validate_request

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "entry-order.mjs"
WIDTHS = (390, 760, 1280)
CHOICE = {"type": "choice", "options": [
    {"id": "keep", "label": "Keep the current queue", "description": "Nothing changes."},
    {"id": "split", "label": "Split the queue by project", "description": "Each project drains on its own.", "recommended": True},
    {"id": "drop", "label": "Drop the queue", "description": "Run everything at once."},
]}
DETAIL_MARK = "The last paragraph of the detail."
DETAIL = "\n\n".join(
    ["## Why this comes up", *(
        f"Paragraph {n}: the reviewer sent three items back this week, and each time the queue held the "
        "next item behind a hand-back that waited on a human answer for most of a day." for n in range(1, 13)
    ), DETAIL_MARK],
)
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def measured(conn, monkeypatch, fake_registry):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")
    fake_registry.replies["topic-path"] = [
        {"id": "tp-root", "title": "Ana review hand-backs", "kind": "intent"},
        {"id": "tp-q", "title": "Queue order", "kind": "topic"},
    ]
    entry = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Should the review queue split by project so one hand-back stops holding the rest?",
            "summary": "A hand-back waiting on you holds every item behind it. Splitting by project lets the others drain.",
            "detail": DETAIL,
            "html": "<p style='height:600px'>queue diagram</p>",
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="s-1", cwd="/x/agent-tools",
    )
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (entry["id"],))
    fake_registry.replies["topic-path"] = None
    after = store.create_entry(
        conn, "ask", validate_request({"title": "The next question", "control": CHOICE}, "ask"),
        engine="codex", session_id="s-2", cwd="/x/ana",
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{entry['id']}", *map(str, WIDTHS)],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=90,
        )
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
    result = json.loads(out.strip().splitlines()[-1])
    result["widths"] = {int(k): v for k, v in result["widths"].items()}
    result["entry"], result["after"] = store.get_entry(conn, entry["id"]), after
    return result


def test_first_option_and_send_on_the_first_phone_screen(measured):
    phone = measured["widths"][390]
    assert phone["docW"] <= phone["vw"], phone
    opt, send = phone["firstOpt"], phone["send"]
    assert opt and send, phone
    assert opt["top"] >= phone["bar"]["bottom"] and opt["bottom"] <= phone["vh"], phone
    assert send["top"] >= opt["bottom"] and send["bottom"] <= phone["vh"], phone
    # The recommended option leads.
    assert phone["firstOptText"].startswith("Split the queue by project"), phone
    # The answer comes before the background.
    assert phone["formTop"] < phone["bg"]["top"], phone


def test_background_closed_on_a_phone_open_from_760_and_always_on_the_page(measured):
    for width, is_open in ((390, False), (760, True), (1280, True)):
        bg = measured["widths"][width]["bg"]
        assert bg is not None, width
        assert bg["open"] is is_open, (width, bg)
        assert DETAIL_MARK in bg["text"] and bg["hasFrame"], (width, bg)
        assert bg["label"].startswith("Background") and "words" in bg["label"] and "1 picture" in bg["label"], bg
    # A picture that loaded while Background was closed still grows to its height once opened on a phone.
    assert measured["widths"][390]["openedFrameHeight"] >= 500, {w: (m.get("frameHeight"), m.get("openedFrameHeight")) for w, m in measured["widths"].items()}


def test_no_view_pills_on_a_phone_entry_page(measured):
    assert measured["widths"][390]["tabsShown"] is False
    assert measured["widths"][760]["tabsShown"] is True
    assert measured["widths"][1280]["tabsShown"] is True


def test_dismiss_is_in_the_bar_menu_and_e_still_presses_it(measured):
    for width in WIDTHS:
        m = measured["widths"][width]
        assert m["dismiss"] == {"inMenu": True, "shown": False}, (width, m["dismiss"])
        assert m["chipLineDismiss"] is False, width
        assert m["menu"] and m["menu"]["right"] <= m["vw"], (width, m["menu"])
        item = m["menuOpen"]
        assert item and item["shown"] and item["height"] >= 44, (width, item)
        assert item["left"] >= 0 and item["right"] <= m["vw"] and item["bottom"] <= m["vh"], (width, item)
    pressed = measured["pressE"]
    # A live question asks before it is withdrawn; the page then walks to the next question.
    assert pressed["dialogs"] == 1 and pressed["navigated"], pressed
    assert pressed["at"].startswith(f"/e/{measured['after']['id']}"), pressed
    assert measured["entry"]["state"] == "withdrawn"
