"""Mutations: `gmail archive|label|unlabel` — dry-run by default.

    gmail archive --query "from:x@y.com older_than:30d"
    gmail archive 4321 4322 --yes
    gmail label --query "from:bank.example" --label "D - Banks" --yes
    gmail unlabel --query "label:Auto-Archive-1w" --label Auto-Archive-1w --yes

Guards, in the order they matter:

1. **Dry-run unless `--yes`.** Prints exactly what would change and stops.
2. **Archive NEVER deletes.** It removes the `\\Inbox` label; the thread stays in
   All Mail. `\\Deleted` + expunge — the IMAP way to "remove" mail — moves to
   Trash, and this code never issues it.
3. **Blast-radius cap.** Above `MAX_WITHOUT_FORCE` messages it refuses without
   `--force`. A query is easy to get wrong, and "archive 13,000 messages" should
   take a second, deliberate keystroke.
4. **Opt-out label is honoured**, the same `Don't-Auto-Archive` the Apps Script
   rules use — excluded in the query *and* re-checked per message, so a search
   quirk can't cost a protected thread.
5. **Every run is appended to `data/mutations.log`**, dry-runs included, so the
   record shows what was considered as well as what was done.
"""
import argparse
import datetime
import json
import re
import sys

import _gmail

# One mistyped query away from the whole mailbox: a real work inbox this was
# built against held over 13,000 messages. Past this, --force must be explicit.
MAX_WITHOUT_FORCE = 500
BATCH = 100
OPT_OUT_LABEL = "Don't-Auto-Archive"
INBOX_LABEL = "\\Inbox"


def log_mutation(entry):
    _gmail.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(_gmail.MUTATIONS_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def label_atom(label):
    r"""A label rendered for an `X-GM-LABELS` list.

    Google's own examples send system labels as bare atoms — `(\Inbox)`, not
    `("\\Inbox")` — and escaping a backslash inside a quoted string is exactly
    the kind of ambiguity that turns "archive" into a no-op or an error. So:
    system labels and simple names go bare; only names containing characters
    that need it (space, quote, parens) get quoted.
    """
    if label.startswith("\\"):
        return label                       # system label: bare atom, never encoded
    encoded = _gmail.mutf7_encode(label)   # `Notes - Reçus` -> `Notes - Re&AOc-us`
    if not re.search(r'[\s"()\\]', encoded):
        return encoded
    return _gmail.quote(encoded)


def store_labels(conn, uids, op, label):
    """`+X-GM-LABELS` / `-X-GM-LABELS` over a UID set, in batches."""
    assert op in ("+X-GM-LABELS", "-X-GM-LABELS"), op
    changed = 0
    for start in range(0, len(uids), BATCH):
        chunk = uids[start:start + BATCH]
        typ, data = conn.uid("STORE", b",".join(chunk), op,
                             f"({label_atom(label)})")
        if typ != "OK":
            raise SystemExit(f"gmail: STORE {op} failed: {data}")
        changed += len(chunk)
    return changed


ALL_MAIL = "[Gmail]/All Mail"


def server_supports(conn, capability):
    """Post-login capability check, case-insensitive."""
    try:
        typ, data = conn.capability()
        if typ != "OK":
            return False
        advertised = b" ".join(data).decode("ascii", "replace").upper().split()
    except Exception:
        advertised = [c.upper() for c in getattr(conn, "capabilities", ())]
    return capability.upper() in advertised


def archive_uids(conn, uids):
    r"""Archive = MOVE the message out of INBOX into All Mail.

    NOT `-X-GM-LABELS (\Inbox)`. That is the obvious reading of "archive" and it
    is what this code did first: Gmail answers `OK` and changes nothing, so it
    reports success while every message stays in the inbox. Verified the hard way
    on 2026-08-13 after "APPLIED to 898 messages" turned out to be a no-op.

    NOT `+FLAGS (\Deleted)` + EXPUNGE either: on Gmail that path obeys the
    account's "when I mark a message as deleted" setting, which may mean Trash.
    Archiving must never risk deletion, so if the server lacks MOVE we stop rather
    than fall back to something destructive.
    """
    # Ask the server now, do NOT trust conn.capabilities: imaplib caches the
    # PRE-login greeting, and Gmail advertises a shorter list before auth — MOVE
    # only appears afterwards. The cached list made this refuse a capability the
    # server plainly has.
    if not server_supports(conn, "MOVE"):
        raise SystemExit(
            "gmail: server does not advertise the MOVE capability, and the "
            "alternatives risk Trash rather than archive. Refusing."
        )
    moved = 0
    for start in range(0, len(uids), BATCH):
        chunk = uids[start:start + BATCH]
        typ, data = conn.uid("MOVE", b",".join(chunk), _gmail.mailbox_arg(ALL_MAIL))
        if typ != "OK":
            raise SystemExit(f"gmail: MOVE to {ALL_MAIL} failed: {data}")
        moved += len(chunk)
    return moved


def protected_uids(conn, uids):
    """Which of these carry the opt-out label. Checked against each message's own
    label list, so it does not rely on the search having excluded them."""
    if not uids:
        return set()
    protected = set()
    for start in range(0, len(uids), BATCH):
        chunk = uids[start:start + BATCH]
        typ, data = conn.uid("FETCH", b",".join(chunk), "(UID X-GM-LABELS)")
        if typ != "OK":
            raise SystemExit(f"gmail: label re-check failed: {data}")
        for item in data or []:
            raw = item[0] if isinstance(item, tuple) else item
            if not isinstance(raw, bytes):
                continue
            if OPT_OUT_LABEL in _gmail.parse_labels(raw):
                match = re.search(rb"\bUID (\d+)", raw)
                if match:
                    protected.add(match.group(1))
    return protected


def build_query(args):
    """The selection query. Archive excludes the opt-out label at the source."""
    query = args.query
    if args.action == "archive" and query:
        query = f'{query} -label:{_gmail.quote(OPT_OUT_LABEL)}'
    return query


def main(argv=None):
    cfg = _gmail.load_config()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["archive", "label", "unlabel"])
    parser.add_argument("uids", nargs="*", help="explicit UIDs (or use --query)")
    parser.add_argument("--account")
    parser.add_argument("--query", help="Gmail search selecting the messages")
    parser.add_argument("--label", help="label to add/remove (label|unlabel)")
    parser.add_argument("--yes", action="store_true", help="actually apply")
    parser.add_argument("--force", action="store_true",
                        help=f"allow more than {MAX_WITHOUT_FORCE} messages")
    args = parser.parse_args(argv)

    if args.action in ("label", "unlabel") and not args.label:
        raise SystemExit(f"gmail: {args.action} needs --label")
    if bool(args.query) == bool(args.uids):
        raise SystemExit("gmail: give either --query or explicit UIDs, not both")

    name, account = _gmail.resolve_account(cfg, args.account)
    query = build_query(args)

    conn = _gmail.connect(cfg, account)
    try:
        # readonly=False: this connection is going to write.
        if query:
            uids = _gmail.gmail_search(conn, query, readonly=False)
        else:
            conn.select("INBOX", readonly=False)
            uids = [u.encode() for u in args.uids]

        selected = len(uids)
        skipped = set()
        if args.action == "archive":
            skipped = protected_uids(conn, uids)
            uids = [u for u in uids if u not in skipped]

        target = len(uids)
        print(f"gmail {args.action}: {name} <{account['email']}>")
        print(f"  selection : {query or f'{selected} explicit UID(s)'}")
        print(f"  matched   : {selected}")
        if skipped:
            print(f"  protected : {len(skipped)} carrying {OPT_OUT_LABEL} — skipped")
        print(f"  to change : {target}")

        entry = {
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "account": name, "email": account["email"], "action": args.action,
            "label": args.label, "query": query, "matched": selected,
            "protected": len(skipped), "target": target,
            "dry_run": not args.yes,
            "uids": [u.decode() for u in uids[:200]],
        }

        if target == 0:
            print("  nothing to do.")
            log_mutation({**entry, "result": "no-op"})
            return 0

        if target > MAX_WITHOUT_FORCE and not args.force:
            log_mutation({**entry, "result": "refused-cap"})
            raise SystemExit(
                f"gmail: refusing to touch {target} messages in one go "
                f"(cap {MAX_WITHOUT_FORCE}). Re-run with --force if that is "
                "really what you want, or narrow the query."
            )

        if not args.yes:
            print(f"  DRY RUN — nothing changed. Re-run with --yes to apply.")
            log_mutation({**entry, "result": "dry-run"})
            return 0

        if args.action == "archive":
            changed = archive_uids(conn, uids)
        elif args.action == "label":
            changed = store_labels(conn, uids, "+X-GM-LABELS", args.label)
        else:
            changed = store_labels(conn, uids, "-X-GM-LABELS", args.label)

        print(f"  APPLIED to {changed} messages.")
        log_mutation({**entry, "result": "applied", "changed": changed})
        return 0
    finally:
        _gmail.close(conn)


if __name__ == "__main__":
    sys.exit(main())
