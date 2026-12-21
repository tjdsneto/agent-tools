import json

from agent_registry import archive, lifecycle, ops, session_state


def _cursor_events(session_id: str) -> list[dict]:
    return [
        event
        for event in archive.read_events()
        if (event.get("session") or {}).get("session_id") == session_id
    ]


def test_cursor_end_without_register_archives_once(tmp_registry, tmp_path, monkeypatch):
    chats = tmp_path / "chats"
    chat = chats / "ws" / "resume-1"
    chat.mkdir(parents=True)
    (chat / "meta.json").write_text(
        json.dumps({"cwd": "/probe", "hasConversation": True}),
        encoding="utf-8",
    )
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(chats))

    first = lifecycle.end("cursor", "resume-1", directory="/from-hook", model="default")
    second = lifecycle.end("cursor", "resume-1", directory="/from-hook", model="default")

    assert first["reason"] == "archived_unregistered"
    assert second["reason"] == "already_archived"
    events = _cursor_events("resume-1")
    assert len(events) == 1
    sess = events[0]["session"]
    assert sess["directory"] == "/from-hook"
    assert sess["model"] == "default"
    assert session_state.read_state("cursor", "resume-1") is None
    active, stale = ops.list_split()
    assert active == [] and stale == []


def test_cursor_end_without_register_reads_chat_directory(tmp_registry, tmp_path, monkeypatch):
    chats = tmp_path / "chats"
    chat = chats / "ws" / "resume-2"
    chat.mkdir(parents=True)
    (chat / "meta.json").write_text(json.dumps({"cwd": "/probe-ws"}), encoding="utf-8")
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(chats))

    lifecycle.end("cursor", "resume-2")
    events = _cursor_events("resume-2")
    assert len(events) == 1
    assert events[0]["session"]["directory"] == "/probe-ws"


def test_claude_end_without_register_writes_no_archive(tmp_registry):
    out = lifecycle.end("claude", "never-claude")
    assert out["reason"] == "no_sidecar"
    assert _cursor_events("never-claude") == []
    assert archive.read_events() == []


def test_registered_cursor_end_still_archives_once(tmp_registry):
    lifecycle.ensure("cursor", "live-1", "/proj")
    lifecycle.end("cursor", "live-1")
    lifecycle.end("cursor", "live-1")
    events = _cursor_events("live-1")
    assert len(events) == 1
    assert events[0]["reason"] == "unregister"
