"""Unsubscribe from bulk senders, journalled: `gmail unsubscribe|unsub-check`.

    gmail unsubscribe --from news@example.com --from hello@example.org  # dry run
    gmail unsubscribe --from news@example.com --yes
    gmail unsub-check                                                   # sneak-back audit

**Only RFC 8058 one-click is ever automated.** A sender that declares
`List-Unsubscribe-Post: List-Unsubscribe=One-Click` is promising that a bare POST
to its https endpoint unsubscribes immediately, with no confirmation page and no
side effects. Anything else — a bare http link, or `mailto:` only — is reported
for you to do by hand:

- a plain http link may be a *confirmation page*, or a one-click-tracking pixel,
  or a "manage preferences" form; POSTing at it blindly does something unknown.
- `mailto:` means sending mail as you. That is a bigger act than archiving, and
  this tool does not send mail.

Every attempt is journalled to `data/unsubscribes.json` — the record exists
precisely so `unsub-check` can later prove whether a sender started sending
again after being told to stop.
"""
import argparse
import collections
import datetime
import email
import json
import pathlib
import sys
import urllib.error
import urllib.request

import _gmail
import review
import subscriptions

JOURNAL = _gmail.DATA_DIR / "unsubscribes.json"
HEADER_ITEMS = ("(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS "
                "(FROM LIST-UNSUBSCRIBE LIST-UNSUBSCRIBE-POST LIST-ID)])")
ONE_CLICK_BODY = b"List-Unsubscribe=One-Click"
# How many recent messages to sample looking for a List-Unsubscribe header.
SAMPLE_DEPTH = 12
TIMEOUT = 30


def load_journal():
    try:
        return json.loads(JOURNAL.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {"entries": []}


def save_journal(journal):
    _gmail.DATA_DIR.mkdir(parents=True, exist_ok=True)
    JOURNAL.write_text(json.dumps(journal, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")


def parse_unsub_targets(raw_header):
    r"""URLs out of a `List-Unsubscribe` header: `<https://…>, <mailto:…>`.

    The header must be RFC 2047 *decoded* first. Encoding a structured header as
    an encoded-word is technically wrong, but real senders do it — four of them
    in one mailbox, a newsletter platform among them, all shipped
    `=?us-ascii?Q?=3Chttps=3A=2F=2F…?=` folded across several lines. Parsing that
    raw finds no URL, so the tool reported "no https endpoint" and skipped four
    senders that were perfectly unsubscribable.
    """
    out = {"http": None, "mailto": None}
    decoded = review.decode_header_value(raw_header) if raw_header else ""
    # decode_header_value collapses whitespace, which also un-folds the header.
    for part in decoded.split(","):
        target = part.strip().strip("<>").strip()
        if target.lower().startswith("http") and not out["http"]:
            out["http"] = target
        elif target.lower().startswith("mailto:") and not out["mailto"]:
            out["mailto"] = target
    return out


def newest_bulk_headers(conn, sender):
    """Unsubscribe details from the most recent message by this sender.

    Newest on purpose: senders rotate endpoints, and an unsubscribe URL from two
    years ago may be dead or point at a retired list.
    """
    # All Mail, not INBOX: the natural order is archive-then-unsubscribe (and you
    # may unsubscribe months later from the journal), so by the time we look the
    # messages are usually out of the inbox. Searching INBOX reported "no messages
    # found" for four senders that had thousands of matching messages one folder over.
    uids = _gmail.gmail_search(conn, f"from:{sender}",
                               mailbox="[Gmail]/All Mail", readonly=True)
    if not uids:
        return None
    # Walk back from the newest until a message actually carries the header. A
    # sender's newest mail is not necessarily bulk — SaaS vendors often send
    # personal-looking mail too, and sampling only the newest reported
    # "no endpoint" for senders whose older messages unsubscribe fine.
    for uid in reversed(uids[-SAMPLE_DEPTH:]):
        typ, data = conn.uid("FETCH", uid, HEADER_ITEMS)
        candidate = None
        for item in data or []:
            if isinstance(item, tuple) and len(item) >= 2:
                candidate = email.message_from_bytes(item[1])
        if candidate is None or not candidate.get("List-Unsubscribe"):
            continue
        headers = candidate
        if True:
            targets = parse_unsub_targets(headers.get("List-Unsubscribe"))
            post = (headers.get("List-Unsubscribe-Post") or "").lower()
            name, addr = review.parse_sender(headers.get("From", ""))
            return {
                "sender": sender, "from_email": addr, "from_name": name,
                "list_id": (headers.get("List-Id") or "").strip(),
                "http": targets["http"], "mailto": targets["mailto"],
                "one_click": "one-click" in post,
                "messages": len(uids),
            }
    return None


def distinct_bulk_senders(cfg, account_cfg, domain):
    """Which addresses under this domain actually send bulk mail."""
    conn = _gmail.connect(cfg, account_cfg)
    found = set()
    try:
        uids = _gmail.gmail_search(conn, f"from:{domain}", mailbox="[Gmail]/All Mail",
                                   readonly=True)
        for uid in reversed(uids[-SAMPLE_DEPTH:]):
            typ, data = conn.uid("FETCH", uid, HEADER_ITEMS)
            for item in data or []:
                if isinstance(item, tuple) and len(item) >= 2:
                    headers = email.message_from_bytes(item[1])
                    if headers.get("List-Unsubscribe"):
                        found.add(review.parse_sender(headers.get("From", ""))[1])
    finally:
        _gmail.close(conn)
    return found


def post_one_click(url):
    """RFC 8058 POST. Returns (ok, detail) — never raises."""
    request = urllib.request.Request(
        url, data=ONE_CLICK_BODY, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "gmail-cli/1.0 (agent-tools)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        # 2xx/3xx are success; some senders answer 4xx yet still unsubscribe, so
        # report the code rather than pretending to know.
        return (200 <= exc.code < 400), f"HTTP {exc.code}"
    except Exception as exc:                       # DNS, TLS, timeout
        return False, f"{type(exc).__name__}: {exc}"


def cmd_unsubscribe(args, cfg):
    name, account = _gmail.resolve_account(cfg, args.account)
    conn = _gmail.connect(cfg, account)
    try:
        found = [h for h in (newest_bulk_headers(conn, s) for s in args.senders) if h]
        # Policy guard: never unsubscribe from account/transactional mail. Losing a
        # receipt or a login code is the one unrecoverable mistake here.
        for h in found:
            h["purpose"], h["promo_share"] = _gmail.purpose_of(
                conn, [h["sender"]], mailbox="[Gmail]/All Mail")
    finally:
        _gmail.close(conn)

    # Block ONLY on the reliable signal. A low promotional share does not mean
    # transactional — Gmail files content newsletters under Updates, and refusing
    # those would refuse exactly the content newsletters worth leaving.
    import subscriptions
    # A bare-domain --from picks whichever recent message happens to carry the
    # header, so on a mixed domain it can unsubscribe the WRONG list. The
    # near-miss: `--from streaming.example` hit the surveys list by luck when
    # account.streaming.example (billing, sign-in alerts) was equally reachable.
    ambiguous = []
    for h in found:
        if "@" in h["sender"] or args.force:
            continue
        senders = distinct_bulk_senders(cfg, account, h["sender"])
        if len(senders) > 1 or any(subscriptions.risky_address(x) for x in senders):
            h["_addresses"] = senders
            ambiguous.append(h)
    if ambiguous:
        print("  REFUSED — bare domain covers several senders; name the address instead:")
        for h in ambiguous:
            print(f"    - {h['sender']}: {', '.join(sorted(h['_addresses']))}")
        found = [h for h in found if h not in ambiguous]

    blocked = [h for h in found
               if subscriptions.risky_address(h["sender"]) and not args.force]
    if blocked:
        print("  REFUSED — account/security-shaped addresses, never unsubscribed:")
        for h in blocked:
            print(f"    - {h['sender']}  ({round(h['promo_share']*100)}% promotional)")
        print("    Label them instead, or pass --force if you are certain.")
        found = [h for h in found if h not in blocked]

    missing = set(args.senders) - {h["sender"] for h in found}
    for sender in sorted(missing):
        print(f"  !! {sender}: no messages found — skipped")

    automatable = [h for h in found if h["one_click"] and h["http"]]
    manual = [h for h in found if h not in automatable]

    print(f"gmail unsubscribe: {name} <{account['email']}>")
    print(f"  one-click (automatable): {len(automatable)}")
    print(f"  manual (yours to do)   : {len(manual)}")
    for h in manual:
        why = "no https endpoint" if not h["http"] else "does not declare one-click"
        print(f"    - {h['sender']}: {why}")
        print(f"      {h['http'] or h['mailto']}")

    if not args.yes:
        print()
        for h in automatable:
            print(f"  would POST: {h['sender']}")
            print(f"              {h['http']}")
        print("  DRY RUN — nothing sent. Re-run with --yes.")
        return 0

    journal = load_journal()
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for h in automatable:
        ok, detail = post_one_click(h["http"])
        print(f"  {'OK ' if ok else 'FAIL'} {h['sender']:<40} {detail}")
        journal["entries"].append({
            "ts": now, "account": name, "sender": h["sender"],
            "from_name": h["from_name"], "list_id": h["list_id"],
            "method": "rfc8058-one-click", "url": h["http"],
            "result": detail, "ok": ok,
            "messages_at_time": h["messages"],
        })
    for h in manual:
        journal["entries"].append({
            "ts": now, "account": name, "sender": h["sender"],
            "from_name": h["from_name"], "list_id": h["list_id"],
            "method": "manual-required", "url": h["http"] or h["mailto"],
            "result": "not attempted", "ok": False,
            "messages_at_time": h["messages"],
        })
    save_journal(journal)
    print(f"  journalled to {JOURNAL}")
    return 0


def load_infringements():
    try:
        return json.loads(INFRINGEMENTS.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {"senders": {}}


def record_infringement(ledger, sender, address, msgs, unsubscribed_on):
    """One strike per (sender, address) per check run.

    Keyed by the ADDRESS actually sending, not the journal's sender string: a
    bare-domain journal entry (`shop.example.com.br`) hides which list resumed, and a
    publisher that moves you to a new sending address after an unsubscribe is a
    different offence from one that ignores it outright.
    """
    key = f"{sender}|{address}"
    rec = ledger["senders"].setdefault(key, {
        "sender": sender, "address": address,
        "unsubscribed_on": unsubscribed_on, "strikes": 0, "observations": [],
    })
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    if any(o["date"] == today for o in rec["observations"]):
        return rec                      # already counted today; do not inflate
    rec["strikes"] += 1
    rec["observations"].append({"date": today, "messages_since": msgs})
    return rec


def resumed_addresses(conn, sender, since, handled):
    """{address: count} for mail after `since`, minus addresses we deliberately kept.

    The exclusion matters: if the journal entry is a bare domain
    (`streaming.example`), then without it `info@account.streaming.example` — kept
    on purpose for sign-in alerts — is counted as the sender sneaking back.
    """
    exact, domains = handled
    out = collections.Counter()
    uids = _gmail.gmail_search(conn, f"from:{sender} after:{since}",
                               mailbox="[Gmail]/All Mail", readonly=True)
    for start in range(0, len(uids), 100):
        typ, data = conn.uid("FETCH", b",".join(uids[start:start + 100]),
                             "(BODY.PEEK[HEADER.FIELDS (FROM)])")
        for item in data or []:
            if isinstance(item, tuple) and len(item) >= 2:
                addr = review.parse_sender(
                    email.message_from_bytes(item[1]).get("From", ""))[1]
                if addr and not subscriptions.is_handled(addr, exact, domains):
                    out[addr] += 1
    return out


def cmd_check(args, cfg):
    """Did anyone start sending again after being unsubscribed?

    This is the whole point of the journal: "they sneak back in" is a feeling
    until there is a dated record to measure against.
    """
    journal = load_journal()
    if not journal["entries"]:
        print("gmail unsub-check: journal is empty — nothing to audit yet.")
        return 0
    ledger = load_infringements()
    # KEPT senders only. The journal must not be an exclusion here.
    handled = subscriptions.rule_senders()

    # Earliest successful unsubscribe per sender is the fairest baseline.
    first_ok = {}
    for entry in journal["entries"]:
        if entry.get("ok"):
            prev = first_ok.get(entry["sender"])
            if prev is None or entry["ts"] < prev["ts"]:
                first_ok[entry["sender"]] = entry
    manual_pending = sorted({e["sender"] for e in journal["entries"]
                             if e.get("method") == "manual-required"}
                            - set(first_ok))

    name, account = _gmail.resolve_account(cfg, args.account)
    conn = _gmail.connect(cfg, account)
    try:
        print(f"gmail unsub-check: {name} <{account['email']}> — "
              f"{len(first_ok)} unsubscribed sender(s)")
        sneaky = []
        for sender, entry in sorted(first_ok.items()):
            since = entry["ts"][:10].replace("-", "/")
            # Gmail's `after:` is date-granular, which is fine for this purpose.
            by_addr = resumed_addresses(conn, sender, since, handled)
            days = (datetime.datetime.now(datetime.timezone.utc)
                    - datetime.datetime.fromisoformat(entry["ts"])).days
            total = sum(by_addr.values())
            flag = "RESUMED" if total else "quiet"
            print(f"  {flag:<9} {sender:<40} {total:>4} msgs since "
                  f"{entry['ts'][:10]} ({days}d ago)")
            for addr, count in by_addr.most_common():
                rec = record_infringement(ledger, sender, addr, count,
                                          entry["ts"][:10])
                same = (addr.lower() == sender.lower())
                kind = "IGNORED unsubscribe" if same else "new sending address"
                mark = ("  ** ESCALATE: report as spam **"
                        if rec["strikes"] >= ESCALATE_AT_STRIKES else "")
                print(f"      {addr:<44} {count:>3} | strike {rec['strikes']} "
                      f"| {kind}{mark}")
                sneaky.append((addr, count, same, rec["strikes"]))
        if manual_pending:
            print()
            print("  still needs a manual unsubscribe:")
            for sender in manual_pending:
                print(f"    - {sender}")
    finally:
        _gmail.close(conn)

    _gmail.DATA_DIR.mkdir(parents=True, exist_ok=True)
    INFRINGEMENTS.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")

    ignored = [x for x in sneaky if x[2]]
    moved = [x for x in sneaky if not x[2]]
    escalate = [x for x in sneaky if x[3] >= ESCALATE_AT_STRIKES]
    print()
    print(f"  ignored the unsubscribe : {len(ignored)}  (same address still sending)")
    print(f"  new sending address     : {len(moved)}  (unsubscribe was list-scoped)")
    print(f"  at/over {ESCALATE_AT_STRIKES} strikes       : {len(escalate)}"
          + ("  -> report as spam" if escalate else ""))
    print(f"  ledger: {INFRINGEMENTS}")
    return 0


PENDING_NOTE = _gmail.DATA_DIR / "unsubscribes-pending.md"
INFRINGEMENTS = _gmail.DATA_DIR / "infringements.json"

# Escalation rule: do not report a sender on the first
# resumption. Record it. Report as spam only if it keeps coming back. A strike is
# one `unsub-check` run that saw mail after a successful unsubscribe.
ESCALATE_AT_STRIKES = 2

# Why an attempt did not stick, and what to try next. Kept here rather than in a
# hand-written note so it cannot drift from what actually happened.
NEXT_STEPS = {
    "http-405": ("Declares RFC 8058 one-click, then rejects POST (HTTP 405). The "
                 "sender's own advert is wrong — open the URL in a browser (a GET)."),
    "http-failed": ("The one-click POST failed. Retry later — it may be transient — "
                    "then open the URL in a browser if it keeps failing."),
    "mailto-only": ("No https endpoint, only mailto:. Send that empty mail yourself; "
                    "this tool deliberately does not send mail as you."),
    "http-no-oneclick": ("An https link that does not declare RFC 8058 one-click. "
                         "Open it in a browser; it may be a confirmation page."),
    "no-endpoint": ("No usable endpoint in List-Unsubscribe. Unsubscribe from a link "
                    "inside the message body, or block the sender."),
    "ignored": ("Unsubscribed successfully, but still sending. Escalate: Gmail's "
                "'Report spam' is the practical lever once a sender ignores RFC 8058."),
}


def classify(entry):
    result = (entry.get("result") or "").lower()
    if entry.get("method") == "manual-required":
        url = entry.get("url") or ""
        if url.startswith("mailto:"):
            return "mailto-only"
        # An http URL that simply never declared one-click is NOT "no endpoint" —
        # it just needs a browser. Conflating the two sent the wrong next step.
        return "http-no-oneclick" if url.startswith("http") else "no-endpoint"
    if "405" in result:
        return "http-405"
    return "http-failed"


def pending_by_sender(journal):
    """Senders whose unsubscribe never landed.

    A sender with ANY successful attempt is resolved, even if earlier attempts
    failed — three senders were first mis-reported as having no endpoint (a parser
    bug) and later unsubscribed fine, and they must not linger in the note.
    """
    latest, resolved = {}, set()
    for entry in journal.get("entries", []):
        sender = entry["sender"]
        if entry.get("ok"):
            resolved.add(sender)
        prev = latest.get(sender)
        if prev is None or entry["ts"] >= prev["ts"]:
            latest[sender] = entry
    return {s: e for s, e in latest.items() if s not in resolved}


def render_note(pending):
    lines = [
        "# Unsubscribes that did not stick",
        "",
        "**Generated by `gmail unsub-pending` — do not hand-edit.** Rebuilt from",
        "`unsubscribes.json`, so a sender that later unsubscribes disappears from here",
        "on its own.",
        "",
    ]
    if not pending:
        lines += ["Nothing pending. Every journalled unsubscribe landed.", ""]
        return "\n".join(lines)

    groups = collections.defaultdict(list)
    for sender, entry in sorted(pending.items()):
        groups[classify(entry)].append((sender, entry))

    for kind, items in sorted(groups.items()):
        lines.append(f"## {kind} ({len(items)})")
        lines.append("")
        lines.append(NEXT_STEPS.get(kind, "Unknown failure mode."))
        lines.append("")
        for sender, entry in items:
            lines.append(f"- **{sender}** — {entry.get('from_name') or '?'}"
                         f" · last tried {entry['ts'][:10]}"
                         f" · {entry.get('result') or 'not attempted'}"
                         f" · {entry.get('messages_at_time', '?')} messages at the time")
            if entry.get("url"):
                lines.append(f"  - `{entry['url']}`")
        lines.append("")
    return "\n".join(lines)


def cmd_pending(args, cfg):
    pending = pending_by_sender(load_journal())
    _gmail.DATA_DIR.mkdir(parents=True, exist_ok=True)
    PENDING_NOTE.write_text(render_note(pending), encoding="utf-8")

    print(f"gmail unsub-pending: {len(pending)} sender(s) still not unsubscribed")
    for sender, entry in sorted(pending.items()):
        kind = classify(entry)
        print(f"  {kind:<12} {sender:<42} {entry.get('result') or 'not attempted'}")
    for kind in sorted({classify(e) for e in pending.values()}):
        print()
        print(f"  {kind}: {NEXT_STEPS[kind]}")
    print()
    print(f"  note written to {PENDING_NOTE}")
    return 0


def main(argv=None):
    cfg = _gmail.load_config()
    subscriptions.apply_config(cfg)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",
                        choices=["unsubscribe", "unsub-check", "unsub-pending"])
    parser.add_argument("--from", dest="senders", action="append", default=[],
                        help="sender address (repeatable)")
    parser.add_argument("--account")
    parser.add_argument("--yes", action="store_true", help="actually send the POSTs")
    parser.add_argument("--force", action="store_true",
                        help="allow account/security-shaped addresses and bare domains")
    args = parser.parse_args(argv)

    if args.command == "unsubscribe":
        if not args.senders:
            raise SystemExit("gmail: unsubscribe needs at least one --from")
        return cmd_unsubscribe(args, cfg)
    if args.command == "unsub-pending":
        return cmd_pending(args, cfg)      # journal-only: no mailbox connection
    return cmd_check(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
