import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent_registry import lifecycle, session_state, store


def _write_child_store(root: Path, child_id: str, parent_id: str) -> None:
    chat = root / "ws" / child_id
    chat.mkdir(parents=True)
    db = chat / "store.db"
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE meta (key TEXT, value TEXT)")
        meta = {
            "agentId": child_id,
            "subagentInfo": {"parentAgentId": parent_id, "rootParentAgentId": parent_id},
        }
        con.execute(
            "INSERT INTO meta (key, value) VALUES ('0', ?)",
            (json.dumps(meta).encode("utf-8").hex(),),
        )
        con.commit()
    finally:
        con.close()


def test_cursor_end_then_ensure_within_window_does_not_reregister(tmp_registry, monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_END_TOMBSTONE_SECONDS", "5")
    lifecycle.ensure("cursor", "race-1", "/proj")
    lifecycle.end("cursor", "race-1")
    again = lifecycle.ensure("cursor", "race-1", "/proj")
    assert again.get("skipped") is True
    assert again.get("reason") == "recently_ended"
    assert store.load().sessions == []


def test_cursor_ensure_after_tombstone_window_registers(tmp_registry, monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_END_TOMBSTONE_SECONDS", "5")
    lifecycle.ensure("cursor", "race-2", "/proj")
    lifecycle.end("cursor", "race-2")
    stone = session_state.tombstone_path("cursor", "race-2")
    old = (datetime.now(timezone.utc) - timedelta(seconds=6)).isoformat()
    stone.write_text(json.dumps({"ended_at": old}) + "\n", encoding="utf-8")
    again = lifecycle.ensure("cursor", "race-2", "/proj")
    assert again.get("created") is True
    assert [s.session_id for s in store.load().sessions] == ["race-2"]


def test_claude_end_then_ensure_still_reregisters(tmp_registry):
    lifecycle.ensure("claude", "c-race", "/proj")
    lifecycle.end("claude", "c-race")
    again = lifecycle.ensure("claude", "c-race", "/proj")
    assert again.get("created") is True
    assert [s.session_id for s in store.load().sessions] == ["c-race"]


def test_cursor_child_links_to_parent_from_store(tmp_registry, tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_child_store(tmp_path, "child-a", "parent-a")
    lifecycle.ensure("cursor", "parent-a", "/proj")
    child = lifecycle.ensure("cursor", "child-a", "/proj")
    assert child["session"]["parent_session_id"] == "parent-a"
    row = next(s for s in store.load().sessions if s.session_id == "child-a")
    assert row.parent_session_id == "parent-a"


def test_cursor_parent_end_cascades_to_linked_child(tmp_registry, tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_child_store(tmp_path, "child-b", "parent-b")
    lifecycle.ensure("cursor", "parent-b", "/proj")
    lifecycle.ensure("cursor", "child-b", "/proj")
    lifecycle.end("cursor", "parent-b")
    assert store.load().sessions == []


def test_cursor_child_not_registered_after_parent_ended(tmp_registry, tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_child_store(tmp_path, "child-c", "parent-c")
    lifecycle.ensure("cursor", "parent-c", "/proj")
    lifecycle.end("cursor", "parent-c")
    skipped = lifecycle.ensure("cursor", "child-c", "/proj")
    assert skipped.get("skipped") is True
    assert skipped.get("reason") == "parent_ended"
    assert store.load().sessions == []


def test_cursor_child_still_skipped_after_parent_tombstone_window(
    tmp_registry, tmp_path, monkeypatch
):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    monkeypatch.setenv("AGENT_REGISTRY_END_TOMBSTONE_SECONDS", "5")
    _write_child_store(tmp_path, "child-d", "parent-d")
    lifecycle.ensure("cursor", "parent-d", "/proj")
    lifecycle.end("cursor", "parent-d")
    stone = session_state.tombstone_path("cursor", "parent-d")
    old = (datetime.now(timezone.utc) - timedelta(seconds=6)).isoformat()
    stone.write_text(json.dumps({"ended_at": old}) + "\n", encoding="utf-8")
    skipped = lifecycle.ensure("cursor", "child-d", "/proj")
    assert skipped.get("skipped") is True
    assert skipped.get("reason") == "parent_ended"
    assert store.load().sessions == []


def test_cursor_ensure_with_unknown_parent_still_registers(tmp_registry):
    created = lifecycle.ensure(
        "cursor", "s1", "/proj", parent_session="parent-1"
    )
    assert created.get("created") is True
    assert created["session"]["parent_session_id"] == "parent-1"


def test_cursor_heartbeat_ends_child_after_parent_ended(
    tmp_registry, tmp_path, monkeypatch
):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    lifecycle.ensure("cursor", "parent-e", "/proj")
    lifecycle.ensure("cursor", "child-e", "/proj")
    _write_child_store(tmp_path, "child-e", "parent-e")
    lifecycle.end("cursor", "parent-e")
    # Parent cascade only ends children already linked. This child was
    # registered before the store named its parent.
    assert any(s.session_id == "child-e" for s in store.load().sessions)
    beat = lifecycle.heartbeat("cursor", "child-e", status="working")
    assert beat.get("skipped") is True
    assert beat.get("reason") == "parent_ended"
    assert store.load().sessions == []


def test_cursor_suffixed_session_single_row_and_ends_on_end(tmp_registry):
    from agent_registry import archive

    ensured = lifecycle.ensure("cursor", "x:1", "/proj", model="unknown")
    assert ensured["created"] is True
    assert ensured["session"]["session_id"] == "x"
    assert [s.session_id for s in store.load().sessions] == ["x"]

    beat = lifecycle.heartbeat("cursor", "x", status="working", model="default")
    assert beat["skipped"] is False
    assert beat["session"]["status"] == "working"
    assert beat["session"]["model"] == "default"
    assert [s.session_id for s in store.load().sessions] == ["x"]

    stop = lifecycle.heartbeat("cursor", "x", status="idle")
    assert stop["skipped"] is False
    assert stop["session"]["status"] == "idle"

    ended = lifecycle.end("cursor", "x:1")
    assert ended["ok"] is True
    assert store.load().sessions == []
    events = [e for e in archive.read_events() if (e.get("session") or {}).get("session_id") == "x"]
    assert len(events) == 1


def test_cursor_overlapping_suffixes_stay_live_until_last_end(tmp_registry):
    lifecycle.ensure("cursor", "x:7", "/proj")
    lifecycle.ensure("cursor", "x:8", "/proj")
    assert [s.session_id for s in store.load().sessions] == ["x"]

    end_first = lifecycle.end("cursor", "x:8")
    assert end_first["ok"] is True
    assert end_first["reason"] == "suffix_ended"
    assert [s.session_id for s in store.load().sessions] == ["x"]

    beat = lifecycle.heartbeat("cursor", "x", status="working")
    assert beat["skipped"] is False

    # Duplicate end of :8 while :7 is still live must keep x alive.
    dup = lifecycle.end("cursor", "x:8")
    assert dup["reason"] == "suffix_ended"
    assert [s.session_id for s in store.load().sessions] == ["x"]

    end_last = lifecycle.end("cursor", "x:7")
    assert end_last["ok"] is True
    assert store.load().sessions == []


def test_cursor_sequential_suffixes_clear_base_tombstone_and_block_bare_race(tmp_registry, monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_END_TOMBSTONE_SECONDS", "5")
    lifecycle.ensure("cursor", "x:1", "/proj")
    lifecycle.end("cursor", "x:1")
    assert store.load().sessions == []

    # Same raw suffix within tombstone window is still blocked.
    dup_start = lifecycle.ensure("cursor", "x:1", "/proj")
    assert dup_start.get("skipped") is True
    assert dup_start.get("reason") == "recently_ended"

    # A new :2 turn within the window registers the single bare row cleanly.
    next_turn = lifecycle.ensure("cursor", "x:2", "/proj")
    assert next_turn.get("created") is True
    assert next_turn["session"]["session_id"] == "x"

    lifecycle.end("cursor", "x:2")
    assert store.load().sessions == []

    # A bare ping/ensure racing the last end is still blocked by the base tombstone.
    bare_race = lifecycle.ensure("cursor", "x", "/proj")
    assert bare_race.get("skipped") is True
    assert bare_race.get("reason") == "recently_ended"
    assert store.load().sessions == []


def test_cursor_missed_start_ends_on_suffixed_end(tmp_registry):
    lifecycle.ensure("cursor", "x", "/proj")
    assert [s.session_id for s in store.load().sessions] == ["x"]
    lifecycle.end("cursor", "x:1")
    assert store.load().sessions == []


def test_non_cursor_colon_suffix_is_not_stripped(tmp_registry):
    out = lifecycle.ensure("claude", "c:1", "/proj")
    assert out["session"]["session_id"] == "c:1"
    assert [s.session_id for s in store.load().sessions] == ["c:1"]
