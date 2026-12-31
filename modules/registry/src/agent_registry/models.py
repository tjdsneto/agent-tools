from __future__ import annotations
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from agent_registry.constants import DEFAULT_PROVIDERS, STALE_SECONDS

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def parse_pid(value: Any) -> int | None:
    """Positive int, or None. Lenient: bad values do not crash a registry load."""
    if value is None or value == "":
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def normalize_text(value: str | None) -> str | None:
    """Empty / whitespace → None; otherwise stripped text."""
    if value is None:
        return None
    s = str(value).strip()
    return s or None

# Back-compat alias used by older call sites / docs.
normalize_model = normalize_text


def resolve_provider(agent_type: str | None, provider: str | None = None) -> str | None:
    """Explicit provider wins; otherwise the harness's historical billing default."""
    explicit = normalize_text(provider)
    if explicit is not None:
        return explicit
    if not agent_type:
        return None
    return DEFAULT_PROVIDERS.get(str(agent_type).strip())


@dataclass
class Session:
    registry_id: str
    session_id: str
    agent_type: str
    directory: str
    parent_session_id: str | None
    status: str
    summary: str
    issue: str | None
    pr: dict[str, str] | None
    branch: str | None
    goflow_timer_id: str | None
    registered_at: str
    last_ping: str
    updated_at: str
    model: str | None = None
    title: str | None = None
    active_seconds: float = 0.0
    # Harness address, harvested by the hook. Distinct from `title` (topic)
    # and from `status` (work state: idle/working/reviewing/blocked/waiting).
    peer_name: str | None = None
    socket: str | None = None
    pid: int | None = None
    peer_status: str | None = None
    # Billing provider (anthropic, deepseek, openai, …). None → resolve_provider.
    provider: str | None = None
    # Harness-native conversation id when the row is keyed on a launcher id (e.g. agy under ANA_SESSION_ID).
    conversation_id: str | None = None
    # Cursor surface: agents, classic, or cli. None means unknown.
    cursor_chat_kind: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Session:
        from agent_registry.cursor_transcripts import normalize_kind

        return cls(
            registry_id=d["registry_id"],
            session_id=d["session_id"],
            agent_type=d["agent_type"],
            directory=d["directory"],
            parent_session_id=d.get("parent_session_id"),
            status=d.get("status", "idle"),
            summary=d.get("summary") or "",
            issue=d.get("issue"),
            pr=d.get("pr"),
            branch=d.get("branch"),
            goflow_timer_id=d.get("goflow_timer_id"),
            registered_at=d["registered_at"],
            last_ping=d["last_ping"],
            updated_at=d["updated_at"],
            model=normalize_text(d.get("model")),
            title=normalize_text(d.get("title")),
            active_seconds=float(d.get("active_seconds") or 0.0),
            peer_name=normalize_text(d.get("peer_name")),
            socket=normalize_text(d.get("socket")),
            pid=parse_pid(d.get("pid")),
            peer_status=normalize_text(d.get("peer_status")),
            provider=normalize_text(d.get("provider")),
            conversation_id=normalize_text(d.get("conversation_id")),
            cursor_chat_kind=normalize_kind(d.get("cursor_chat_kind")),
        )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["provider"] = resolve_provider(self.agent_type, self.provider)
        return d

@dataclass
class RegistryFile:
    version: int = 1
    sessions: list[Session] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "sessions": [s.to_dict() for s in self.sessions]}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> RegistryFile:
        return cls(
            version=int(d.get("version", 1)),
            sessions=[Session.from_dict(s) for s in d.get("sessions", [])],
        )

def _parse_iso(s: str) -> datetime:
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)

def is_stale(session: Session, *, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    ping = _parse_iso(session.last_ping)
    if ping.tzinfo is None:
        ping = ping.replace(tzinfo=timezone.utc)
    if (now - ping).total_seconds() <= STALE_SECONDS:
        return False
    # A live process waiting on a long background task stays active past the 1h ping window.
    if session.status == "waiting" and session.pid is not None:
        from agent_registry.transport import pid_alive

        if pid_alive(session.pid):
            return False
    return True


def is_expired(session: Session, *, now: datetime | None = None) -> bool:
    """Stale, last pinged before the start of `now`'s day (local time by default), and not a live process.

    A quiet row is a session waiting for its user, so it stays listed through the day it was used, and a
    session whose recorded pid is still alive stays listed across midnight until it unregisters or exits
    (`dead_pid`). Rows with no recorded pid (Cursor chats, older rows) — or Cursor rows whose recorded
    pid is Cursor's shared non-session worker rather than a chat process — still expire at day's end.
    """
    now = now or datetime.now().astimezone()
    if not is_stale(session, now=now):
        return False
    ping = _parse_iso(session.last_ping)
    if ping.tzinfo is None:
        ping = ping.replace(tzinfo=timezone.utc)
    if not (ping < now.replace(hour=0, minute=0, second=0, microsecond=0)):
        return False
    if session.pid is not None:
        from agent_registry.transport import pid_alive

        if pid_alive(session.pid):
            if session.agent_type == "cursor":
                from agent_registry.launch import is_cursor_non_session_pid

                if is_cursor_non_session_pid(session.pid):
                    return True
            return False
    return True


def accumulate_active_seconds(
    prev_last_ping: str, now_ts: str, active_seconds: float, *, gap_limit: int
) -> float:
    """Add the gap since the previous ping to the running active total.

    A gap within ``gap_limit`` is a continuation and counts. A larger gap is a
    resume (the session went idle), so it starts a new active segment and adds
    nothing. Non-positive gaps (clock skew / identical timestamps) add nothing.
    """
    prev = _parse_iso(prev_last_ping)
    now = _parse_iso(now_ts)
    if prev.tzinfo is None:
        prev = prev.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    gap = (now - prev).total_seconds()
    if 0 < gap <= gap_limit:
        return active_seconds + gap
    return active_seconds

def public_view(session: Session) -> dict[str, Any]:
    d = session.to_dict()
    d.pop("registry_id", None)
    return d
