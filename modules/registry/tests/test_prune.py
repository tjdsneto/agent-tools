from datetime import datetime, timezone
import pytest
from agent_registry import ops, store

def _age(session_id: str, last_ping: str) -> None:
    reg = store.load()
    for s in reg.sessions:
        if s.session_id == session_id:
            s.last_ping = last_ping
    store.save(reg)

def test_prune_dry_run_does_not_delete(tmp_registry):
    ops.register(agent_type="cursor", session_id="old", directory="/a")
    _age("old", "2026-09-24T10:00:00+00:00")
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    would = ops.prune(dry_run=True, yes=False, now=now)
    assert [x["session_id"] for x in would] == ["old"]
    assert all("registry_id" not in x for x in would)
    assert len(store.load().sessions) == 1

def test_prune_yes_deletes_stale(tmp_registry):
    ops.register(agent_type="cursor", session_id="old", directory="/a")
    ops.register(agent_type="cursor", session_id="live", directory="/b")
    _age("old", "2026-09-24T10:00:00+00:00")
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    removed = ops.prune(dry_run=False, yes=True, now=now)
    assert [x["session_id"] for x in removed] == ["old"]
    assert [s.session_id for s in store.load().sessions] == ["live"]

def test_prune_without_yes_raises(tmp_registry):
    with pytest.raises(ops.ValidationError):
        ops.prune(dry_run=False, yes=False)


def test_evict_stale_keeps_quiet_rows_used_today(tmp_registry):
    """The daemon's sweep archives a quiet row only once its day is over (in `now`'s zone), not an hour after its
    last ping: a session used today stays listed until it really ends or the day does."""
    from datetime import timedelta
    from agent_registry import archive
    brt = timezone(timedelta(hours=-3))
    for sid in ("today", "yesterday", "late"):
        ops.register(agent_type="cursor", session_id=sid, directory=f"/{sid}")
    _age("today", "2026-09-24T09:00:00-03:00")
    _age("yesterday", "2026-09-23T22:00:00-03:00")
    _age("late", "2026-09-24T00:10:00-03:00")
    removed = ops.evict_stale(now=datetime(2026, 9, 24, 20, 0, tzinfo=brt))
    assert [x["session_id"] for x in removed] == ["yesterday"]
    assert sorted(s.session_id for s in store.load().sessions) == ["late", "today"]
    assert [(e["reason"], e["session"]["session_id"]) for e in archive.read_events()] == [("prune", "yesterday")]
    # The first sweep of the next day archives what was quiet; a row pinged within the hour stays.
    _age("late", "2026-09-24T23:50:00-03:00")
    removed = ops.evict_stale(now=datetime(2026, 9, 25, 0, 20, tzinfo=brt))
    assert [x["session_id"] for x in removed] == ["today"]
    assert [s.session_id for s in store.load().sessions] == ["late"]


def test_prune_by_hand_still_takes_every_stale_row(tmp_registry, monkeypatch):
    """`agt registry prune --yes` is an explicit clear-out: every row quiet for an hour goes, today's and live-pid included."""
    from datetime import timedelta
    brt = timezone(timedelta(hours=-3))
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: pid == 1001)
    ops.register(agent_type="cursor", session_id="today", directory="/a")
    ops.register(agent_type="claude", session_id="live-pid", directory="/b", pid=1001)
    _age("today", "2026-09-24T09:00:00-03:00")
    _age("live-pid", "2026-09-24T09:00:00-03:00")
    removed = ops.prune(dry_run=False, yes=True, now=datetime(2026, 9, 24, 20, 0, tzinfo=brt))
    assert sorted(x["session_id"] for x in removed) == ["live-pid", "today"]


def test_evict_stale_keeps_live_pid_across_midnight(tmp_registry, monkeypatch):
    """A stale row with a live pid is not archived at midnight; dead-pid and pid-less rows still are."""
    from datetime import timedelta
    from agent_registry import archive

    brt = timezone(timedelta(hours=-3))
    alive = {1001: True, 1002: False}
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: alive.get(pid, False))

    ops.register(agent_type="claude", session_id="live-pid", directory="/live", pid=1001)
    ops.register(agent_type="claude", session_id="dead-pid", directory="/dead", pid=1002)
    ops.register(agent_type="cursor", session_id="no-pid", directory="/none")
    for sid in ("live-pid", "dead-pid", "no-pid"):
        _age(sid, "2026-09-24T22:00:00-03:00")

    removed = ops.evict_stale(now=datetime(2026, 9, 25, 0, 20, tzinfo=brt))
    assert sorted(x["session_id"] for x in removed) == ["dead-pid", "no-pid"]
    assert [s.session_id for s in store.load().sessions] == ["live-pid"]
    archived = [(e["reason"], e["session"]["session_id"]) for e in archive.read_events()]
    assert sorted(archived) == [("prune", "dead-pid"), ("prune", "no-pid")]

    # Once the live process actually exits, dead_pid eviction archives it.
    alive[1001] = False
    evicted = ops.evict_dead_pids()
    assert [x["session_id"] for x in evicted] == ["live-pid"]
    assert store.load().sessions == []
    assert archive.read_events()[-1]["reason"] == "dead_pid"
