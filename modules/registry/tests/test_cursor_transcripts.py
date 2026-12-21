import json
import sqlite3
from pathlib import Path

from agent_registry import cli, cursor_transcripts, lifecycle, ops, store
from agent_registry.models import Session


CLASSIC_ID = "a1e189d2-4425-4274-8c5e-fca792153342"
AGENTS_ID = "0b8d0ee4-0712-4031-b302-9baee52bc02c"
CLI_ID = "88f0ca3f-d906-4918-a421-42152ad800aa"
WS = "/Users/tjdsneto/cursor-0080-ws"
ENCODED = "Users-tjdsneto-cursor-0080-ws"


def _jsonl(path: Path, marker: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"role": "user", "message": {"content": marker}}) + "\n", encoding="utf-8")


def _stores(tmp_path, monkeypatch):
    classic = tmp_path / "cursor-projects"
    agents = tmp_path / "agents-projects"
    chats = tmp_path / "chats"
    db = tmp_path / "state.vscdb"
    monkeypatch.setenv("CURSOR_PROJECTS_DIR", str(classic))
    monkeypatch.setenv("CURSOR_AGENTS_PROJECTS_DIR", str(agents))
    monkeypatch.setenv("CURSOR_CHATS_DIR", str(chats))
    monkeypatch.setenv("CURSOR_STATE_VSCDB", str(db))
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE composerHeaders (composerId TEXT, value TEXT)")
    con.execute("CREATE TABLE cursorDiskKV (key TEXT, value TEXT)")
    con.commit()
    con.close()
    return classic, agents, chats, db


def _composer(db: Path, session_id: str) -> None:
    con = sqlite3.connect(db)
    con.execute("INSERT INTO composerHeaders (composerId, value) VALUES (?, ?)", (session_id, "{}"))
    con.commit()
    con.close()


def test_classify_three_kinds_and_unknown(tmp_path, monkeypatch):
    _classic, _agents, chats, db = _stores(tmp_path, monkeypatch)
    (chats / "hash" / CLI_ID).mkdir(parents=True)
    assert cursor_transcripts.classify_kind(cursor_version="headless") == "agents"
    assert cursor_transcripts.classify_kind(
        transcript_path=str(tmp_path / "agents-projects" / "ws" / "agent-transcripts" / "x" / "x.jsonl")
    ) == "agents"
    assert cursor_transcripts.classify_kind(cursor_version="3.35.12") == "classic"
    assert cursor_transcripts.classify_kind(
        cursor_version="2026.12.15-99da7c2", session_id=CLI_ID
    ) == "cli"
    assert cursor_transcripts.classify_kind(cursor_version="3") is None
    assert cursor_transcripts.classify_kind(cursor_version="2026.12.15-99da7c2") is None
    assert cursor_transcripts.classify_kind(cli_process=True) is None
    _composer(db, CLASSIC_ID)
    (chats / "hash" / CLASSIC_ID).mkdir(parents=True)
    assert cursor_transcripts.classify_kind(
        cursor_version="2026.12.15-99da7c2", session_id=CLASSIC_ID
    ) is None


def test_resolve_opens_the_store_that_kind_wrote(tmp_path, monkeypatch):
    classic, agents, chats, _db = _stores(tmp_path, monkeypatch)
    classic_path = classic / ENCODED / "agent-transcripts" / CLASSIC_ID / f"{CLASSIC_ID}.jsonl"
    agents_path = agents / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    wrong_agents = classic / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    cli_path = classic / ENCODED / "agent-transcripts" / CLI_ID / f"{CLI_ID}.jsonl"
    _jsonl(classic_path, "CLASSIC-0080")
    _jsonl(agents_path, "GLASS-0080")
    _jsonl(wrong_agents, "resume-only")
    _jsonl(cli_path, "GAMMA-0079-C-AGE")
    (chats / "hash" / CLI_ID).mkdir(parents=True)

    classic_hit = cursor_transcripts.resolve_transcript(CLASSIC_ID, kind="classic", directory=WS)
    assert classic_hit["found"] is True
    assert classic_hit["path"] == str(classic_path)
    assert classic_hit["store"] == "classic"
    assert "CLASSIC-0080" in Path(classic_hit["path"]).read_text(encoding="utf-8")

    agents_hit = cursor_transcripts.resolve_transcript(AGENTS_ID, kind="agents", directory=WS)
    assert agents_hit["path"] == str(agents_path)
    assert agents_hit["store"] == "agents"
    text = Path(agents_hit["path"]).read_text(encoding="utf-8")
    assert "GLASS-0080" in text
    assert "resume-only" not in text
    assert agents_hit["path"] != str(wrong_agents)

    cli_hit = cursor_transcripts.resolve_transcript(CLI_ID, kind="cli", directory=WS)
    assert cli_hit["path"] == str(cli_path)
    assert cli_hit["store"] == "cli"

    unknown = cursor_transcripts.resolve_transcript(AGENTS_ID, kind=None, directory=WS)
    assert unknown["found"] is False
    assert unknown["path"] is None
    assert unknown["reason"] == "unknown_kind"


def test_store_map_lists_every_cursor_store(tmp_path, monkeypatch):
    _stores(tmp_path, monkeypatch)
    ids = {row["id"] for row in cursor_transcripts.store_map()}
    assert ids == {
        "classic-jsonl",
        "agents-jsonl",
        "cli-jsonl",
        "cli-chats",
        "grok-sessions",
        "composer",
    }


def test_old_row_without_kind_still_loads(tmp_registry):
    payload = {
        "registry_id": "r",
        "session_id": "s",
        "agent_type": "cursor",
        "directory": "/p",
        "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    }
    sess = Session.from_dict(payload)
    assert sess.cursor_chat_kind is None
    tmp_registry.write_text(json.dumps({"version": 1, "sessions": [payload]}), encoding="utf-8")
    loaded = store.load().sessions[0]
    assert loaded.cursor_chat_kind is None
    assert loaded.session_id == "s"


def test_ensure_records_kind_and_later_cli_resume_does_not_rewrite(tmp_registry, tmp_path, monkeypatch):
    classic, agents, chats, db = _stores(tmp_path, monkeypatch)
    _composer(db, AGENTS_ID)
    agents_path = agents / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    _jsonl(agents_path, "GLASS-0080")
    created = lifecycle.ensure(
        "cursor", AGENTS_ID, WS, cursor_version="headless", transcript_path=None
    )
    assert created["session"]["cursor_chat_kind"] == "agents"
    (chats / "hash" / AGENTS_ID).mkdir(parents=True)
    _jsonl(classic / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl", "resume-only")
    again = lifecycle.ensure(
        "cursor",
        AGENTS_ID,
        WS,
        cursor_version="2026.12.15-99da7c2",
    )
    assert again["session"]["cursor_chat_kind"] == "agents"
    row = next(s for s in store.load().sessions if s.session_id == AGENTS_ID)
    assert row.cursor_chat_kind == "agents"
    hit = cursor_transcripts.resolve_transcript(AGENTS_ID, kind=row.cursor_chat_kind, directory=WS)
    assert hit["path"] == str(agents_path)


def test_replace_keeps_first_kind(tmp_registry):
    ops.register(
        agent_type="cursor",
        session_id="sid",
        directory="/p",
        cursor_chat_kind="classic",
    )
    replaced = ops.register(
        agent_type="cursor",
        session_id="sid",
        directory="/p",
        cursor_chat_kind="cli",
        replace=True,
    )
    assert replaced.cursor_chat_kind == "classic"


def test_cursor_transcript_command_reports_path(tmp_registry, tmp_path, monkeypatch, capsys):
    classic, agents, _chats, _db = _stores(tmp_path, monkeypatch)
    agents_path = agents / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    _jsonl(agents_path, "GLASS-0080")
    _jsonl(classic / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl", "resume-only")
    ops.register(
        agent_type="cursor",
        session_id=AGENTS_ID,
        directory=WS,
        cursor_chat_kind="agents",
    )
    assert cli.main(["cursor-transcript", AGENTS_ID]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["path"] == str(agents_path)
    assert out["store"] == "agents"
    assert out["kind"] == "agents"


def test_lookup_keeps_kind_after_unregister(tmp_registry, tmp_path, monkeypatch, capsys):
    classic, agents, _chats, _db = _stores(tmp_path, monkeypatch)
    agents_path = agents / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    wrong = classic / ENCODED / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
    _jsonl(agents_path, "GLASS-0080")
    _jsonl(wrong, "resume-only")
    created = lifecycle.ensure(
        "cursor", AGENTS_ID, WS, cursor_version="headless", transcript_path=None
    )
    assert created["session"]["cursor_chat_kind"] == "agents"
    lifecycle.end("cursor", AGENTS_ID)
    assert cli.main(["cursor-transcript", AGENTS_ID]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["kind"] == "agents"
    assert out["path"] == str(agents_path)
    assert out["path"] != str(wrong)
    assert cursor_transcripts.registry_kinds()[AGENTS_ID] == "agents"


def test_unregistered_cli_end_records_cli(tmp_registry, tmp_path, monkeypatch):
    _classic, _agents, chats, _db = _stores(tmp_path, monkeypatch)
    (chats / "hash" / CLI_ID).mkdir(parents=True)
    out = lifecycle.end(
        "cursor",
        CLI_ID,
        directory=WS,
        cursor_version="2026.12.15-99da7c2",
    )
    assert out["reason"] == "archived_unregistered"
    recorded = cursor_transcripts.recorded_session(CLI_ID)
    assert recorded is not None
    assert recorded["cursor_chat_kind"] == "cli"


def test_unregistered_end_without_signal_stays_unknown(tmp_registry, tmp_path, monkeypatch):
    _stores(tmp_path, monkeypatch)
    lifecycle.end("cursor", "no-signal", directory=WS)
    recorded = cursor_transcripts.recorded_session("no-signal")
    assert recorded is not None
    assert recorded.get("cursor_chat_kind") in (None, "")
