import json
import http.client

from agent_registry import ops, usage
from agent_registry.daemon import serve_in_thread, stop_server


def test_process_slash_title_parses_usage(monkeypatch):
    monkeypatch.setattr(
        usage.subprocess,
        "run",
        lambda *a, **k: type(
            "R",
            (),
            {
                "returncode": 0,
                "stdout": "/Users/x/.nvm/versions/node/v20/bin/claude -p /usage\n",
            },
        )(),
    )
    assert usage.process_slash_title(12345) == "/usage"


def test_process_slash_title_quoted(monkeypatch):
    monkeypatch.setattr(
        usage.subprocess,
        "run",
        lambda *a, **k: type(
            "R",
            (),
            {"returncode": 0, "stdout": 'claude -p "/usage"\n'},
        )(),
    )
    assert usage.process_slash_title(99) == "/usage"


def test_process_slash_title_none_without_slash(monkeypatch):
    monkeypatch.setattr(
        usage.subprocess,
        "run",
        lambda *a, **k: type(
            "R",
            (),
            {"returncode": 0, "stdout": "claude --resume abc\n"},
        )(),
    )
    assert usage.process_slash_title(1) is None


def test_live_titles_empty_claude_from_process_slash(tmp_registry, monkeypatch):
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: True)
    monkeypatch.setattr(
        "agent_registry.usage.process_slash_title",
        lambda pid: "/usage" if pid == 4242 else None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_first_prompt",
        lambda sid: None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda sid: None,
    )
    ops.register(
        agent_type="claude",
        session_id="usage-live",
        directory="/tmp",
        pid=4242,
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
        match = next(r for r in rows if r["session_id"] == "usage-live")
        assert match["title"] == "/usage"
    finally:
        stop_server(httpd)
