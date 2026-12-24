from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from html import escape
from time import time
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from agent_inbox import store

LOCAL = ZoneInfo("America/Sao_Paulo")

# Telegram is for emergencies: only urgent entries push. Everything else waits in the inbox.
PUSHED = "urgent"
TELEGRAM_TEXT_LIMIT = 4096
ANSWER_PREVIEW_LIMIT = 512
CARD_EDIT_RETRY_DELAYS = (60, 300)


def buttons(entry: dict) -> list[list[str]] | None:
    """Answer buttons for the inbox-buttons Hermes plugin, as [label, callback data] rows.

    Only choice and approve: multi needs toggles, text and revise need words. None when any
    callback data passes Telegram's 64-byte limit, so the card falls back to a text reply.
    """
    control = entry.get("control") or {}
    ctype = control.get("type")
    if ctype == "choice":
        pairs = [
            [("⭐ " if opt.get("recommended") else "") + opt["label"], f"ib:{entry['id']}:{opt['id']}"]
            for opt in control.get("options") or []
        ]
    elif ctype == "approve":
        pairs = [["Approve", f"ib:{entry['id']}:approve"]]
    else:
        return None
    if any(len(data.encode()) > 64 for _, data in pairs):
        return None
    return pairs


def card(entry: dict, *, ui: str, tappable: bool = False, settled: bool = False) -> str:
    """Telegram card. Sends use Hermes Markdown; settled edits use explicit Telegram HTML.

    A tappable card goes out with buttons(), so a choice drops its numbered list.
    """
    project = os.path.basename((entry.get("asker") or {}).get("project") or "")
    title = entry["title"]
    head = f"<b>{escape(title, quote=False)}</b>" if settled else f"*{title}*"
    if entry.get("priority") == "urgent":
        head = "🚨 Urgent: " + head
    attribution = " · ".join(([f"from {project}"] if project else []) + [entry["id"]])
    if settled:
        link = f'<a href="{escape(ui)}">Open details</a>'
        return "\n".join([head, escape(attribution, quote=False), link])

    lines = [head, attribution]
    # The pages to open before answering, each with its address, so the phone can open them from the card.
    for link in entry.get("links") or []:
        lines.append(f"• {link['label']}: {link['url']}")
    control = entry.get("control") or {}
    ctype = control.get("type")
    options = control.get("options") or []
    if ctype == "choice" and tappable:
        pass
    elif ctype in ("choice", "multi"):
        for i, opt in enumerate(options, start=1):
            mark = " (recommended)" if opt.get("recommended") else ""
            lines.append(f"{i}. {opt['label']}{mark}")
        lines.append(f"Reply with a number (1–{len(options)})" if ctype == "choice" else "Reply with numbers, e.g. 1 3")
    elif ctype == "text":
        lines.append("Reply with your answer")
    elif ctype == "approve":
        lines.append('Tap Approve, or reply "revise: reason"' if tappable else 'Reply "approve" or "revise: reason"')
    label = "Open the inbox page for context" if entry.get("context") else "Open details"
    lines.append(f"[{label}]({ui})")
    return "\n".join(lines)


_warned_unset = False


# Hermes's home Telegram channel. An empty AGENT_INBOX_TELEGRAM_TO turns pushes off.
DEFAULT_TELEGRAM_TO = "telegram"


def _target() -> str:
    return os.environ.get("AGENT_INBOX_TELEGRAM_TO", DEFAULT_TELEGRAM_TO)


def hermes_send(to: str, text: str) -> None:
    subprocess.run(["hermes", "send", "--to", to, text], check=False, timeout=60)


def _hermes_card_command(args: list[str], text: str) -> dict:
    try:
        proc = subprocess.run(
            ["hermes", "inbox-card", *args],
            input=text, text=True, capture_output=True, timeout=60,
        )
        if proc.returncode != 0:
            print(f"inbox-card failed: {proc.stdout.strip() or proc.stderr.strip()}", file=sys.stderr)
        # Hermes may print startup messages before the plugin's JSON response.
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        if isinstance(result, dict) and (proc.returncode == 0 or result.get("ok") is False):
            return result
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        print(f"inbox-card failed: {exc}", file=sys.stderr)
    return {}


def hermes_card(to: str, text: str, pairs: list[list[str]]) -> dict | None:
    result = _hermes_card_command(["--to", to, "--buttons", json.dumps(pairs)], text)
    if result.get("ok") and result.get("chat_id") and type(result.get("message_id")) is int:
        return {"chat_id": result["chat_id"], "message_id": result["message_id"]}
    return None


def hermes_edit_card(chat_id: str, message_id: int, text: str) -> dict:
    return _hermes_card_command(
        ["--to", f"telegram:{chat_id}", "--edit-message", str(message_id)], text,
    )


def notify_mac(title: str, body: str) -> None:
    safe = body.replace('"', "'")[:180]
    title_safe = title.replace('"', "'")[:80]
    subprocess.run(
        ["osascript", "-e", f'display notification "{safe}" with title "{title_safe}"'],
        check=False, timeout=10,
    )


def say(text: str) -> None:
    """Opt-in voice. agt read speaks in the background; agt say is a blocking dialog."""
    if os.environ.get("AGENT_INBOX_SAY") != "1":
        return
    try:
        subprocess.Popen(
            ["agt", "read", "--title", "Inbox", "--text", text[:500], "--background"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )
    except OSError as exc:
        print(f"voice failed: {exc}", file=sys.stderr)


def _ops_get(conn, key: str):
    row = conn.execute("SELECT value FROM ops WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else None


def _ops_put(conn, key: str, value: dict) -> None:
    conn.execute(
        """
        INSERT INTO ops (key, value) VALUES (%s, %s)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """,
        (key, Jsonb(value)),
    )


def _notified(conn) -> set[str]:
    value = _ops_get(conn, "notified") or {}
    return set(value.get("ids") or [])


def _mark_notified(conn, ids: list[str]) -> None:
    if not ids:
        return
    merged = sorted(_notified(conn) | set(ids))
    _ops_put(conn, "notified", {"ids": merged})


def _link(entry: dict, ui: str) -> str:
    if ui.rstrip("/").endswith(str(entry["id"])):
        return ui
    return f"{ui.rstrip('/')}/e/{entry['id']}"


def _visible(entry: dict) -> bool:
    if entry.get("kind") == "post":
        return entry.get("state") == "unread"
    return entry.get("state", "open") == "open"


def _warn_unset() -> None:
    global _warned_unset
    if _warned_unset:
        return
    print("telegram pushes off (AGENT_INBOX_TELEGRAM_TO is empty)", file=sys.stderr)
    _warned_unset = True


def _send(to: str, text: str) -> None:
    try:
        hermes_send(to, text)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"telegram send failed: {exc}", file=sys.stderr)


def _send_card(conn, to: str, entry: dict, ui: str) -> None:
    link = _link(entry, ui)
    pairs = buttons(entry)
    if entry.get("kind") == "ask" or pairs:
        sent = hermes_card(to, card(entry, ui=link, tappable=bool(pairs)), pairs or [])
        if sent:
            if entry.get("kind") == "ask":
                reference = {**sent, "text": card(entry, ui=link, settled=True)}
                conn.execute(
                    "UPDATE entries SET telegram_card = %s WHERE id = %s",
                    (Jsonb(reference), entry["id"]),
                )
            return
    _send(to, card(entry, ui=link))


def push_new(conn, entries: list[dict], *, now: datetime, ui: str) -> None:
    seen = _notified(conn)
    fresh = [entry for entry in entries if _visible(entry) and entry["id"] not in seen]
    urgent = [entry for entry in fresh if entry["priority"] == PUSHED]
    target = _target()
    if urgent and target:
        for entry in urgent:
            _send_card(conn, target, entry, ui)
    elif urgent:
        _warn_unset()
    for entry in urgent:
        notify_mac(entry["title"], entry["title"])
        say(entry["title"])
    # Marked even when not pushed, so raising one to urgent later does not replay old ones.
    _mark_notified(conn, [entry["id"] for entry in fresh])


def push_pending(conn, *, now: datetime | None = None, ui: str | None = None) -> None:
    from agent_inbox import store
    asks = store.list_entries(conn, kind="ask", states=["open"], limit=200, include_context=True)
    posts = store.list_entries(conn, kind="post", states=["unread"], limit=200, include_context=True)
    when = now or datetime.now(LOCAL)
    origin = ui or os.environ.get("INBOX_UI_ORIGIN", "http://127.0.0.1:8797")
    push_new(conn, asks + posts, now=when, ui=origin)


def push_answerable(conn, ids: list[str]) -> None:
    """One push for urgent questions whose session can hear an answer again."""
    if not ids:
        return
    rows = conn.execute(
        "SELECT id, title FROM entries WHERE id = ANY(%s) AND state = 'open' AND priority = %s ORDER BY created_at",
        (ids, PUSHED),
    ).fetchall()
    if not rows:
        return
    noun = "question is" if len(rows) == 1 else "questions are"
    text = f"{len(rows)} urgent {noun} answerable again\n" + "\n".join(f"• {row['title']} ({row['id']})" for row in rows)
    target = _target()
    if target:
        _send(target, text)
    else:
        _warn_unset()
    notify_mac("answerable again", text)
    say(text)


def settle_cards(conn) -> None:
    """Reconcile sent cards after the sweep, including an ask closed while its card was sending."""
    rows = conn.execute(
        """
        SELECT id, state, answer, telegram_card FROM entries
        WHERE telegram_card IS NOT NULL AND NOT (telegram_card ? 'settled')
          AND NOT (telegram_card ? 'edit_failed')
          AND state IN ('answered', 'delivered', 'undelivered', 'withdrawn', 'superseded', 'expired')
        """
    ).fetchall()
    for row in rows:
        reference = row["telegram_card"]
        if reference.get("edit_retry_at", 0) > time():
            continue
        update = {"settled": True}
        answer = row["answer"]
        if not answer or answer["via"] != "telegram":
            if answer:
                preview = _shown(answer["value"])
                if len(preview) > ANSWER_PREVIEW_LIMIT:
                    preview = preview[:ANSWER_PREVIEW_LIMIT - 1].rstrip() + "…"
                outcome = f"Answered via {answer['via']}: {preview}"
            else:
                outcome = row["state"].capitalize()
            outcome = escape(outcome, quote=False)
            text = f"{reference['text']}\n\n{outcome}"
            # Count before HTML parsing as a conservative bound, including non-BMP characters.
            if len(text.encode("utf-16-le")) // 2 > TELEGRAM_TEXT_LIMIT:
                # Retain the details link when a long title leaves too little room.
                link = reference["text"].rsplit("\n", 1)[-1]
                text = f"{row['id']}\n{link}\n\n{outcome}"
            result = hermes_edit_card(reference["chat_id"], reference["message_id"], text)
            if not result.get("ok"):
                attempts = reference.get("edit_attempts", 0)
                if result.get("terminal") or attempts >= len(CARD_EDIT_RETRY_DELAYS):
                    update = {"edit_failed": True}
                else:
                    update = {
                        "edit_attempts": attempts + 1,
                        "edit_retry_at": time() + CARD_EDIT_RETRY_DELAYS[attempts],
                    }
        conn.execute(
            "UPDATE entries SET telegram_card = telegram_card || %s WHERE id = %s",
            (Jsonb(update), row["id"]),
        )


def _shown(value):
    return ", ".join(value) if isinstance(value, list) else value


def note_answered(entry_id: str, via: str, value, priority: str = "normal") -> None:
    """Close the loop on Telegram for an urgent question answered somewhere else."""
    target = _target()
    if not target or priority != PUSHED:
        return
    _send(target, f"{entry_id} answered via {via}: {_shown(value)}")


def urgent_counts(conn, project: str | None = None) -> str:
    """The feed's banner: urgent entries still waiting on Tiago, per engine. project narrows it to one project."""
    scoped = None if project is None else store.stored_projects_for(conn, project)
    if project is not None and not scoped:
        return ""
    rows = conn.execute(
        """
        SELECT engine, count(*) AS n FROM entries
        WHERE priority = 'urgent' AND engine IS NOT NULL
          AND ((kind = 'ask' AND state = 'open') OR (kind = 'post' AND state = 'unread'))
          AND (%(projects)s::text[] IS NULL OR project = ANY(%(projects)s))
        GROUP BY engine
        """,
        {"projects": scoped},
    ).fetchall()
    counts = {row["engine"]: row["n"] for row in rows}
    parts = [f"{counts[name]} from {name}" for name in ("claude", "codex", "cursor") if counts.get(name)]
    if not parts:
        return ""
    return "Urgent and waiting: " + ", ".join(parts)
