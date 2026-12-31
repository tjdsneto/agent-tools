from datetime import datetime, timedelta, timezone
from agent_registry.models import (
    Session,
    accumulate_active_seconds,
    is_expired,
    is_stale,
    public_view,
    now_iso,
    resolve_provider,
)

def _sess(**kw):
    base = dict(
        registry_id="rid-1", session_id="sid-1", agent_type="cursor",
        directory="/tmp/x", parent_session_id=None, status="idle", summary="",
        issue=None, pr=None, branch=None, goflow_timer_id=None,
        registered_at="2026-09-24T12:00:00+00:00",
        last_ping="2026-09-24T12:00:00+00:00",
        updated_at="2026-09-24T12:00:00+00:00",
    )
    base.update(kw)
    return Session(**base)

def test_not_stale_within_60m():
    now = datetime(2026, 9, 24, 12, 30, tzinfo=timezone.utc)
    assert is_stale(_sess(), now=now) is False

def test_stale_after_60m():
    now = datetime(2026, 9, 24, 13, 1, tzinfo=timezone.utc)
    assert is_stale(_sess(), now=now) is True

def test_public_view_hides_registry_id():
    view = public_view(_sess())
    assert "registry_id" not in view
    assert view["session_id"] == "sid-1"

def test_from_dict_missing_cursor_chat_kind_defaults_none():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "cursor",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    })
    assert s.cursor_chat_kind is None

def test_from_dict_missing_model_defaults_none():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "cursor",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    })
    assert s.model is None

def test_now_iso_has_timezone():
    s = now_iso()
    assert "+" in s or s.endswith("Z")

def test_accumulate_adds_gap_within_limit():
    # ping 2 minutes after the previous one, gap under the limit -> counted
    out = accumulate_active_seconds(
        "2026-09-24T12:00:00+00:00", "2026-09-24T12:02:00+00:00", 100.0, gap_limit=300
    )
    assert out == 220.0

def test_accumulate_counts_gap_equal_to_limit():
    # boundary: a gap exactly at the limit is still a continuation
    out = accumulate_active_seconds(
        "2026-09-24T12:00:00+00:00", "2026-09-24T12:05:00+00:00", 100.0, gap_limit=300
    )
    assert out == 400.0

def test_accumulate_drops_gap_over_limit_as_resume():
    # 10-minute idle gap past the limit -> resume, nothing added
    out = accumulate_active_seconds(
        "2026-09-24T12:00:00+00:00", "2026-09-24T12:10:00+00:00", 100.0, gap_limit=300
    )
    assert out == 100.0

def test_accumulate_ignores_non_positive_gap():
    # clock skew / identical timestamps add nothing
    out = accumulate_active_seconds(
        "2026-09-24T12:00:00+00:00", "2026-09-24T12:00:00+00:00", 100.0, gap_limit=300
    )
    assert out == 100.0

def test_from_dict_missing_active_seconds_defaults_zero():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "cursor",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    })
    assert s.active_seconds == 0.0

def test_from_dict_reads_active_seconds():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "cursor",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
        "active_seconds": 42.5,
    })
    assert s.active_seconds == 42.5

def test_from_dict_address_defaults_none():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "claude",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    })
    assert s.peer_name is None
    assert s.socket is None
    assert s.pid is None
    assert s.peer_status is None

def test_from_dict_reads_address():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "claude",
        "directory": "/p", "status": "working",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
        "peer_name": "waker-t2-target",
        "socket": "/tmp/cc-socks/1.sock",
        "pid": "4529",
        "peer_status": "idle",
    })
    assert s.peer_name == "waker-t2-target"
    assert s.socket == "/tmp/cc-socks/1.sock"
    assert s.pid == 4529
    assert s.peer_status == "idle"
    assert s.status == "working"


def test_resolve_provider_defaults_by_harness():
    assert resolve_provider("claude") == "anthropic"
    assert resolve_provider("codex") == "openai"
    assert resolve_provider("cursor") == "cursor-plan"
    assert resolve_provider("claude", None) == "anthropic"


def test_resolve_provider_explicit_wins():
    assert resolve_provider("claude", "deepseek") == "deepseek"
    assert resolve_provider("claude", "  deepseek  ") == "deepseek"


def test_to_dict_fills_default_provider():
    s = _sess(agent_type="claude", provider=None)
    assert s.to_dict()["provider"] == "anthropic"


def test_to_dict_keeps_explicit_deepseek_on_claude():
    s = _sess(agent_type="claude", provider="deepseek")
    assert s.to_dict()["provider"] == "deepseek"
    assert s.to_dict()["agent_type"] == "claude"


def test_from_dict_missing_provider_stays_none():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "s", "agent_type": "claude",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
    })
    assert s.provider is None
    assert s.conversation_id is None
    assert public_view(s)["provider"] == "anthropic"
    assert public_view(s)["conversation_id"] is None


def test_from_dict_reads_and_normalizes_conversation_id():
    s = Session.from_dict({
        "registry_id": "r", "session_id": "ana-1", "agent_type": "agy",
        "directory": "/p", "status": "idle",
        "registered_at": "2026-09-24T12:00:00+00:00",
        "last_ping": "2026-09-24T12:00:00+00:00",
        "updated_at": "2026-09-24T12:00:00+00:00",
        "conversation_id": "  agy-conv-1  ",
    })
    assert s.conversation_id == "agy-conv-1"
    assert public_view(s)["conversation_id"] == "agy-conv-1"


def test_is_expired_respects_live_pid(monkeypatch):
    brt = timezone(timedelta(hours=-3))
    after_midnight = datetime(2026, 9, 25, 0, 20, tzinfo=brt)
    before_midnight = "2026-09-24T22:00:00-03:00"
    alive = {1001: True, 1002: False}
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: alive.get(pid, False))

    assert is_expired(_sess(pid=1001, last_ping=before_midnight), now=after_midnight) is False
    assert is_expired(_sess(pid=1002, last_ping=before_midnight), now=after_midnight) is True
    assert is_expired(_sess(pid=None, last_ping=before_midnight), now=after_midnight) is True


def test_is_expired_expires_cursor_worker_pid_but_keeps_headless_cursor(monkeypatch):
    brt = timezone(timedelta(hours=-3))
    after_midnight = datetime(2026, 12, 31, 8, 0, tzinfo=brt)
    before_midnight = "2026-12-21T20:56:57+00:00"
    argvs = {
        27988: [
            "/Users/tjdsneto/Library/Application Support/Cursor/User/globalStorage/anysphere.cursor-agent-worker/agent-cli/.local/bin/cursor-agent",
            "--disable-sigusr1",
            "--use-system-ca",
            "/Users/tjdsneto/index.js",
            "--endpoint",
            "https://api2.cursor.sh",
            "worker",
            "start",
            "--worker-dir",
            "/Users/tjdsneto/projects/agent-tools",
        ],
        27989: ["/Users/tjdsneto/.local/bin/cursor-agent", "--print", "run checks"],
    }
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: pid in argvs)
    monkeypatch.setattr("agent_registry.launch.process_argv", argvs.get)

    assert is_expired(_sess(agent_type="cursor", pid=27988, last_ping=before_midnight), now=after_midnight) is True
    assert is_expired(_sess(agent_type="cursor", pid=27989, last_ping=before_midnight), now=after_midnight) is False
    assert is_expired(_sess(agent_type="claude", pid=27988, last_ping=before_midnight), now=after_midnight) is False


def test_evict_stale_prunes_existing_cursor_worker_row(tmp_registry, monkeypatch):
    from agent_registry import archive, ops, store

    brt = timezone(timedelta(hours=-3))
    after_midnight = datetime(2026, 12, 31, 8, 0, tzinfo=brt)
    argvs = {
        27988: [
            "cursor-agent", "--endpoint", "https://api2.cursor.sh", "worker", "start",
        ],
    }
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: pid == 27988)
    monkeypatch.setattr("agent_registry.launch.process_argv", argvs.get)

    sess = ops.register(
        agent_type="cursor",
        session_id="bc-b0fc5864-e71d-5671-8e2c-71c989336bbe",
        directory="/Users/tjdsneto/projects/agent-tools",
        pid=27988,
    )

    def _backdate(reg):
        reg.sessions[0].last_ping = "2026-12-21T20:56:57.436954+00:00"

    store.transact(_backdate)
    removed = ops.evict_stale(now=after_midnight)
    assert [r["session_id"] for r in removed] == [sess.session_id]
    assert store.load().sessions == []
    events = archive.list_events(reason="prune", limit=10)
    assert any(e["session"]["session_id"] == sess.session_id for e in events)


def test_is_stale_keeps_waiting_row_with_live_pid_active(monkeypatch):
    now = datetime(2026, 9, 24, 14, 0, tzinfo=timezone.utc)  # 2h after last_ping
    alive = {1001: True, 1002: False}
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: alive.get(pid, False))

    assert is_stale(_sess(agent_type="agy", status="waiting", pid=1001), now=now) is False
    assert is_stale(_sess(agent_type="agy", status="waiting", pid=1002), now=now) is True
    assert is_stale(_sess(agent_type="agy", status="waiting", pid=None), now=now) is True
    assert is_stale(_sess(agent_type="agy", status="idle", pid=1001), now=now) is True
    assert is_stale(_sess(agent_type="agy", status="working", pid=1001), now=now) is True
