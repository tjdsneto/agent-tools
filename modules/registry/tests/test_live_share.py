"""/api/live under many pollers: one build per registry state, stale rows walked once."""

import json
import threading
import time
import urllib.request

from agent_registry.daemon import serve_in_thread, stop_server

POLLERS = 6


def _isolate(monkeypatch):
    # Keep the build off this machine's Cursor, ps and transcripts.
    monkeypatch.setattr("agent_registry.usage.open_cursor_chats", lambda: {})
    monkeypatch.setattr(
        "agent_registry.usage.cursor_composer_names",
        lambda session_ids, db_path=None: {},
    )


def _get_live(port):
    return json.loads(
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/live", timeout=10).read()
    )


def _count_builds(monkeypatch, *, hold_for=0):
    """Count /api/live builds. With hold_for, a build waits until that many
    other requests have joined it, so the test does not depend on timing."""
    from agent_registry import daemon

    original = daemon.DaemonHandler._live_payload
    builds = []

    def counted(self):
        builds.append(threading.get_ident())
        payload = original(self)
        deadline = time.monotonic() + 10
        while hold_for and time.monotonic() < deadline:
            entry = daemon._live_build
            if entry is not None and entry.shared >= hold_for:
                break
            time.sleep(0.01)
        return payload

    monkeypatch.setattr(daemon.DaemonHandler, "_live_payload", counted)
    return builds


def _poll_together(port, count):
    barrier = threading.Barrier(count)
    bodies = [None] * count
    errors = []

    def one(i):
        try:
            barrier.wait(timeout=10)
            bodies[i] = _get_live(port)
        except Exception as e:  # surfaced below
            errors.append(e)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert errors == []
    assert all(body is not None for body in bodies)
    return bodies


def _age_rows(prefix):
    from agent_registry import store

    reg = store.load()
    for session in reg.sessions:
        if session.session_id.startswith(prefix):
            session.last_ping = "2020-01-01T00:00:00+00:00"
    store.save(reg)


def test_concurrent_live_pollers_share_one_build(tmp_registry, monkeypatch):
    from agent_registry import ops

    _isolate(monkeypatch)
    ops.register(agent_type="cursor", session_id="c1", directory="/p", title="One")
    builds = _count_builds(monkeypatch, hold_for=POLLERS - 1)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        bodies = _poll_together(httpd.server_address[1], POLLERS)
        assert len(builds) == 1
        assert all(body == bodies[0] for body in bodies)
        assert [row["session_id"] for row in bodies[0]["active"]] == ["c1"]
    finally:
        stop_server(httpd)


def test_registry_write_or_expiry_gets_a_fresh_live_build(tmp_registry, monkeypatch):
    from agent_registry import daemon, ops

    _isolate(monkeypatch)
    ops.register(agent_type="cursor", session_id="c1", directory="/p", title="One")
    builds = _count_builds(monkeypatch)
    httpd = serve_in_thread("127.0.0.1", 0)
    port = httpd.server_address[1]
    try:
        _get_live(port)
        _get_live(port)
        assert len(builds) == 1  # same registry, inside the share window

        ops.register(agent_type="cursor", session_id="c2", directory="/p", title="Two")
        after_write = _get_live(port)
        assert len(builds) == 2
        assert {row["session_id"] for row in after_write["active"]} == {"c1", "c2"}

        monkeypatch.setattr(daemon, "_LIVE_SHARE_SECONDS", 0.0)
        _get_live(port)
        assert len(builds) == 3  # share window over: rebuilt without a write
    finally:
        stop_server(httpd)


def test_stale_rows_are_sampled_once_for_concurrent_pollers(tmp_registry, monkeypatch):
    from agent_registry import ops, usage

    _isolate(monkeypatch)
    # Hold the rows in the registry: this test is about the live walk, not the evictor.
    monkeypatch.setattr("agent_registry.daemon.ops.evict_stale", lambda **kwargs: [])
    # Working rows that went quiet are both stale and attention, so each list walks them.
    for i in range(60):
        row = ops.register(agent_type="cursor", session_id=f"old-{i}", directory="/p", title="t")
        ops.update(row.registry_id, status="working")
    _age_rows("old-")
    sampled = []
    real_attach = usage.attach_usage

    def counting_attach(view):
        sampled.append(view.get("session_id"))
        return real_attach(view)

    monkeypatch.setattr("agent_registry.usage.attach_usage", counting_attach)
    _count_builds(monkeypatch, hold_for=POLLERS - 1)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        bodies = _poll_together(httpd.server_address[1], POLLERS)
        assert len(bodies[0]["stale"]) == 60
        assert len(bodies[0]["attention"]) == 60
        # Before: once per list (stale + attention) per poller, 60 * 2 * 6 calls.
        assert sorted(sampled) == sorted(f"old-{i}" for i in range(60))
    finally:
        stop_server(httpd)


def test_evictor_clears_hour_old_rows_before_live_walks_them(tmp_registry, monkeypatch):
    from agent_registry import ops, store, usage

    _isolate(monkeypatch)
    monkeypatch.setenv("AGENT_REGISTRY_SUMMARY_PROVIDER", "off")
    monkeypatch.setenv("AGENT_REGISTRY_EVICT_SECONDS", "0.2")
    for i in range(30):
        ops.register(agent_type="cursor", session_id=f"old-{i}", directory="/p", title="t")
    ops.register(agent_type="cursor", session_id="fresh", directory="/p", title="f")
    _age_rows("old-")
    sampled = []
    real_attach = usage.attach_usage

    def counting_attach(view):
        sampled.append(view.get("session_id"))
        return real_attach(view)

    monkeypatch.setattr("agent_registry.usage.attach_usage", counting_attach)
    httpd = serve_in_thread("127.0.0.1", 0)
    try:
        deadline = time.time() + 5
        while time.time() < deadline:
            if [s.session_id for s in store.load().sessions] == ["fresh"]:
                break
            time.sleep(0.1)
        else:
            raise AssertionError([s.session_id for s in store.load().sessions])
        live = _get_live(httpd.server_address[1])
        assert live["stale"] == []
        assert sampled == ["fresh"]
    finally:
        stop_server(httpd)
