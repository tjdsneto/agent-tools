import json
import urllib.request

from agent_registry.daemon import serve_in_thread, stop_server


def test_ps_sample_omits_dead_pid(monkeypatch):
    from agent_registry.usage import sample_process
    monkeypatch.setattr("agent_registry.usage._ps", lambda pid: None)
    assert sample_process(999999) is None

def test_ps_sample_parses(monkeypatch):
    from agent_registry.usage import sample_process
    monkeypatch.setattr("agent_registry.usage._ps", lambda pid: "12.5 4096\n")
    assert sample_process(4) == {"cpu_percent": 12.5, "memory_bytes": 4096 * 1024}

def test_claude_tokens_sum_usage(tmp_path, monkeypatch):
    projects = tmp_path / "projects" / "abc"
    projects.mkdir(parents=True)
    sid = "sess-1"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps({"message": {"usage": {
            "input_tokens": 10, "output_tokens": 2,
            "cache_read_input_tokens": 1, "cache_creation_input_tokens": 4,
        }}}) + "\n" +
        json.dumps({"message": {"usage": {
            "input_tokens": 3, "output_tokens": 5,
            "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
        }}}) + "\n",
        encoding="utf-8",
    )
    from agent_registry.usage import claude_tokens
    assert claude_tokens(sid, projects_root=tmp_path / "projects") == {
        "input_tokens": 13,
        "output_tokens": 7,
        "cache_read_input_tokens": 1,
        "cache_creation_input_tokens": 4,
    }

def test_claude_tokens_count_each_message_once(tmp_path):
    # Claude Code writes one line per content block and repeats the message usage on each.
    projects = tmp_path / "projects" / "abc"
    projects.mkdir(parents=True)
    other = tmp_path / "projects" / "resumed-elsewhere"
    other.mkdir(parents=True)
    sid = "sess-dup"
    usage = {"input_tokens": 10, "output_tokens": 2, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 4}

    def line(mid, block):
        return json.dumps({"type": "assistant", "message": {"id": mid, "content": [block], "usage": usage}}) + "\n"

    (projects / f"{sid}.jsonl").write_text(
        line("msg_1", {"type": "text", "text": "a"})
        + line("msg_1", {"type": "tool_use", "id": "t1"})
        + line("msg_1", {"type": "tool_use", "id": "t2"})
        + line("msg_2", {"type": "text", "text": "b"}),
        encoding="utf-8",
    )
    # A resumed copy of the same message in another project folder is the same API call.
    (other / f"{sid}.jsonl").write_text(line("msg_2", {"type": "text", "text": "b"}), encoding="utf-8")
    from agent_registry.usage import claude_tokens
    assert claude_tokens(sid, projects_root=tmp_path / "projects") == {
        "input_tokens": 20,
        "output_tokens": 4,
        "cache_read_input_tokens": 200,
        "cache_creation_input_tokens": 8,
    }

def test_codex_tokens_use_total(tmp_path):
    root = tmp_path / "sessions" / "2026" / "11" / "17"
    root.mkdir(parents=True)
    sid = "thread-1"
    line = json.dumps({"payload": {"info": {"total_token_usage": {
        "input_tokens": 8, "output_tokens": 1,
        "cached_input_tokens": 2, "cache_write_input_tokens": 0,
        "total_tokens": 9,
    }}}})
    (root / f"rollout-x-{sid}.jsonl").write_text(line + "\n", encoding="utf-8")
    from agent_registry.usage import codex_tokens
    assert codex_tokens(sid, sessions_root=tmp_path / "sessions")["total_tokens"] == 9

def test_codex_tokens_reject_shorter_session_id(tmp_path):
    root = tmp_path / "sessions" / "2026" / "11" / "17"
    root.mkdir(parents=True)
    full_id = "01a1e66c-34e0-74a2-8006-d48332cc1ebc"
    real_name = f"rollout-2026-11-16T19-13-33-{full_id}.jsonl"
    (root / real_name).write_text(
        json.dumps({"payload": {"info": {"total_token_usage": {"total_tokens": 4}}}}) + "\n",
        encoding="utf-8",
    )
    (root / "rollout-x-thread-1.jsonl").write_text(
        json.dumps({"payload": {"info": {"total_token_usage": {"total_tokens": 9}}}}) + "\n",
        encoding="utf-8",
    )
    from agent_registry.usage import codex_tokens
    sessions = tmp_path / "sessions"
    assert codex_tokens("1", sessions_root=sessions) is None
    assert codex_tokens("34e0-74a2-8006-d48332cc1ebc", sessions_root=sessions) is None
    assert codex_tokens("thread-1", sessions_root=sessions)["total_tokens"] == 9
    assert codex_tokens(full_id, sessions_root=sessions)["total_tokens"] == 4

def test_codex_tokens_drop_extra_keys(tmp_path):
    root = tmp_path / "sessions" / "2026" / "11" / "17"
    root.mkdir(parents=True)
    line = json.dumps({"payload": {"info": {"total_token_usage": {
        "input_tokens": 8,
        "output_tokens": "nope",
        "cached_input_tokens": 2,
        "total_tokens": 9,
        "extra": "drop-me",
        "model": "gpt",
    }}}})
    (root / "rollout-x-thread-1.jsonl").write_text(line + "\n", encoding="utf-8")
    from agent_registry.usage import codex_tokens
    assert codex_tokens("thread-1", sessions_root=tmp_path / "sessions") == {
        "input_tokens": 8,
        "cached_input_tokens": 2,
        "total_tokens": 9,
    }

def test_codex_tokens_scan_earlier_chunks(tmp_path, monkeypatch):
    def _no_slurp(self, *args, **kwargs):
        raise AssertionError("full file read")

    monkeypatch.setattr("pathlib.Path.read_bytes", _no_slurp)
    monkeypatch.setattr("agent_registry.usage._CODEX_READ_CHUNK", 48)
    root = tmp_path / "sessions" / "2026" / "11" / "17"
    root.mkdir(parents=True)
    line = json.dumps({"payload": {"info": {"total_token_usage": {"total_tokens": 9}}}})
    (root / "rollout-x-early.jsonl").write_text(
        line + "\n" + ("not-json\n" * 20),
        encoding="utf-8",
    )
    from agent_registry.usage import codex_tokens
    assert codex_tokens("early", sessions_root=tmp_path / "sessions")["total_tokens"] == 9

def test_live_token_error_omits_one_row(tmp_registry, monkeypatch):
    from agent_registry import ops
    ops.register(agent_type="codex", session_id="good", directory="/p")
    ops.register(agent_type="codex", session_id="bad", directory="/p")

    def flaky(session_id, sessions_root=None):
        if session_id == "bad":
            raise ValueError("bad token line")
        return {"total_tokens": 9}

    monkeypatch.setattr("agent_registry.usage.codex_tokens", flaky)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        rows = {row["session_id"]: row for row in live["active"]}
        assert rows["good"]["tokens"]["total_tokens"] == 9
        assert "tokens" not in rows["bad"]
    finally:
        stop_server(httpd)

def test_live_attaches_usage_and_does_not_write_registry(tmp_registry, monkeypatch):
    from agent_registry import ops

    # Isolate from the real Cursor machine: open-chat discovery and title sync
    # may persist rows; this test only checks that attach_usage is read-only.
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {},
    )
    ops.register(agent_type="claude", session_id="s1", directory="/p", pid=1)
    before = tmp_registry.read_text()
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        row = live["active"][0]
        assert "registry_id" not in row
        assert "cpu_percent" not in row or isinstance(row["cpu_percent"], float)
        assert tmp_registry.read_text() == before
    finally:
        stop_server(httpd)


def test_open_cursor_ids_are_the_selected_chats_of_open_windows(tmp_path, monkeypatch):
    import sqlite3

    from agent_registry.usage import open_cursor_session_ids

    monkeypatch.setattr(
        "agent_registry.usage.cursor_window_projects", lambda: {"demo"}
    )
    root = tmp_path / "workspaceStorage"
    open_ws = root / "aaa"
    open_ws.mkdir(parents=True)
    (open_ws / "workspace.json").write_text(
        json.dumps({"folder": "file:///Users/x/projects/demo"}),
        encoding="utf-8",
    )
    closed = root / "bbb"
    closed.mkdir()
    (closed / "workspace.json").write_text(
        json.dumps({"folder": "file:///Users/x/projects/other"}),
        encoding="utf-8",
    )

    def write_db(folder, ids):
        con = sqlite3.connect(folder / "state.vscdb")
        con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
        con.execute(
            "INSERT INTO ItemTable VALUES (?, ?)",
            ("composer.composerData", json.dumps({"selectedComposerIds": ids})),
        )
        con.commit()
        con.close()

    write_db(open_ws, ["chat-open"])
    write_db(closed, ["chat-closed"])
    assert open_cursor_session_ids(root) == {"chat-open"}


def test_open_cursor_chats_match_multi_root_code_workspace(tmp_path, monkeypatch):
    """Cursor titles multi-root windows as '<name> (Workspace)' and stores a
    workspace.json `workspace` URI to the .code-workspace file — not `folder`.
    """
    import sqlite3

    from agent_registry.usage import open_cursor_chats

    monkeypatch.setattr(
        "agent_registry.usage.cursor_window_projects",
        lambda: {"obra-manager"},  # normalized; raw title ends with " (Workspace)"
    )
    root = tmp_path / "workspaceStorage"
    ws = root / "multi"
    ws.mkdir(parents=True)
    code_ws = tmp_path / "obra-manager" / "obra-manager.code-workspace"
    code_ws.parent.mkdir(parents=True)
    code_ws.write_text(
        json.dumps({"folders": [{"path": "obra-records"}, {"path": "obra-saas"}]}),
        encoding="utf-8",
    )
    (ws / "workspace.json").write_text(
        json.dumps({"workspace": code_ws.as_uri()}),
        encoding="utf-8",
    )
    con = sqlite3.connect(ws / "state.vscdb")
    con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
    con.execute(
        "INSERT INTO ItemTable VALUES (?, ?)",
        (
            "composer.composerData",
            json.dumps({"selectedComposerIds": ["chat-multi"]}),
        ),
    )
    con.commit()
    con.close()

    found = open_cursor_chats(root)
    assert found == {"chat-multi": str(code_ws.parent)}


def test_cursor_window_projects_strip_workspace_suffix(monkeypatch):
    from agent_registry.usage import cursor_window_projects

    monkeypatch.setattr(
        "agent_registry.usage._cursor_window_titles",
        lambda: [
            "notes.md — obra-manager (Workspace)",
            "README — agent-tools",
            "Focus Proxy",
            "Item-0",
        ],
    )
    assert cursor_window_projects() == {"obra-manager", "agent-tools"}


def test_claude_interrupt_reason_detects_rate_limit(tmp_path):
    from agent_registry.usage import claude_interrupt_reason

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-limit-1"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}),
                json.dumps(
                    {
                        "type": "assistant",
                        "isApiErrorMessage": True,
                        "error": "rate_limit",
                        "apiErrorStatus": 429,
                        "message": {
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "You've hit your 5-hour limit · resets soon",
                                }
                            ],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_interrupt_reason(sid, projects_root=tmp_path / "projects") == "rate_limit"


def test_claude_interrupt_reason_detects_token_limit(tmp_path):
    from agent_registry.usage import claude_interrupt_reason

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-limit-2"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "assistant",
                "isApiErrorMessage": True,
                "error": "invalid_request_error",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Prompt is too long"}],
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_interrupt_reason(sid, projects_root=tmp_path / "projects") == "token_limit"


def test_claude_interrupt_reason_clears_after_continued_turn(tmp_path):
    """Historical rate_limit must not keep Resume lit after the session continues."""
    from agent_registry.usage import claude_interrupt_reason

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-limit-cleared"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "assistant",
                        "isApiErrorMessage": True,
                        "error": "rate_limit",
                        "message": {
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "You've hit your 5-hour limit",
                                }
                            ],
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "user",
                        "message": {"role": "user", "content": "continue"},
                    }
                ),
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "content": [{"type": "text", "text": "Back at it."}],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_interrupt_reason(sid, projects_root=tmp_path / "projects") is None


def test_claude_session_title_prefers_custom_over_ai(tmp_path):
    from agent_registry.usage import claude_session_title

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-title-1"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "ai-title", "aiTitle": "AI guess", "sessionId": sid}),
                json.dumps(
                    {
                        "type": "custom-title",
                        "customTitle": "User rename",
                        "sessionId": sid,
                    }
                ),
                json.dumps({"type": "ai-title", "aiTitle": "Later AI", "sessionId": sid}),
                json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_session_title(sid, projects_root=tmp_path / "projects") == "User rename"


def test_claude_session_title_falls_back_to_ai_title(tmp_path):
    from agent_registry.usage import claude_session_title

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-title-2"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps({"type": "ai-title", "aiTitle": "MCP server over Tailscale", "sessionId": sid})
        + "\n",
        encoding="utf-8",
    )
    assert (
        claude_session_title(sid, projects_root=tmp_path / "projects")
        == "MCP server over Tailscale"
    )


def test_claude_session_model_reads_newest_assistant(tmp_path):
    from agent_registry.usage import claude_session_model

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-model-1"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "model": "claude-opus-4-8",
                            "content": [{"type": "text", "text": "old"}],
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "model": "claude-fable-5",
                            "content": [{"type": "text", "text": "new"}],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_session_model(sid, projects_root=tmp_path / "projects") == "claude-fable-5"


def test_claude_session_model_skips_synthetic(tmp_path):
    from agent_registry.usage import claude_session_model

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-model-synth"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "model": "claude-opus-5-5",
                            "content": [{"type": "text", "text": "ok"}],
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "model": "<synthetic>",
                            "content": [{"type": "text", "text": "No response requested."}],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert claude_session_model(sid, projects_root=tmp_path / "projects") == "claude-opus-5-5"


def test_claude_session_model_default_home_updates_on_new_turn(tmp_path, monkeypatch):
    from agent_registry.usage import claude_session_model

    monkeypatch.setenv("HOME", str(tmp_path))
    projects = tmp_path / ".claude" / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-model-live-home"
    jsonl = projects / f"{sid}.jsonl"

    assert claude_session_model(sid) is None

    jsonl.write_text(
        json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n",
        encoding="utf-8",
    )
    assert claude_session_model(sid) is None

    with jsonl.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "model": "claude-opus-5-5",
                        "content": [{"type": "text", "text": "hello"}],
                    },
                }
            )
            + "\n"
        )
    assert claude_session_model(sid) == "claude-opus-5-5"

    with jsonl.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "model": "claude-fable-5",
                        "content": [{"type": "text", "text": "switched"}],
                    },
                }
            )
            + "\n"
        )
    assert claude_session_model(sid) == "claude-fable-5"


def test_live_fills_null_claude_title_from_jsonl(tmp_registry, monkeypatch, tmp_path):
    from agent_registry import ops

    projects = tmp_path / "projects" / "am"
    projects.mkdir(parents=True)
    sid = "claude-live-title"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "custom-title",
                "customTitle": "Validate engine improvements",
                "sessionId": sid,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: (
            "Validate engine improvements" if session_id == sid else None
        ),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: None,
    )
    ops.register(agent_type="claude", session_id=sid, directory="/am-videos", pid=None)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(
            urllib.request.urlopen(
                f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
            ).read()
        )
        rows = {
            s["session_id"]: s
            for s in live["active"] + live["stale"] + live["attention"]
        }
        assert rows[sid]["title"] == "Validate engine improvements"
    finally:
        stop_server(httpd)


def test_live_fills_null_claude_model_from_jsonl(tmp_registry, monkeypatch):
    from agent_registry import ops

    sid = "claude-live-model"
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: (
            "claude-opus-4-8" if session_id == sid else None
        ),
    )
    ops.register(agent_type="claude", session_id=sid, directory="/am-videos", pid=None)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(
            urllib.request.urlopen(
                f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
            ).read()
        )
        rows = {
            s["session_id"]: s
            for s in live["active"] + live["stale"] + live["attention"]
        }
        assert rows[sid]["model"] == "claude-opus-4-8"
    finally:
        stop_server(httpd)


def test_cursor_composer_names_fall_back_to_composer_data(tmp_path):
    """Older chats often have name only on composerData, not composerHeaders."""
    import sqlite3

    from agent_registry.usage import cursor_composer_names

    db = tmp_path / "state.vscdb"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE composerHeaders (composerId TEXT, value TEXT)")
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO composerHeaders VALUES (?, ?)",
        ("with-header", json.dumps({"name": "From header"})),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            "composerData:data-only",
            json.dumps({"composerId": "data-only", "name": "From composerData"}),
        ),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            "composerData:with-header",
            json.dumps({"composerId": "with-header", "name": "Should not win"}),
        ),
    )
    con.commit()
    con.close()

    names = cursor_composer_names({"with-header", "data-only", "missing"}, db)
    assert names == {
        "with-header": "From header",
        "data-only": "From composerData",
    }


def test_cursor_vscdb_readers_close_sqlite(tmp_path, monkeypatch):
    """Live polls open state.vscdb often; a missed close exhausts FDs."""
    import sqlite3

    from agent_registry import usage

    db = tmp_path / "state.vscdb"
    seed = sqlite3.connect(db)
    seed.execute("CREATE TABLE composerHeaders (composerId TEXT, value TEXT)")
    seed.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value TEXT)")
    seed.execute(
        "CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)"
    )
    seed.execute(
        "INSERT INTO composerHeaders VALUES (?, ?)",
        ("only-header", json.dumps({"name": "Header"})),
    )
    seed.execute(
        "INSERT INTO ItemTable VALUES (?, ?)",
        (
            "composer.composerData",
            json.dumps({"selectedComposerIds": ["only-header"]}),
        ),
    )
    seed.commit()
    seed.close()

    counts = {"open": 0, "close": 0}
    real_connect = sqlite3.connect

    class _TrackingConnection:
        def __init__(self, con: sqlite3.Connection) -> None:
            self._con = con

        def execute(self, *args, **kwargs):
            return self._con.execute(*args, **kwargs)

        def close(self) -> None:
            counts["close"] += 1
            self._con.close()

    def tracking_connect(*args, **kwargs):
        counts["open"] += 1
        return _TrackingConnection(real_connect(*args, **kwargs))

    monkeypatch.setattr(usage.sqlite3, "connect", tracking_connect)

    assert usage.cursor_composer_names({"only-header"}, db) == {
        "only-header": "Header"
    }
    assert usage._selected_composer_ids(db) == {"only-header"}
    assert counts == {"open": 2, "close": 2}


def test_live_marks_an_open_cursor_chat(tmp_registry, monkeypatch):
    from agent_registry import ops

    monkeypatch.setattr(
        "agent_registry.usage.open_cursor_chats", lambda: {"chat-open": "/demo"}
    )
    ops.register(agent_type="cursor", session_id="chat-open", directory="/demo")
    ops.register(agent_type="cursor", session_id="chat-old", directory="/old")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        rows = {s["session_id"]: s for s in live["active"] + live["attention"] + live["stale"]}
        assert rows["chat-open"]["cursor_open"] is True
        assert "cursor_open" not in rows["chat-old"]
    finally:
        stop_server(httpd)


def test_live_registers_an_open_cursor_chat_the_hooks_missed(tmp_registry, monkeypatch):
    monkeypatch.setattr(
        "agent_registry.usage.open_cursor_chats",
        lambda: {"chat-new": "/work/demo"},
    )
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {"chat-new": "Tauri app"},
    )
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        rows = [s for s in live["active"] if s["session_id"] == "chat-new"]
        assert len(rows) == 1
        assert rows[0]["cursor_open"] is True
        assert rows[0]["title"] == "Tauri app"
        assert rows[0]["directory"] == "/work/demo"
        again = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        assert len([s for s in again["active"] if s["session_id"] == "chat-new"]) == 1
    finally:
        stop_server(httpd)


def test_live_fills_null_cursor_title_from_composer_name(tmp_registry, monkeypatch):
    from agent_registry import ops, store

    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: (
            {"hooked": "Cinema wall layout"}
            if "hooked" in session_ids
            else {}
        ),
    )
    ops.register(agent_type="cursor", session_id="hooked", directory="/obra-records")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        rows = {s["session_id"]: s for s in live["active"] + live["stale"] + live["attention"]}
        assert rows["hooked"]["title"] == "Cinema wall layout"
        sess = next(s for s in store.load().sessions if s.session_id == "hooked")
        assert sess.title == "Cinema wall layout"
        assert not (sess.summary or "").strip()
    finally:
        stop_server(httpd)


def test_live_updates_cursor_title_when_composer_renamed(tmp_registry, monkeypatch):
    from agent_registry import ops, store

    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    names = {"chat": "Old name"}
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {
            sid: names[sid] for sid in session_ids if sid in names
        },
    )
    ops.register(
        agent_type="cursor",
        session_id="chat",
        directory="/demo",
        title="Old name",
    )
    names["chat"] = "Renamed in Cursor"
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        live = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
        ).read())
        rows = {s["session_id"]: s for s in live["active"] + live["stale"] + live["attention"]}
        assert rows["chat"]["title"] == "Renamed in Cursor"
        sess = next(s for s in store.load().sessions if s.session_id == "chat")
        assert sess.title == "Renamed in Cursor"
    finally:
        stop_server(httpd)


def _live_rows(httpd):
    live = json.loads(urllib.request.urlopen(
        f"http://127.0.0.1:{httpd.server_address[1]}/api/live"
    ).read())
    return {s["session_id"]: s for s in live["active"] + live["stale"] + live["attention"]}


def _no_model_title(*args, **kwargs):
    raise AssertionError("the live sync must not ask a model for a title")


def test_live_titles_claude_row_from_intent_until_harness_title(tmp_registry, monkeypatch):
    from agent_registry import ops, store, topics

    harness: dict[str, str] = {}
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: harness.get(session_id),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_first_prompt",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr("agent_registry.summarize.generate_summary", _no_model_title)
    monkeypatch.setattr("agent_registry.summarize.call_ollama", _no_model_title)
    ops.register(agent_type="claude", session_id="intent-only", directory="/demo", pid=None)
    topics.set_intent("claude", "intent-only", "Fix untitled board rows")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        assert _live_rows(httpd)["intent-only"]["title"] == "Fix untitled board rows"
        sess = next(s for s in store.load().sessions if s.session_id == "intent-only")
        assert sess.title == "Fix untitled board rows"

        harness["intent-only"] = "Board title fallback"
        assert _live_rows(httpd)["intent-only"]["title"] == "Board title fallback"
        sess = next(s for s in store.load().sessions if s.session_id == "intent-only")
        assert sess.title == "Board title fallback"
    finally:
        stop_server(httpd)


def test_claude_session_first_prompt_prefers_slash_over_meta(tmp_path):
    from agent_registry.usage import FIRST_PROMPT_TITLE_MAX, claude_session_first_prompt

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "slash-usage"
    (projects / f"{sid}.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "isMeta": True,
                        "message": {
                            "role": "user",
                            "content": (
                                "<local-command-caveat>The command below was run "
                                "directly in Claude Code.</local-command-caveat>"
                            ),
                        },
                        "sessionId": sid,
                    }
                ),
                json.dumps(
                    {
                        "type": "user",
                        "message": {
                            "role": "user",
                            "content": (
                                "<command-name>/usage</command-name>\n"
                                "<command-message>usage</command-message>\n"
                                "<command-args></command-args>"
                            ),
                        },
                        "sessionId": sid,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert (
        claude_session_first_prompt(sid, projects_root=tmp_path / "projects") == "/usage"
    )

    long_sid = "long-prompt"
    long_text = "x" * (FIRST_PROMPT_TITLE_MAX + 40)
    (projects / f"{long_sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "user",
                "message": {"role": "user", "content": long_text},
                "sessionId": long_sid,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    capped = claude_session_first_prompt(long_sid, projects_root=tmp_path / "projects")
    assert capped == "x" * FIRST_PROMPT_TITLE_MAX
    assert len(capped) == FIRST_PROMPT_TITLE_MAX


def test_live_titles_claude_row_from_first_prompt_until_harness_title(
    tmp_registry, monkeypatch, tmp_path
):
    from agent_registry import ops, store
    from agent_registry.usage import claude_session_first_prompt as read_first_prompt

    projects = tmp_path / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "prompt-only"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": (
                        "<command-name>/usage</command-name>\n"
                        "<command-message>usage</command-message>"
                    ),
                },
                "sessionId": sid,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert read_first_prompt(sid, projects_root=tmp_path / "projects") == "/usage"

    harness: dict[str, str] = {}
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: harness.get(session_id),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_first_prompt",
        lambda session_id, projects_root=None: (
            read_first_prompt(session_id, projects_root=tmp_path / "projects")
            if session_id == sid
            else None
        ),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr("agent_registry.summarize.generate_summary", _no_model_title)
    monkeypatch.setattr("agent_registry.summarize.call_ollama", _no_model_title)
    ops.register(agent_type="claude", session_id=sid, directory="/demo", pid=None)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        assert _live_rows(httpd)[sid]["title"] == "/usage"
        sess = next(s for s in store.load().sessions if s.session_id == sid)
        assert sess.title == "/usage"

        harness[sid] = "Real harness title"
        assert _live_rows(httpd)[sid]["title"] == "Real harness title"
        sess = next(s for s in store.load().sessions if s.session_id == sid)
        assert sess.title == "Real harness title"
    finally:
        stop_server(httpd)


def test_live_first_prompt_does_not_overwrite_intent_or_harness(
    tmp_registry, monkeypatch
):
    from agent_registry import ops, store, topics

    prompts = {"with-intent": "/usage", "with-harness": "/usage"}
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: (
            "Harness already" if session_id == "with-harness" else None
        ),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_first_prompt",
        lambda session_id, projects_root=None: prompts.get(session_id),
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr("agent_registry.summarize.generate_summary", _no_model_title)
    monkeypatch.setattr("agent_registry.summarize.call_ollama", _no_model_title)
    ops.register(agent_type="claude", session_id="with-intent", directory="/demo", pid=None)
    ops.register(
        agent_type="claude",
        session_id="with-harness",
        directory="/demo",
        pid=None,
        title="Harness already",
    )
    topics.set_intent("claude", "with-intent", "Intent standing in")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        rows = _live_rows(httpd)
        assert rows["with-intent"]["title"] == "Intent standing in"
        assert rows["with-harness"]["title"] == "Harness already"
        by_id = {s.session_id: s for s in store.load().sessions}
        assert by_id["with-intent"].title == "Intent standing in"
        assert by_id["with-harness"].title == "Harness already"
    finally:
        stop_server(httpd)


def test_live_composer_name_beats_intent_for_cursor_row(tmp_registry, monkeypatch):
    from agent_registry import ops, topics

    names: dict[str, str] = {}
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {
            sid: names[sid] for sid in session_ids if sid in names
        },
    )
    ops.register(agent_type="cursor", session_id="chat", directory="/demo")
    topics.set_intent("cursor", "chat", "Intent standing in")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        assert _live_rows(httpd)["chat"]["title"] == "Intent standing in"
        names["chat"] = "Composer name"
        assert _live_rows(httpd)["chat"]["title"] == "Composer name"
    finally:
        stop_server(httpd)


def test_live_leaves_row_untitled_without_any_title_source(tmp_registry, monkeypatch):
    from agent_registry import ops, store

    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {},
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_title",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_first_prompt",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr(
        "agent_registry.usage.claude_session_model",
        lambda session_id, projects_root=None: None,
    )
    monkeypatch.setattr("agent_registry.summarize.generate_summary", _no_model_title)
    monkeypatch.setattr("agent_registry.summarize.call_ollama", _no_model_title)
    ops.register(agent_type="claude", session_id="bare-claude", directory="/demo", pid=None)
    ops.register(agent_type="cursor", session_id="bare-cursor", directory="/demo")
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        rows = _live_rows(httpd)
        assert not rows["bare-claude"].get("title")
        assert not rows["bare-cursor"].get("title")
        assert all(not s.title for s in store.load().sessions)
    finally:
        stop_server(httpd)


def test_claude_files_remembers_paths_and_rescans_after_deletion(tmp_path, monkeypatch):
    from pathlib import Path
    from agent_registry.usage import _claude_files

    root = tmp_path / "projects"
    project = root / "demo"
    project.mkdir(parents=True)
    transcript = project / "session.jsonl"
    transcript.touch()
    listings = []
    original_iterdir = Path.iterdir

    def counted_iterdir(path):
        assert path == root  # Never enumerate the real Claude projects directory.
        listings.append(path)
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", counted_iterdir)
    first = _claude_files(root, "session")
    assert first == [transcript]
    assert len(listings) == 1
    first.clear()  # Callers may sort or otherwise mutate the returned list.
    assert _claude_files(root, "session") == [transcript]
    assert len(listings) == 1

    transcript.unlink()
    assert _claude_files(root, "session") == []
    assert len(listings) == 2
    transcript.touch()  # A miss must not hide a newly created transcript.
    assert _claude_files(root, "session") == [transcript]
    assert len(listings) == 3


def test_claude_files_keeps_roots_separate_and_preserves_multiple_matches(tmp_path):
    from agent_registry.usage import _claude_files

    root = tmp_path / "projects"
    other_root = tmp_path / "other-projects"
    paths = [root / "one" / "session.jsonl", root / "two" / "session.jsonl"]
    other = other_root / "one" / "session.jsonl"
    for path in [*paths, other]:
        path.parent.mkdir(parents=True)
        path.touch()
    assert set(_claude_files(root, "session")) == set(paths)
    assert set(_claude_files(root, "session")) == set(paths)
    assert _claude_files(other_root, "session") == [other]
    paths[0].unlink()
    assert _claude_files(root, "session") == [paths[1]]


def test_claude_files_refreshes_added_transcripts_without_sliding_expiry(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    from agent_registry import usage

    root = tmp_path / "projects"
    old = root / "one" / "session.jsonl"
    new = root / "two" / "session.jsonl"
    old.parent.mkdir(parents=True)
    new.parent.mkdir()
    old.write_text(json.dumps({"type": "custom-title", "customTitle": "Old title"}) + "\n")
    os.utime(old, (100, 100))
    now = [100.0]
    monkeypatch.setattr(usage.time, "monotonic", lambda: now[0])
    listings = []
    original_iterdir = Path.iterdir

    def counted_iterdir(path):
        assert path == root
        listings.append(path)
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", counted_iterdir)
    assert usage.claude_session_title("session", projects_root=root) == "Old title"
    new.write_text(json.dumps({"type": "custom-title", "customTitle": "New title"}) + "\n")
    os.utime(new, (200, 200))
    # Repeated reads must neither enumerate nor extend the discovery deadline.
    for elapsed in (0, 10, 29):
        now[0] = 100.0 + elapsed
        assert usage._claude_files(root, "session") == [old]
        assert len(listings) == 1
    now[0] = 130.0
    assert usage.claude_session_title("session", projects_root=root) == "New title"
    assert set(usage._claude_files(root, "session")) == {old, new}
    assert len(listings) == 2


def _codex_events(*payloads):
    return "".join(json.dumps({"type": "event_msg", "payload": p}) + "\n" for p in payloads)


def _rate_limits(primary_pct, secondary_pct, primary_reset=1795823954, secondary_reset=1795874271):
    return {"type": "token_count", "info": None, "rate_limits": {
        "limit_id": "codex",
        "primary": {"used_percent": primary_pct, "window_minutes": 300, "resets_at": primary_reset},
        "secondary": {"used_percent": secondary_pct, "window_minutes": 10080, "resets_at": secondary_reset},
    }}


# Redacted from a real rollout of 2026-11-27: the weekly window was full, and the
# message's "try again at Nov 28th, 2026 10:57 AM" (UTC-3) is secondary.resets_at.
_PREMIUM = {"type": "token_count", "rate_limits": {"limit_id": "premium", "primary": None, "secondary": None}}
_LIMITED = {"type": "task_complete", "error": {
    "message": "You've hit your usage limit. ... try again at Nov 28th, 2026 10:57 AM.",
    "codex_error_info": "usage_limit_exceeded",
}}


def _codex_rollout(tmp_path, body, sid="thread-1"):
    root = tmp_path / "sessions" / "2026" / "11" / "27"
    root.mkdir(parents=True, exist_ok=True)
    (root / f"rollout-2026-11-27T16-16-16-{sid}.jsonl").write_text(body, encoding="utf-8")
    return tmp_path / "sessions"


def test_codex_rate_limit_reads_the_reset_of_the_full_window(tmp_path):
    from agent_registry.usage import codex_rate_limit
    body = _codex_events({"type": "task_started"}, _rate_limits(63.0, 100.0), _PREMIUM, _LIMITED)
    sessions = _codex_rollout(tmp_path, body)
    assert codex_rate_limit("thread-1", sessions, now=lambda: 1795807017) == {
        "reason": "rate_limit", "reset": 1795874271,
    }


def test_codex_rate_limit_takes_the_later_reset_when_both_windows_are_full(tmp_path):
    from agent_registry.usage import codex_rate_limit
    body = _codex_events({"type": "task_started"}, _rate_limits(100.0, 100.0), _LIMITED)
    sessions = _codex_rollout(tmp_path, body)
    assert codex_rate_limit("thread-1", sessions, now=lambda: 1795807017)["reset"] == 1795874271


def test_codex_rate_limit_expired_does_not_hold(tmp_path):
    from agent_registry.usage import codex_rate_limit
    sessions = _codex_rollout(tmp_path, _codex_events({"type": "task_started"}, _rate_limits(63.0, 100.0), _LIMITED))
    assert codex_rate_limit("thread-1", sessions, now=lambda: 1795874271) is None


def test_codex_rate_limit_missing_evidence_does_not_hold(tmp_path):
    from agent_registry.usage import codex_rate_limit
    ok_turn = {"type": "task_complete", "last_agent_message": "done"}
    later_success = _codex_events(_rate_limits(63.0, 100.0), _LIMITED, {"type": "task_started"}, _rate_limits(1.0, 2.0), ok_turn)
    running = _codex_events(_rate_limits(63.0, 100.0), _LIMITED, {"type": "task_started"})
    no_full_window = _codex_events({"type": "task_started"}, _rate_limits(63.0, 99.0), _LIMITED)
    no_snapshot = _codex_events({"type": "task_started"}, _PREMIUM, _LIMITED)
    for sid, body in [("ok", later_success), ("run", running), ("partial", no_full_window), ("none", no_snapshot)]:
        sessions = _codex_rollout(tmp_path, body, sid=sid)
        assert codex_rate_limit(sid, sessions, now=lambda: 1795807017) is None, sid
    assert codex_rate_limit("absent", sessions, now=lambda: 1795807017) is None


def test_codex_rate_limit_malformed_evidence_does_not_hold(tmp_path):
    from agent_registry.usage import codex_rate_limit
    bad_reset = _rate_limits(63.0, 100.0, secondary_reset="1795874271")
    bool_pct = _rate_limits(63.0, True)
    cases = {
        "str-reset": _codex_events({"type": "task_started"}, bad_reset, _LIMITED),
        "bool-pct": _codex_events({"type": "task_started"}, bool_pct, _LIMITED),
        "str-error": _codex_events(_rate_limits(63.0, 100.0), {"type": "task_complete", "error": "usage_limit_exceeded"}),
        "garbage": "{not json\n" + json.dumps([1, 2]) + "\n" + _codex_events({"type": "token_count", "rate_limits": "x"}, _LIMITED),
    }
    for sid, body in cases.items():
        sessions = _codex_rollout(tmp_path, body, sid=sid)
        assert codex_rate_limit(sid, sessions, now=lambda: 1795807017) is None, sid


def test_resolve_reports_a_codex_limit(tmp_path, tmp_registry):
    from agent_registry.transport import resolve_session
    meta = json.dumps({"type": "session_meta", "payload": {"session_id": "thread-1", "cwd": "/work"}}) + "\n"
    body = meta + _codex_events({"type": "task_started"}, _rate_limits(63.0, 100.0, secondary_reset=4102444800), _LIMITED)
    sessions = _codex_rollout(tmp_path, body)
    index = tmp_path / "session_index.jsonl"
    index.write_text("")
    view = resolve_session(
        "thread-1", sessions_dir=tmp_path / "no-claude", codex_index=index,
        codex_sessions=sessions, cursor_chats=tmp_path / "no-cursor", codex_live=lambda sid: False,
    )
    assert view["limit"] == {"reason": "rate_limit", "reset": 4102444800}
