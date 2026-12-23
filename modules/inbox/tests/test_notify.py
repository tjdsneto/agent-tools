import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from datetime import datetime
from zoneinfo import ZoneInfo

from agent_inbox import store
from agent_inbox.notify import card, push_new
from agent_inbox.validate import validate_request

LOCAL = ZoneInfo("America/Sao_Paulo")


def test_choice_card_is_numbered():
    text = card({
        "id": "ib-7k3q", "title": "Which split?", "priority": "normal",
        "asker": {"project": "/tmp/agent-tools"},
        "control": {"type": "choice", "options": [{"id": "a", "label": "Tauri"}, {"id": "b", "label": "Go", "recommended": True}]},
    }, ui="https://mbp.tailnet/e/ib-7k3q")
    assert "Which split?" in text
    assert "1. Tauri" in text and "2. Go (recommended)" in text
    assert "[Open details](https://mbp.tailnet/e/ib-7k3q)" in text
    assert "Reply with a number (1–2)" in text
    assert text.splitlines()[:2] == ["*Which split?*", "from agent-tools · ib-7k3q"]
    assert "normal" not in text


def test_approve_card_tells_him_the_words():
    text = card({
        "id": "ib-7k3q", "title": "Ship it?", "priority": "urgent",
        "asker": {"project": None},
        "control": {"type": "approve"},
    }, ui="https://x/e/ib-7k3q")
    assert 'Reply "approve"' in text and "revise: reason" in text
    assert text.startswith("🚨 Urgent: *Ship it?*")


def test_only_urgent_entries_reach_telegram(conn, monkeypatch):
    """Telegram is for emergencies: normal and low entries wait in the inbox."""
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    sent = []
    monkeypatch.setattr("agent_inbox.notify.hermes_card", lambda to, text, pairs: sent.append(text) or {"chat_id": "1", "message_id": 42})
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: sent.append(text))
    monkeypatch.setattr("agent_inbox.notify.notify_mac", lambda title, body: None)
    noon = datetime(2026, 11, 23, 12, 0, tzinfo=LOCAL)
    push_new(conn, [_choice_entry("ib-1", "normal"), _choice_entry("ib-2", "low")], now=noon, ui="https://x")
    assert sent == []
    push_new(conn, [_choice_entry("ib-3", "urgent")], now=noon, ui="https://x")
    assert len(sent) == 1 and "ib-3" in sent[0]
    # A normal entry later raised to urgent does not replay: it was already seen.
    push_new(conn, [_choice_entry("ib-1", "urgent")], now=noon, ui="https://x")
    assert len(sent) == 1


def test_telegram_push_links_to_context_without_quoting_it(conn, monkeypatch):
    from agent_inbox.notify import push_pending

    sent = []
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: sent.append(text))
    req = validate_request({
        "title": "Ship it?", "priority": "urgent", "control": {"type": "approve"},
        "context": "Background that belongs on the entry page.",
        "source": {"kind": "ana-issue", "project": "agent-tools", "id": "0111", "title": "Fixture"},
    }, "ask")
    entry = store.create_entry(conn, "ask", req, script="fixture")
    push_pending(conn, ui="https://x")
    assert len(sent) == 1
    assert f"[Open the inbox page for context](https://x/e/{entry['id']})" in sent[0]
    assert req["context"] not in sent[0]


def test_an_answer_note_goes_to_telegram_only_for_urgent(monkeypatch):
    from agent_inbox import notify
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    sent = []
    monkeypatch.setattr(notify, "hermes_send", lambda to, text: sent.append(text))
    notify.note_answered("ib-1", "chat", "a", "normal")
    assert sent == []
    notify.note_answered("ib-2", "chat", "a", "urgent")
    assert sent == ["ib-2 answered via chat: a"]


def test_push_uses_hermes_and_records_the_batch(conn, monkeypatch):
    sent = []
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: sent.append((to, text)))
    monkeypatch.setattr("agent_inbox.notify.notify_mac", lambda title, body: None)
    monkeypatch.setattr("agent_inbox.notify.say", lambda text: None)
    entry = {"id": "ib-7k3q", "title": "Which split?", "priority": "urgent", "kind": "ask",
             "asker": {"engine": "claude", "project": "/tmp/x"}, "control": {"type": "approve"},
             "state": "open", "created_at": "t"}
    push_new(conn, [entry], now=datetime(2026, 11, 23, 23, 0, tzinfo=LOCAL), ui="https://x/e/ib-7k3q")
    assert sent and sent[0][0] == "telegram:1"
    assert "Which split?" in sent[0][1]
    push_new(conn, [entry], now=datetime(2026, 11, 23, 23, 5, tzinfo=LOCAL), ui="https://x/e/ib-7k3q")
    assert len(sent) == 1


def test_answer_survives_a_missing_hermes(conn, monkeypatch):
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: (_ for _ in ()).throw(FileNotFoundError("hermes")))
    choice = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Q", "control": choice}, "ask"),
        engine="claude", session_id="s-1",
    )
    result = store.answer(conn, entry["id"], "a", via="web")
    assert result["state"] == "answered"


def test_default_target_is_the_hermes_home_channel(monkeypatch):
    from agent_inbox import notify
    monkeypatch.delenv("AGENT_INBOX_TELEGRAM_TO")
    assert notify._target() == "telegram"
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "")
    assert notify._target() == ""


def test_voice_is_opt_in_and_uses_agent_read(monkeypatch):
    from agent_inbox import notify
    calls = []
    monkeypatch.setattr("agent_inbox.notify.subprocess.Popen", lambda argv, **kw: calls.append(argv))
    monkeypatch.delenv("AGENT_INBOX_SAY", raising=False)
    notify.say("deploy broke")
    assert calls == []
    monkeypatch.setenv("AGENT_INBOX_SAY", "1")
    notify.say("deploy broke")
    assert calls == [["agt", "read", "--title", "Inbox", "--text", "deploy broke", "--background"]]


def _choice_entry(eid="ib-7k3q", priority="normal"):
    return {"id": eid, "title": "Which split?", "priority": priority, "kind": "ask", "state": "open",
            "asker": {"engine": "claude", "project": "/tmp/x"}, "created_at": "t",
            "control": {"type": "choice", "options": [{"id": "a", "label": "Tauri"}, {"id": "b", "label": "Go tray", "recommended": True}]}}


def test_choice_and_approve_get_buttons_and_the_rest_do_not():
    from agent_inbox.notify import buttons
    assert buttons(_choice_entry()) == [["Tauri", "ib:ib-7k3q:a"], ["⭐ Go tray", "ib:ib-7k3q:b"]]
    assert buttons({"id": "ib-1", "control": {"type": "approve"}}) == [["Approve", "ib:ib-1:approve"]]
    assert buttons({"id": "ib-1", "control": {"type": "multi", "options": [{"id": "a", "label": "A"}]}}) is None
    assert buttons({"id": "ib-1", "control": {"type": "text"}}) is None
    long_id = {"id": "ib-1", "control": {"type": "choice", "options": [{"id": "x" * 60, "label": "A"}]}}
    assert buttons(long_id) is None


def test_a_tappable_choice_card_drops_the_numbered_list():
    text = card(_choice_entry(), ui="https://x/e/ib-7k3q", tappable=True)
    assert "1." not in text and "Reply with a number" not in text
    assert "[Open details](https://x/e/ib-7k3q)" in text


def test_choice_cards_go_out_with_buttons_one_per_message(conn, monkeypatch):
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    cards, plain = [], []
    monkeypatch.setattr("agent_inbox.notify.hermes_card", lambda to, text, pairs: cards.append((to, pairs)) or {"chat_id": "1", "message_id": 42})
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: plain.append(text))
    text_q = {**_choice_entry("ib-3"), "control": {"type": "text"}}
    push_new(conn, [_choice_entry("ib-1", "urgent"), _choice_entry("ib-2", "urgent"), {**text_q, "priority": "urgent"}], now=datetime(2026, 11, 23, 12, 0, tzinfo=LOCAL), ui="https://x")
    assert [pairs[0][1] for _, pairs in cards[:2]] == ["ib:ib-1:a", "ib:ib-2:a"]
    assert cards[2] == ("telegram:1", [])
    assert plain == []


def test_a_failed_button_send_falls_back_to_text(conn, monkeypatch):
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:1")
    plain = []
    monkeypatch.setattr("agent_inbox.notify.hermes_card", lambda to, text, pairs: False)
    monkeypatch.setattr("agent_inbox.notify.hermes_send", lambda to, text: plain.append(text))
    push_new(conn, [_choice_entry(priority="urgent")], now=datetime(2026, 11, 23, 12, 0, tzinfo=LOCAL), ui="https://x")
    assert len(plain) == 1 and "1. Tauri" in plain[0]


@pytest.mark.parametrize(("transition", "outcome"), [
    ("web", "Answered via web: a"),
    ("chat", "Answered via chat: a"),
    ("cli", "Answered via cli: a"),
    ("literal text", "Answered via web: explain &lt;b&gt; &amp; **Markdown**"),
    ("long text", "Answered via web: " + "x" * 511 + "…"),
    ("long title and text", "Answered via web: " + "x" * 511 + "…"),
    ("withdrawn", "Withdrawn"),
    ("superseded", "Superseded"),
    ("expired", "Expired"),
    ("telegram", None),
    ("unsent", None),
])
def test_settled_urgent_card(conn, monkeypatch, transition, outcome):
    from agent_inbox import notify, serve

    destination = {"chat_id": "-123", "message_id": 42}
    edits, notes = [], []
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "" if transition == "unsent" else "telegram")
    monkeypatch.setattr(notify, "hermes_card", lambda to, text, pairs: destination)

    def edit_card(chat, message, text):
        assert len(text) <= 4096
        edits.append((chat, message, text))
        return {"ok": True}

    monkeypatch.setattr(notify, "hermes_edit_card", edit_card)
    monkeypatch.setattr(notify, "hermes_send", lambda to, text: notes.append(text))
    long_answer = transition in ("long text", "long title and text")
    title = "x" * 3800 if transition == "long title and text" else "Which split?"
    control = {"type": "text"} if long_answer or transition == "literal text" else _choice_entry()["control"]
    raw = validate_request({
        "title": title, "priority": "urgent", "control": control, "topic": "tp-fixture",
    }, "ask")
    entry = store.create_entry(conn, "ask", raw, script="test")
    eid = entry["id"]
    notify.push_pending(conn, ui="https://x")
    stored = conn.execute("SELECT telegram_card FROM entries WHERE id = %s", (eid,)).fetchone()["telegram_card"]
    if transition == "unsent":
        assert stored is None
    else:
        assert {key: stored[key] for key in destination} == destination

    # The home channel may have moved since the send.
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram:456")
    if transition == "withdrawn":
        store.withdraw(conn, eid)
    elif transition == "superseded":
        newer = store.create_entry(conn, "ask", raw, script="test")
        store.supersede(conn, eid, by=newer["id"])
    elif transition == "expired":
        conn.execute("UPDATE entries SET expires_at = now() WHERE id = %s", (eid,))
        assert serve.expire_due(conn) == 1
    elif transition == "literal text":
        store.answer(conn, eid, "explain <b> & **Markdown**", via="web")
    elif long_answer:
        value = "x" * 5000
        store.answer(conn, eid, value, via="web")
        saved = conn.execute("SELECT answer FROM entries WHERE id = %s", (eid,)).fetchone()
        assert saved["answer"]["value"] == value
    else:
        store.answer(conn, eid, "a", via="web" if transition == "unsent" else transition)

    serve.sweep(conn)
    serve.sweep(conn)
    if outcome:
        header = "" if transition == "long title and text" else f"🚨 Urgent: <b>{title}</b>\n"
        assert edits == [("-123", 42, f"{header}{eid}\n<a href=\"https://x/e/{eid}\">Open details</a>\n\n{outcome}")]
        assert notes == []
    else:
        assert edits == []


def test_telegram_card_edit_uses_explicit_html(monkeypatch):
    def unexpected_formatter(text):
        pytest.fail(f"Settled card went through Hermes formatting: {text}")

    edit = AsyncMock()
    config = SimpleNamespace(platforms={"telegram": SimpleNamespace(token="fixture", extra={})})
    for name, module in {
        "hermes_cli.send_cmd": SimpleNamespace(_load_hermes_env=lambda: None),
        "gateway.config": SimpleNamespace(
            Platform=SimpleNamespace(TELEGRAM="telegram"), load_gateway_config=lambda: config,
        ),
        "plugins.platforms.telegram.standalone": SimpleNamespace(
            _telegram_bot=lambda *_: SimpleNamespace(edit_message_text=edit),
            _telegram_format=unexpected_formatter,
        ),
        "telegram": SimpleNamespace(InlineKeyboardButton=None, InlineKeyboardMarkup=None),
        "telegram.error": SimpleNamespace(BadRequest=type("BadRequest", (Exception,), {})),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    path = Path(__file__).resolve().parents[1] / "hermes-plugin/inbox-buttons/__init__.py"
    spec = importlib.util.spec_from_file_location("inbox_buttons", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    text = '<a href="https://x/e/ib-demo">Open details</a>\n\nAnswered via web: explain &lt;b&gt;'
    assert asyncio.run(plugin._send("telegram:-123", text, [], edit_message=42)) == {"ok": True}
    edit.assert_awaited_once_with(
        chat_id=-123, message_id=42, text=text, parse_mode="HTML",
        reply_markup=None, disable_web_page_preview=True,
    )

    edit.side_effect = sys.modules["telegram.error"].BadRequest("Message to edit not found")
    assert asyncio.run(plugin._send("telegram:-123", text, [], edit_message=42)) == {
        "ok": False, "terminal": True, "error": "Message to edit not found",
    }


@pytest.mark.parametrize("failure", ["deleted", "timeout", "recovers"])
def test_failed_card_edit_stops_or_backs_off(conn, monkeypatch, failure):
    from agent_inbox import notify

    monkeypatch.setattr(notify, "hermes_card", lambda *_: {"chat_id": "-123", "message_id": 42})
    monkeypatch.setattr(notify, "notify_mac", lambda *_: None)
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram")
    now = 1000.0
    monkeypatch.setattr(notify, "time", lambda: now)
    calls = []

    def run(*args, **kwargs):
        calls.append(args[0])
        if failure == "deleted":
            return SimpleNamespace(
                returncode=1, stdout='startup\n{"ok": false, "terminal": true, "error": "Message to edit not found"}\n',
                stderr="",
            )
        if failure == "recovers" and len(calls) == 2:
            return SimpleNamespace(returncode=0, stdout='{"ok": true}', stderr="")
        raise notify.subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(notify.subprocess, "run", run)
    raw = validate_request({
        "title": "Which split?", "priority": "urgent", "control": {"type": "text"}, "topic": "tp-fixture",
    }, "ask")
    eid = store.create_entry(conn, "ask", raw, script="test")["id"]
    notify.push_pending(conn, ui="https://x")
    store.withdraw(conn, eid)

    for offset in (0, 1, 59, 60, 359, 360, 10000):
        now = 1000 + offset
        notify.settle_cards(conn)
        expected = 1 + (failure != "deleted" and offset >= 60) + (failure == "timeout" and offset >= 360)
        assert len(calls) == expected
    saved = conn.execute("SELECT telegram_card FROM entries WHERE id = %s", (eid,)).fetchone()["telegram_card"]
    assert saved.get("edit_failed", False) is (failure != "recovers")
    assert saved.get("settled", False) is (failure == "recovers")
