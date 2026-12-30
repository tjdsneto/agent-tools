from agent_inbox.reach import classify
from limits import PATIENCE


def test_live_resumable_and_missing():
    assert classify({"alive": True, "agent_type": "claude", "peer_name": "p"}, budget=None, last=None).status == "live"
    assert classify({"alive": False, "agent_type": "codex"}, budget=None, last=None).status == "resumable"
    assert classify(None, budget=None, last=None).status == "unreachable"


def test_claude_without_an_address_is_unreachable():
    view = {"alive": True, "agent_type": "claude", "peer_name": None}
    assert classify(view, budget=None, last=None).status == "unreachable"


def test_claude_budget_holds_with_reset():
    got = classify(
        {"alive": True, "agent_type": "claude", "peer_name": "p"},
        budget=(90, "2026-11-23T19:00:00-03:00"),
        last=None,
    )
    assert got.status == "held" and got.reachable_at == "2026-11-23T19:00:00-03:00"


def test_unreadable_budget_does_not_hold():
    view = {"alive": True, "agent_type": "claude", "peer_name": "p"}
    assert classify(view, budget=(None, None), last=None).status == "live"


def test_cursor_is_resumable_even_when_alive_flag_is_false():
    assert classify({"alive": False, "agent_type": "cursor"}, budget=None, last=None).status == "resumable"
    assert classify({"alive": False, "agent_type": "cursor"}, budget=None, last=None).headless is True


def test_cursor_stays_headless_even_if_view_claims_alive():
    """Inbox must not treat an open Cursor chat as a live nudge target."""
    got = classify(
        {"alive": True, "agent_type": "cursor", "peer_name": None},
        budget=None,
        last=None,
    )
    assert got.status == "resumable"
    assert got.headless is True


def test_previous_held_wake_holds_codex():
    got = classify({"alive": False, "agent_type": "codex"}, budget=None, last="held")
    assert got.status == "held" and got.reachable_at is None


def test_snapshot_parses_percent_and_reset():
    from datetime import datetime
    from agent_inbox.reach import parse_snapshot
    epoch = int(datetime(2026, 11, 23, 19, 5).timestamp())
    text = f"session_pct=91\nsession_reset={epoch}\nweek_pct=40\nweek_reset=\nweek_family=Fable\n"
    assert parse_snapshot(text) == (91, "2026-11-23T19:05:00")
    assert parse_snapshot("session_pct=\nsession_reset=\n") == (None, None)


def test_budget_is_read_once_per_ttl(monkeypatch):
    from agent_inbox import reach
    calls = []

    class Proc:
        stdout = "session_pct=10\nsession_reset=\n"

    monkeypatch.setattr(reach, "_budget_cache", None)
    monkeypatch.setattr(reach, "_run", lambda argv: calls.append(argv) or Proc())
    clock = [100.0]
    for _ in range(5):
        assert reach.claude_budget(now=lambda: clock[0]) == (10, None)
    assert calls == [["claude-budget", "snapshot"]]
    clock[0] += reach.BUDGET_TTL + 1
    reach.claude_budget(now=lambda: clock[0])
    assert len(calls) == 2


def test_budget_timeout_is_unread_not_raised(monkeypatch):
    import subprocess
    from agent_inbox import reach

    monkeypatch.setattr(reach, "_budget_cache", None)

    def boom(argv):
        raise subprocess.TimeoutExpired(argv, 30)

    monkeypatch.setattr(reach, "_run", boom)
    assert reach.claude_budget(now=lambda: 0.0) == (None, None)
    # Cached miss stays for the TTL so a stampede does not keep spawning.
    monkeypatch.setattr(reach, "_run", lambda argv: (_ for _ in ()).throw(AssertionError("re-polled")))
    assert reach.claude_budget(now=lambda: 1.0) == (None, None)


def test_budget_lock_collapses_concurrent_misses(monkeypatch):
    import threading
    from agent_inbox import reach

    calls = []
    release = threading.Event()
    entered = threading.Event()

    class Proc:
        stdout = "session_pct=10\nsession_reset=\n"

    def slow(argv):
        calls.append(argv)
        entered.set()
        assert release.wait(PATIENCE), "test stuck waiting to finish the snapshot"
        return Proc()

    monkeypatch.setattr(reach, "_budget_cache", None)
    monkeypatch.setattr(reach, "_run", slow)
    results = []

    def reader():
        results.append(reach.claude_budget(now=lambda: 50.0))

    t1 = threading.Thread(target=reader)
    t2 = threading.Thread(target=reader)
    t1.start()
    assert entered.wait(PATIENCE)
    t2.start()
    release.set()
    t1.join(PATIENCE)
    t2.join(PATIENCE)
    assert results == [(10, None), (10, None)]
    assert calls == [["claude-budget", "snapshot"]]


def test_codex_limit_holds_until_its_reset():
    from datetime import datetime
    reset = int(datetime(2026, 11, 28, 10, 57).timestamp())
    view = {"alive": False, "agent_type": "codex", "limit": {"reason": "rate_limit", "reset": reset}}
    got = classify(view, budget=None, last=None, now=lambda: reset - 60)
    assert got.status == "held" and got.reachable_at == "2026-11-28T10:57:00"
    assert classify(view, budget=None, last=None, now=lambda: reset).status == "resumable"


def test_missing_or_malformed_codex_limit_does_not_hold():
    for limit in (None, {}, {"reset": None}, {"reset": "1795874271"}, {"reset": True}, "rate_limit"):
        view = {"alive": False, "agent_type": "codex", "limit": limit}
        assert classify(view, budget=None, last=None, now=lambda: 0).status == "resumable", limit


def test_a_limit_on_another_engine_is_not_read_as_codex():
    view = {"alive": False, "agent_type": "cursor", "limit": {"reset": 4102444800}}
    assert classify(view, budget=None, last=None, now=lambda: 0).status == "resumable"


def test_deepseek_on_claude_holds_on_prepaid_not_anthropic_window():
    view = {
        "alive": True,
        "agent_type": "claude",
        "provider": "deepseek",
        "peer_name": "p",
    }
    # Anthropic window would hold a normal Claude row; deepseek provider ignores it.
    assert classify(view, budget=(95, "soon"), last=None, deepseek_available=True).status == "live"
    got = classify(view, budget=(95, "soon"), last=None, deepseek_available=False)
    assert got.status == "held" and got.reachable_at is None


def test_unread_deepseek_budget_does_not_hold():
    view = {
        "alive": True,
        "agent_type": "claude",
        "provider": "deepseek",
        "peer_name": "p",
    }
    assert classify(view, budget=None, last=None, deepseek_available=None).status == "live"


def test_deepseek_budget_parses_available(monkeypatch):
    from agent_inbox import reach

    class Proc:
        stdout = "unavailable\n"

    monkeypatch.setattr(reach, "_deepseek_cache", None)
    monkeypatch.setattr(reach, "_run", lambda argv: Proc())
    assert reach.deepseek_budget(now=lambda: 0.0) is False


def test_resolve_provider_defaults():
    from agent_inbox.reach import resolve_provider

    assert resolve_provider("claude") == "anthropic"
    assert resolve_provider("codex") == "openai"
    assert resolve_provider("cursor") == "cursor-plan"
    assert resolve_provider("claude", "deepseek") == "deepseek"
