"""Assisted inbox review: `gmail review [--days N] [--query Q] [--json]`.

Prints a decision-ready view of the inbox — grouped by sender, because "these
12 are all newsletters" is the shape most archive decisions actually take.

METADATA ONLY. Never fetches a body: headers come via BODY.PEEK, which reads
without setting the \\Seen flag, so reviewing cannot mark your mail as read.
Use `gmail show <uid>` (Phase 1b) when you actually want to read one.
"""
import argparse
import collections
import datetime
import email.header
import email.utils
import json
import re
import sys

import _gmail

# Headers are all we ever ask for. PEEK is the load-bearing word: a plain
# BODY[...] fetch would silently mark every reviewed thread as read.
FETCH_ITEMS = (
    "(UID X-GM-LABELS X-GM-THRID INTERNALDATE FLAGS "
    "BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"
)
BATCH = 200

UID_RE = re.compile(rb"\bUID (?P<uid>\d+)")
THRID_RE = re.compile(rb"X-GM-THRID (?P<thrid>\d+)")
INTERNALDATE_RE = re.compile(rb'INTERNALDATE "(?P<date>[^"]+)"')
FLAGS_RE = re.compile(rb"FLAGS \((?P<flags>[^)]*)\)")


def decode_header_value(raw):
    """RFC 2047 → text. Subjects arrive as `=?UTF-8?B?...?=` far more often than
    not, and showing that to a human (or to Claude) is useless."""
    if not raw:
        return ""
    parts = email.header.decode_header(raw)
    out = []
    for text, charset in parts:
        if isinstance(text, bytes):
            out.append(text.decode(charset or "utf-8", "replace"))
        else:
            out.append(text)
    return " ".join(" ".join(out).split())


def parse_sender(raw_from):
    """(display name, email) — grouping keys off the address, not the name,
    since senders vary the display name far more than the address.

    Split the address out BEFORE decoding: running RFC 2047 decoding over the
    whole header first breaks the quoting around an encoded display name, and
    parseaddr then hands back a name padded with stray spaces.
    """
    name, addr = email.utils.parseaddr(raw_from or "")
    return decode_header_value(name), addr.strip().lower()


def age_days(internaldate, now=None):
    """Whole days since the message arrived, from IMAP's INTERNALDATE."""
    parsed = email.utils.parsedate_to_datetime(internaldate)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return max(0, (now - parsed).days)


def parse_fetch_pair(meta, literal, now=None):
    """One message's metadata from an IMAP FETCH tuple."""
    headers = email.message_from_bytes(literal)
    name, addr = parse_sender(headers.get("From", ""))
    uid = UID_RE.search(meta)
    thrid = THRID_RE.search(meta)
    date = INTERNALDATE_RE.search(meta)
    flags = FLAGS_RE.search(meta)
    flag_list = (flags.group("flags").decode().split() if flags else [])
    return {
        "uid": uid.group("uid").decode() if uid else None,
        "thread_id": thrid.group("thrid").decode() if thrid else None,
        "from_name": name,
        "from_email": addr,
        "subject": decode_header_value(headers.get("Subject", "")),
        "age_days": age_days(date.group("date").decode(), now=now) if date else None,
        "labels": [l for l in _gmail.parse_labels(meta) if not l.startswith("\\")],
        "unread": "\\Seen" not in flag_list,
    }


def fetch_metadata(conn, uids, now=None):
    messages = []
    for start in range(0, len(uids), BATCH):
        chunk = uids[start:start + BATCH]
        typ, data = conn.uid("FETCH", b",".join(chunk), FETCH_ITEMS)
        if typ != "OK":
            raise SystemExit(f"gmail: FETCH failed: {data}")
        for item in data or []:
            # imaplib hands back (metadata, literal) tuples interleaved with
            # bare b')' terminators; only the tuples carry a message.
            if isinstance(item, tuple) and len(item) >= 2:
                messages.append(parse_fetch_pair(item[0], item[1], now=now))
    return messages


def group_by_sender(messages):
    """Senders ordered by how much of the inbox they own — the biggest group is
    the highest-leverage archive decision."""
    groups = collections.defaultdict(list)
    for msg in messages:
        groups[msg["from_email"]].append(msg)
    out = []
    for addr, msgs in groups.items():
        labels = sorted({label for m in msgs for label in m["labels"]})
        ages = [m["age_days"] for m in msgs if m["age_days"] is not None]
        out.append({
            "from_email": addr,
            "from_name": next((m["from_name"] for m in msgs if m["from_name"]), ""),
            "count": len(msgs),
            "unread": sum(1 for m in msgs if m["unread"]),
            "oldest_days": max(ages) if ages else None,
            "newest_days": min(ages) if ages else None,
            "labels": labels,
            "messages": msgs,
        })
    out.sort(key=lambda g: (-g["count"], g["from_email"]))
    return out


def render(groups, total, account_name, email_addr, limit):
    lines = [
        f"Inbox review — {account_name} <{email_addr}> — {total} messages, "
        f"{len(groups)} senders",
        "",
    ]
    shown = groups[:limit]
    for group in shown:
        label_note = f"  [{', '.join(group['labels'])}]" if group["labels"] else ""
        lines.append(
            f"{group['count']:>4}  {group['from_email']:<45} "
            f"{group['unread']:>3} unread  "
            f"{group['newest_days']}–{group['oldest_days']}d old{label_note}"
        )
    if len(groups) > limit:
        hidden = groups[limit:]
        lines.append("")
        lines.append(
            f"… {len(hidden)} more senders ({sum(g['count'] for g in hidden)} messages) "
            f"— raise --limit to see them"
        )
    return "\n".join(lines)


def main(argv=None):
    cfg = _gmail.load_config()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", help="which account (default: the only one)")
    parser.add_argument("--days", type=int, help="how far back (default: config)")
    parser.add_argument("--query", help="raw Gmail search, overrides --days")
    parser.add_argument("--limit", type=int, default=15, help="sender groups to show")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    name, account = _gmail.resolve_account(cfg, args.account)
    days = args.days or cfg.get("defaults", {}).get("days", 30)
    query = args.query or f"in:inbox newer_than:{days}d"

    conn = _gmail.connect(cfg, account)
    try:
        # Check for Gmail's folder cap before trusting any count: it truncates
        # silently, so a capped mailbox looks complete and simply omits old mail.
        warning = _gmail.capped_warning(_gmail.mailbox_count(conn))
        uids = _gmail.gmail_search(conn, query, readonly=True)
        messages = fetch_metadata(conn, uids) if uids else []
    finally:
        _gmail.close(conn)

    if warning:
        print(f"gmail: {warning}", file=sys.stderr)

    groups = group_by_sender(messages)
    if args.as_json:
        json.dump({
            "account": name, "email": account["email"], "query": query,
            "total": len(messages), "groups": groups,
        }, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(render(groups, len(messages), name, account["email"], args.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
