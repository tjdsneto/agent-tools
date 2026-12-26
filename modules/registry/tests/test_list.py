from datetime import datetime, timezone
from agent_registry import ops, store
from agent_registry.format import format_list

def test_list_split_active_and_stale(tmp_registry):
    ops.register(agent_type="cursor", session_id="live", directory="/a")
    ops.register(agent_type="claude", session_id="old", directory="/b")
    reg = store.load()
    for s in reg.sessions:
        if s.session_id == "old":
            s.last_ping = "2026-09-24T10:00:00+00:00"
    store.save(reg)
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    active, stale = ops.list_split(now=now)
    assert [x["session_id"] for x in active] == ["live"]
    assert [x["session_id"] for x in stale] == ["old"]
    assert all("registry_id" not in x for x in active + stale)

def test_format_groups_children(tmp_registry):
    ops.register(agent_type="cursor", session_id="parent", directory="/p")
    ops.register(
        agent_type="cursor", session_id="child", directory="/c",
        parent_session_id="parent",
    )
    text = format_list(*ops.list_split())
    assert "Active" in text
    assert text.index("parent") < text.index("child")
    child_line = [ln for ln in text.splitlines() if "child" in ln][0]
    assert child_line.startswith("  ")
    assert "registry_id" not in text

def test_format_orphan_annotates_parent(tmp_registry):
    ops.register(
        agent_type="cursor", session_id="orphan", directory="/o",
        parent_session_id="missing-parent",
    )
    text = format_list(*ops.list_split())
    assert "parent:missing-parent" in text.replace(" ", "")


def test_live_views_attention(tmp_registry):
    from datetime import datetime, timezone
    from agent_registry import ops, store
    a = ops.register(agent_type="cursor", session_id="ok", directory="/p/ok")
    ops.update(a.registry_id, status="working")
    b = ops.register(agent_type="cursor", session_id="blk", directory="/p/blk")
    ops.update(b.registry_id, status="blocked")
    c = ops.register(agent_type="cursor", session_id="old", directory="/p/old")
    d = ops.register(agent_type="cursor", session_id="lost", directory="/p/lost")
    ops.update(d.registry_id, status="working")
    reg = store.load()
    for s in reg.sessions:
        if s.session_id in ("old", "lost"):
            s.last_ping = "2026-09-24T10:00:00+00:00"
    store.save(reg)
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    views = ops.live_views(now=now)
    ids_att = {x["session_id"] for x in views["attention"]}
    ids_act = {x["session_id"] for x in views["active"]}
    ids_stale = {x["session_id"] for x in views["stale"]}
    # A quiet idle row is a session waiting for its user, kept through the day: not attention. A row that went
    # quiet while working is.
    assert ids_att == {"blk", "lost"}
    assert "blk" not in ids_act
    assert {"old", "lost"} <= ids_stale
    assert "ok" in ids_act
    # project field present
    assert all("project" in x for x in views["active"] + views["stale"] + views["attention"])


def test_waiting_agy_with_live_pid_stays_in_active_past_stale_window(tmp_registry, monkeypatch):
    """E-3: a waiting row with a live pid stays in active (not stale/attention) past STALE_SECONDS."""
    alive = {2001: True, 2002: False}
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: alive.get(pid, False))

    live_wait = ops.register(agent_type="agy", session_id="agy-wait-live", directory="/p/live", pid=2001)
    ops.update(live_wait.registry_id, status="waiting")
    dead_wait = ops.register(agent_type="agy", session_id="agy-wait-dead", directory="/p/dead", pid=2002)
    ops.update(dead_wait.registry_id, status="waiting")
    nopid_wait = ops.register(agent_type="agy", session_id="agy-wait-nopid", directory="/p/nopid")
    ops.update(nopid_wait.registry_id, status="waiting")

    reg = store.load()
    for s in reg.sessions:
        s.last_ping = "2026-09-24T10:00:00+00:00"
    store.save(reg)

    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    active, stale = ops.list_split(now=now)
    assert [x["session_id"] for x in active] == ["agy-wait-live"]
    assert {x["session_id"] for x in stale} == {"agy-wait-dead", "agy-wait-nopid"}

    views = ops.live_views(now=now)
    assert [x["session_id"] for x in views["active"]] == ["agy-wait-live"]
    assert {x["session_id"] for x in views["stale"]} == {"agy-wait-dead", "agy-wait-nopid"}
    assert {x["session_id"] for x in views["attention"]} == {"agy-wait-dead", "agy-wait-nopid"}

    # Once the process exits, the row is stale and evict_dead_pids archives it.
    alive[2001] = False
    active2, stale2 = ops.list_split(now=now)
    assert active2 == []
    assert "agy-wait-live" in {x["session_id"] for x in stale2}
