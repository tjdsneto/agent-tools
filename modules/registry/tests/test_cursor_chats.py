import json
import sqlite3
from pathlib import Path

from agent_registry import cursor_chats


def _write_store(root: Path, session_id: str, meta: dict, *, hex_encode: bool = True) -> None:
    chat = root / "ws" / session_id
    chat.mkdir(parents=True)
    db = chat / "store.db"
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE meta (key TEXT, value TEXT)")
        raw = json.dumps(meta)
        value = raw.encode("utf-8").hex() if hex_encode else raw
        con.execute("INSERT INTO meta (key, value) VALUES ('0', ?)", (value,))
        con.commit()
    finally:
        con.close()


def test_parent_agent_id_reads_hex_subagent_info(tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_store(
        tmp_path,
        "child-1",
        {
            "agentId": "child-1",
            "subagentInfo": {"parentAgentId": "parent-1", "rootParentAgentId": "parent-1"},
        },
    )
    assert cursor_chats.parent_agent_id("child-1") == "parent-1"


def test_parent_agent_id_reads_plain_json_meta(tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_store(
        tmp_path,
        "child-2",
        {"subagentInfo": {"parentAgentId": "parent-2"}},
        hex_encode=False,
    )
    assert cursor_chats.parent_agent_id("child-2") == "parent-2"


def test_parent_agent_id_none_for_root_chat(tmp_path, monkeypatch):
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(tmp_path))
    _write_store(tmp_path, "root-1", {"agentId": "root-1", "name": "New Agent"})
    assert cursor_chats.parent_agent_id("root-1") is None
    assert cursor_chats.parent_agent_id("missing") is None
