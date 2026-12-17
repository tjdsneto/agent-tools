"""Subscription inventory: `gmail subscriptions [--limit 10] [--all] [--json]`.

Ranks bulk senders by **unread volume** — mail you have never opened is the
highest-value thing to leave — and hides senders already dealt with, so repeated
runs walk down the list instead of re-offering the same names.

Detection is the `List-Unsubscribe` header, not sender heuristics: bulk senders are
required to set it, so it separates "mailing list" from "a human wrote to me" with
almost no false positives. One notable exception, called out in the output:
`notifications@github.com` sets it per-thread yet is not a newsletter.

"Already dealt with" is derived, never hand-maintained:
  - every sender in `data/unsubscribes.json` (unsubscribed, or manual-pending)
  - every sender in the Apps Script's `SENDER_RULES` (kept, but auto-archived),
    read from `apps-script/auto-archive-emails/Code.gs` in the home folder when
    that file exists
  - every domain in `[subscriptions].not_a_subscription_domains` in config.toml
"""
import argparse
import email
import json
import pathlib
import re
import sys

import _gmail
import review

HEADER_ITEMS = ("(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS "
                "(FROM LIST-UNSUBSCRIBE LIST-UNSUBSCRIBE-POST LIST-ID)])")
BATCH = 250
APPS_SCRIPT = (_gmail.HOME / "apps-script" / "auto-archive-emails" / "Code.gs")
JOURNAL = _gmail.DATA_DIR / "unsubscribes.json"
# Sets List-Unsubscribe per thread but is a notification stream, not a list.
NOT_A_NEWSLETTER = {"notifications@github.com"}

# Not subscriptions at all — hidden outright, even with --all. The case this was
# built for: a product the person builds sends them its own test mail, which
# carries List-Unsubscribe yet is the one "subscription" they actually read.
# Unsubscribing would break their dev workflow. Filled from config.toml
# `[subscriptions].not_a_subscription_domains` by apply_config(); empty by default.
NOT_A_SUBSCRIPTION_DOMAINS = set()


def apply_config(cfg):
    """Load the per-person sender exclusions from config.toml."""
    domains = (cfg.get("subscriptions") or {}).get("not_a_subscription_domains") or []
    NOT_A_SUBSCRIPTION_DOMAINS.clear()
    NOT_A_SUBSCRIPTION_DOMAINS.update(d.lower().strip(".") for d in domains)

# Local-part hints that an address carries account, security or billing mail
# rather than marketing. Publisher grouping is right for *reviewing* but wrong as
# a unit of *action*: google.com bundles nine addresses including no-reply@google.com
# (sign-in and security alerts), and Facebook's group pulled in
# security@facebookmail.com. Unsubscribing a whole publisher would take those out.
RISKY_LOCAL_HINTS = ("security", "account", "alert", "verify", "verification",
                     "billing", "invoice", "statement", "receipt", "password",
                     "login", "signin", "auth", "help", "support")
# Bare-domain senders that are known to carry sign-in/security notices despite an
# innocuous local part.
RISKY_ADDRESSES = {"no-reply@google.com", "noreply@google.com"}


def risky_address(addr):
    low = addr.lower()
    local = low.split("@", 1)[0]
    return low in RISKY_ADDRESSES or any(h in local for h in RISKY_LOCAL_HINTS)


def handled_senders():
    """(exact addresses, domains) already unsubscribed or covered by a rule.

    SENDER_RULES holds both shapes — `no-reply@google.com` and bare
    `carrier.example.com.br` — because some publishers are ruled domain-wide.
    Matching only exact addresses made every domain-ruled publisher reappear in
    this list round after round, after being dealt with.
    """
    exact, domains = set(), set()
    try:
        journal = json.loads(JOURNAL.read_text(encoding="utf-8"))
        for entry in journal.get("entries", []):
            sender = entry["sender"].lower()
            # A journal entry can be a whole domain: unsubscribing accepts
            # `from:newsletter.example` just as happily as one address, and recording
            # that as an exact address would fail to hide the real senders under it.
            (exact if "@" in sender else domains).add(sender)
    except (FileNotFoundError, ValueError):
        pass
    try:
        # Parsing the script beats a second copy of the list going stale.
        source = APPS_SCRIPT.read_text(encoding="utf-8")
        for match in re.findall(r'from:\s*"([^"]+)"', source):
            (exact if "@" in match else domains).add(match.lower())
    except FileNotFoundError:
        pass
    return exact, domains


def rule_senders():
    """(exact, domains) from the Apps Script SENDER_RULES only — the senders
    deliberately KEPT.

    Distinct from handled_senders(), which also folds in the unsubscribe journal.
    For a sneak-back audit the journal must NOT be an exclusion: every
    unsubscribed sender is in it, so using handled_senders() there silently
    excluded every sender the audit exists to catch, and reported 0 resumptions
    where there were 11.
    """
    exact, domains = set(), set()
    try:
        source = APPS_SCRIPT.read_text(encoding="utf-8")
        for match in re.findall(r'from:\s*"([^"]+)"', source):
            (exact if "@" in match else domains).add(match.lower())
    except FileNotFoundError:
        pass
    return exact, domains


def is_handled(addr, exact, domains):
    low = addr.lower()
    if low in exact:
        return True
    domain = low.rsplit("@", 1)[-1]
    if any(domain == d or domain.endswith("." + d)
           for d in NOT_A_SUBSCRIPTION_DOMAINS):
        return True
    return any(domain == d or domain.endswith("." + d) for d in domains)


# Second-level suffixes that are not the registrable name: `carrier.com.br`
# needs three labels, `tool.ai` only two.
MULTI_LABEL_SUFFIXES = {"com", "net", "org", "gov", "edu", "co"}


def registrable_domain(addr):
    """The bit of the domain that identifies the publisher.

    `inside@tool.ai` and `founder@tool.ai` are one publisher; so are
    `news@carrier.com.br` and `news@email.carrier.com.br`, and a gym chain's ten
    sending addresses. Reviewing per sending address made one publisher occupy
    several slots in every list of ten.
    """
    domain = addr.rsplit("@", 1)[-1].lower().strip(".")
    labels = domain.split(".")
    if len(labels) <= 2:
        return domain
    if len(labels[-1]) == 2 and labels[-2] in MULTI_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def normalized_name(name):
    return " ".join((name or "").lower().split())


def group_by_publisher(subs):
    """{publisher_key: merged entry with an `addresses` list}.

    Domain groups first, then merge groups that share an identical display name —
    that catches a publication moving platform, e.g. one design newsletter
    appearing both from its own domain and from a newsletter-platform address.
    """
    groups = {}
    for addr, v in subs.items():
        groups.setdefault(registrable_domain(addr), []).append((addr, v))

    by_name = {}
    for key in list(groups):
        for _, v in groups[key]:
            name = normalized_name(v.get("from_name"))
            if not name:
                continue
            target = by_name.setdefault(name, key)
            if target != key and key in groups and target in groups:
                groups[target].extend(groups.pop(key))
                break

    merged = {}
    for key, members in groups.items():
        entry = {
            "addresses": sorted(a for a, _ in members),
            "from_name": next((v.get("from_name") for _, v in members if v.get("from_name")), ""),
            "messages": sum(v["messages"] for _, v in members),
            "unread": sum(v["unread"] for _, v in members),
            "oldest_days": max(v["oldest_days"] for _, v in members),
            "newest_days": min((v["newest_days"] for _, v in members
                               if v["newest_days"] is not None), default=None),
            "one_click": any(v["one_click"] for _, v in members),
            "http": any(v["http"] for _, v in members),
            "mailto": any(v["mailto"] for _, v in members),
        }
        merged[key] = entry
    return merged


def scan(conn, query):
    subs = {}
    uids = _gmail.gmail_search(conn, query, readonly=True)
    for start in range(0, len(uids), BATCH):
        typ, data = conn.uid("FETCH", b",".join(uids[start:start + BATCH]), HEADER_ITEMS)
        if typ != "OK":
            raise SystemExit(f"gmail: FETCH failed: {data}")
        for item in data or []:
            if not (isinstance(item, tuple) and len(item) >= 2):
                continue
            meta, literal = item[0], item[1]
            headers = email.message_from_bytes(literal)
            unsub = headers.get("List-Unsubscribe")
            if not unsub:
                continue
            _, addr = review.parse_sender(headers.get("From", ""))
            date = review.INTERNALDATE_RE.search(meta)
            age = review.age_days(date.group("date").decode()) if date else None
            flags = review.FLAGS_RE.search(meta)
            unread = "\\Seen" not in (flags.group("flags").decode().split() if flags else [])
            name, _ = review.parse_sender(headers.get("From", ""))
            entry = subs.setdefault(addr, {
                "from_name": name, "messages": 0, "unread": 0,
                "oldest_days": 0, "newest_days": None,
                "one_click": False, "http": False, "mailto": False,
                "list_id": (headers.get("List-Id") or "").strip(),
            })
            entry["messages"] += 1
            entry["unread"] += unread
            entry["from_name"] = entry["from_name"] or name
            if age is not None:
                entry["oldest_days"] = max(entry["oldest_days"], age)
                entry["newest_days"] = (age if entry["newest_days"] is None
                                        else min(entry["newest_days"], age))
            post = (headers.get("List-Unsubscribe-Post") or "").lower()
            entry["one_click"] |= "one-click" in post
            entry["http"] |= "http" in unsub.lower()
            entry["mailto"] |= "mailto" in unsub.lower()
    return len(uids), subs


def main(argv=None):
    cfg = _gmail.load_config()
    apply_config(cfg)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--query", default="in:inbox")
    parser.add_argument("--all", action="store_true",
                        help="include senders already unsubscribed or rule-covered")
    parser.add_argument("--by-address", action="store_true",
                        help="one row per sending address instead of per publisher")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    name, account = _gmail.resolve_account(cfg, args.account)
    conn = _gmail.connect(cfg, account)
    purposes = {}
    try:
        warning = _gmail.capped_warning(_gmail.mailbox_count(conn))
        scanned, subs = scan(conn, args.query)
        _ranked_keys = None

        handled = (set(), set()) if args.all else handled_senders()
        pending = {a: v for a, v in subs.items() if not is_handled(a, *handled)}
        grouped = pending if args.by_address else group_by_publisher(pending)
        ranked = sorted(grouped.items(),
                        key=lambda kv: (-kv[1]["unread"], -kv[1]["messages"]))
        # Classify only what we display — one extra search each.
        for key, v in ranked[:args.limit]:
            purposes[key] = _gmail.purpose_of(conn, v.get("addresses", [key]))
    finally:
        _gmail.close(conn)

    if warning:
        print(f"gmail: {warning}", file=sys.stderr)

    if args.as_json:
        json.dump({"account": name, "query": args.query, "scanned": scanned,
                   "subscriptions": dict(ranked)},
                  sys.stdout, indent=2, ensure_ascii=False)
        print()
        return 0

    hidden = len(subs) - len(pending)
    print(f"Subscriptions — {name} <{account['email']}>")
    print(f"  {scanned} messages scanned; {sum(v['messages'] for v in pending.values())} "
          f"bulk messages from {len(grouped)} "
          f"{'senders' if args.by_address else 'publishers'} "
          f"({len(pending)} sending addresses) still to review"
          + (f" ({hidden} already handled, hidden)" if hidden else ""))
    print()
    for i, (addr, v) in enumerate(ranked[:args.limit], 1):
        pct = round(100 * v["unread"] / v["messages"])
        how = ("1-click" if v["one_click"] else
               "http-manual" if v["http"] else "mailto-only")
        purpose, share = purposes.get(addr, ("unknown", 0.0))
        addresses = v.get("addresses", [addr])
        note = ("  <-- NOT a newsletter"
                if any(a in NOT_A_NEWSLETTER for a in addresses) else "")
        label = addr if len(addresses) == 1 else f"{addr}  ({len(addresses)} addresses)"
        print(f"{i:>2}. {label}{note}")
        if len(addresses) > 1:
            for a in addresses:
                print(f"      · {a}{'   [!] account/security-shaped' if risky_address(a) else ''}")
        print(f"    {v['messages']:>4} msgs | {v['unread']} unread ({pct}%) | "
              f"last {v['newest_days']}d ago | {how} | "
              f"{(v['from_name'] or '')[:30]}")
        verdict = {
            "marketing": "MARKETING — safe to unsubscribe",
            "unclear": ("UNCLEAR — Gmail files it under Updates; could be a content "
                        "newsletter (cut) or account mail (keep)"),
            "mixed": "MIXED — decide per address",
            "unknown": "unclassified",
        }[purpose]
        print(f"    {round(share*100)}% promotional -> {verdict}")
    if any(len(v.get("addresses", [])) > 1 for _, v in ranked[:args.limit]):
        print()
        print("  NOTE: multi-address publishers are grouped for REVIEW only — decide per")
        print("  address. Cutting a whole publisher can take out account/security mail")
        print("  (google.com bundles sign-in alerts; facebook's group includes security@).")
    remaining = len(ranked) - args.limit
    if remaining > 0:
        print()
        print(f"… {remaining} more senders to review "
              f"({sum(v['messages'] for _, v in ranked[args.limit:])} messages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
