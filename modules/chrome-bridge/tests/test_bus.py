import pathlib
import sys
import threading
import time

MODULE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE / "daemon"))

import bus  # noqa: E402


def test_submitted_command_is_handed_to_a_poll():
    b = bus.Bus()
    ticket = b.submit("ping", {})
    taken = b.drain(timeout=0.1)
    assert [c["name"] for c in taken] == ["ping"]
    assert taken[0]["id"] == ticket.id


def test_drain_clears_the_queue():
    b = bus.Bus()
    b.submit("ping", {})
    b.drain(timeout=0.1)
    assert b.drain(timeout=0.05) == []


def test_drain_blocks_until_a_command_arrives():
    b = bus.Bus()

    def submit_soon():
        time.sleep(0.1)
        b.submit("ping", {})

    threading.Thread(target=submit_soon, daemon=True).start()
    started = time.monotonic()
    taken = b.drain(timeout=2.0)
    assert [c["name"] for c in taken] == ["ping"]
    assert time.monotonic() - started < 1.5


def test_drain_returns_empty_on_timeout():
    b = bus.Bus()
    assert b.drain(timeout=0.05) == []


def test_reply_reaches_the_waiting_caller():
    b = bus.Bus()
    ticket = b.submit("ping", {})
    b.drain(timeout=0.1)

    def reply_soon():
        time.sleep(0.05)
        b.resolve(ticket.id, {"result": {"pong": True}})

    threading.Thread(target=reply_soon, daemon=True).start()
    assert ticket.wait(timeout=2.0) == {"result": {"pong": True}}


def test_wait_times_out_to_none():
    b = bus.Bus()
    ticket = b.submit("ping", {})
    assert ticket.wait(timeout=0.05) is None


def test_queue_is_bounded():
    b = bus.Bus(max_depth=2)
    b.submit("a", {})
    b.submit("b", {})
    try:
        b.submit("c", {})
        raise AssertionError("expected QueueFull")
    except bus.QueueFull:
        pass


def test_pending_count_reflects_undrained_commands():
    b = bus.Bus()
    assert b.pending_count() == 0
    b.submit("a", {})
    assert b.pending_count() == 1
    b.drain(timeout=0.1)
    assert b.pending_count() == 0


def test_requeue_restores_commands_a_dead_poll_never_received():
    """MV3 kills an idle worker at 30.0s (measured), so a parked poll can die between
    drain() and the response landing. Without requeue those commands vanish and the
    caller blocks for a reply that can never come."""
    b = bus.Bus()
    ticket = b.submit("a", {})
    taken = b.drain(timeout=0.1)
    assert b.pending_count() == 0

    b.requeue(taken)

    assert b.pending_count() == 1
    assert b.drain(timeout=0.1)[0]["id"] == ticket.id


def test_requeue_preserves_order_ahead_of_newer_commands():
    b = bus.Bus()
    b.submit("first", {})
    taken = b.drain(timeout=0.1)
    b.submit("second", {})

    b.requeue(taken)

    assert [c["name"] for c in b.drain(timeout=0.1)] == ["first", "second"]


def test_resolve_tolerates_a_malformed_id_from_the_extension():
    """/reply forwards whatever id the extension sent. A non-numeric or missing id must
    be a no-op, not a ValueError crash in the daemon's request handler."""
    b = bus.Bus()
    assert b.resolve("not-a-number", {"result": 1}) is False
    assert b.resolve(None, {"result": 1}) is False
    assert b.resolve(99999, {"result": 1}) is False


def test_timed_out_tickets_do_not_accumulate():
    """A long-running daemon must not leak an Event per abandoned command."""
    b = bus.Bus()
    for _ in range(50):
        ticket = b.submit("ping", {})
        b.drain(timeout=0.01)
        assert ticket.wait(timeout=0.01) is None

    assert b.outstanding_count() == 0
