import json
import http.client
import sqlite3
from pathlib import Path

from agent_registry import ops, usage
from agent_registry.daemon import serve_in_thread, stop_server


PREAMBLE = """# You are an ana agent

The ana autopilot launched you, unattended, as the agent `reviewer` of the project `am-videos`.

## This run

You were started for items 0254, 0255, 0256, waiting for you now. Your prompt says how to choose among them.
"""


def _write_codex_db(path: Path, session_id: str, title: str, first: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(
        """
        CREATE TABLE threads (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            first_user_message TEXT NOT NULL DEFAULT ''
        )
        """
    )
    con.execute(
        "INSERT INTO threads (id, title, first_user_message) VALUES (?, ?, ?)",
        (session_id, title, first),
    )
    con.commit()
    con.close()


def test_parse_ana_board_title_role_and_items():
    assert usage.parse_ana_board_title(PREAMBLE) == "reviewer · 0254, 0255, 0256"


def test_parse_ana_board_title_role_only():
    text = "as the agent `shipper` of the project `x`."
    assert usage.parse_ana_board_title(text) == "shipper"


def test_parse_ana_board_title_rejects_non_ana():
    assert usage.parse_ana_board_title("Casual Codex chat about refactoring") is None


def test_codex_ana_board_title_from_sqlite(tmp_path):
    db = tmp_path / "state_5.sqlite"
    sid = "01a22e01-2734-7d51-befb-eb3efbee17f7"
    _write_codex_db(db, sid, PREAMBLE)
    assert usage.codex_ana_board_title(sid, db_path=db) == "reviewer · 0254, 0255, 0256"


def test_codex_ana_board_title_falls_back_to_first_user_message(tmp_path):
    db = tmp_path / "state_5.sqlite"
    sid = "sess-first"
    _write_codex_db(db, sid, "not ana", first=PREAMBLE)
    assert usage.codex_ana_board_title(sid, db_path=db) == "reviewer · 0254, 0255, 0256"


def test_live_titles_empty_codex_from_ana_preamble(tmp_registry, monkeypatch, tmp_path):
    db = tmp_path / "state_5.sqlite"
    sid = "codex-ana-live"
    _write_codex_db(db, sid, PREAMBLE)
    real = usage.codex_ana_board_title
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.codex_ana_board_title",
        lambda session_id, db_path=None: real(session_id, db_path=db),
    )
    ops.register(
        agent_type="codex",
        session_id=sid,
        directory="/tmp",
    )
    httpd = serve_in_thread("127.0.0.1", 0)
    port = httpd.server_address[1]
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/live")
        body = json.loads(conn.getresponse().read().decode())
        conn.close()
        rows = [
            r
            for bucket in ("active", "stale", "attention")
            for r in body.get(bucket) or []
        ]
        match = next(r for r in rows if r["session_id"] == sid)
        assert match["title"] == "reviewer · 0254, 0255, 0256"
    finally:
        stop_server(httpd)


HOOK = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "registry-hook"
BIN = Path(__file__).resolve().parents[1] / "bin" / "agent-registry"


def test_registry_hook_applies_env_title_for_codex(tmp_path):
    import os
    import socket
    import subprocess

    registry = tmp_path / "registry.json"
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = {
        **os.environ,
        "AGENT_REGISTRY_PATH": str(registry),
        "AGENT_REGISTRY_BIN": str(BIN),
        "AGENT_REGISTRY_SUMMARY_PROVIDER": "off",
        "AGENT_REGISTRY_TITLE": "worker · 0256",
        "AGENT_REGISTRY_DAEMON_PORT": str(port),
        "AGENT_REGISTRY_DAEMON_START_TIMEOUT": "5",
    }
    env.pop("ANA_RUN_DIR", None)
    env.pop("ANA_SESSION_ID", None)
    payload = {
        "session_id": "codex-env-title",
        "cwd": str(tmp_path),
        "hook_event_name": "SessionStart",
    }
    proc = subprocess.run(
        [str(HOOK), "codex", "ensure"],
        input=json.dumps(payload),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert registry.is_file(), proc.stderr
    data = json.loads(registry.read_text())
    sessions = data.get("sessions") or data
    match = next(s for s in sessions if s.get("session_id") == "codex-env-title")
    assert match.get("title") == "worker · 0256"
