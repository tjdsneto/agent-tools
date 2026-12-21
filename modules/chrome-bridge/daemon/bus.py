"""Command queue and reply rendezvous.

Pure state machine — no HTTP, no files — so the queueing semantics that matter
(hold a command when Chrome is away, drain it when Chrome returns, put it back when a
poll dies mid-flight) are testable without a browser or a socket.
"""
import itertools
import threading

MAX_DEPTH = 100


class QueueFull(Exception):
    """Raised instead of growing without bound when Chrome has been away too long."""


class Ticket:
    """A caller's handle on one submitted command."""

    def __init__(self, cmd_id, bus, event, box):
        self.id = cmd_id
        self._bus = bus
        self._event = event
        self._box = box

    def wait(self, timeout):
        """The reply payload, or None if it never came.

        On timeout the ticket removes itself from the bus. Without that, every abandoned
        command would leak an Event and a dict for the daemon's whole lifetime.
        """
        if not self._event.wait(timeout):
            self._bus.abandon(self.id)
            return None
        return self._box.get("value")


class Bus:
    def __init__(self, max_depth=MAX_DEPTH):
        self.max_depth = max_depth
        self._cond = threading.Condition()
        self._ids = itertools.count(1)
        self._waiting = []
        self._tickets = {}

    def submit(self, name, args):
        with self._cond:
            if len(self._waiting) >= self.max_depth:
                raise QueueFull(f"{len(self._waiting)} commands already queued")
            cmd_id = next(self._ids)
            self._waiting.append({"id": cmd_id, "name": name, "args": args or {}})
            event, box = threading.Event(), {}
            self._tickets[cmd_id] = (event, box)
            self._cond.notify_all()
            return Ticket(cmd_id, self, event, box)

    def drain(self, timeout):
        """Hand every queued command to the caller, waiting up to timeout for the first."""
        with self._cond:
            if not self._waiting:
                self._cond.wait(timeout)
            taken, self._waiting = self._waiting, []
            return taken

    def requeue(self, commands):
        """Put drained commands back at the front — the poll never received them.

        Measured on Chrome 151: an MV3 worker dies at exactly 30.0s of no dispatched
        events, regardless of outstanding I/O. So a parked poll can die between drain()
        and the response arriving. Dropping those commands would leave the caller waiting
        for a reply that can never come.
        """
        if not commands:
            return
        with self._cond:
            self._waiting[:0] = list(commands)
            self._cond.notify_all()

    def resolve(self, cmd_id, payload):
        """Deliver a reply. Returns False for an unknown or malformed id.

        The id comes straight from the extension's POST body, so it must be treated as
        untrusted input: a non-numeric id is a no-op, never an exception.
        """
        try:
            key = int(cmd_id)
        except (TypeError, ValueError):
            return False
        with self._cond:
            entry = self._tickets.pop(key, None)
        if not entry:
            return False
        event, box = entry
        box["value"] = payload
        event.set()
        return True

    def abandon(self, cmd_id):
        """Forget a ticket whose caller gave up, so it cannot leak."""
        with self._cond:
            self._tickets.pop(int(cmd_id), None)

    def pending_count(self):
        with self._cond:
            return len(self._waiting)

    def outstanding_count(self):
        """Tickets still awaiting a reply. Exposed for leak assertions and /health."""
        with self._cond:
            return len(self._tickets)
