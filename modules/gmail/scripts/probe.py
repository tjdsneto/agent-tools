"""Phase 0 feasibility probe: `gmail probe [--account personal]`.

Answers the one question that gates this whole capability — does IMAP + an app
password actually give us search AND labels on this account? Read-only: the
mailbox is opened with readonly=True, so nothing can be modified even by a bug.

Deliberately prints NO message content: counts, label names and flags only. This
output lands in a Claude transcript, and the mail is private.
"""
import argparse
import sys

import _gmail


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", help="which account (default: the only one)")
    args = parser.parse_args(argv)

    cfg = _gmail.load_config()
    name, account = _gmail.resolve_account(cfg, args.account)
    print(f"gmail probe: {name} <{account['email']}>")

    checks = []
    conn = _gmail.connect(cfg, account)
    print("  [ok]   IMAP login succeeded (app password accepted)")
    checks.append(True)

    try:
        # 1. Does the account expose the folders we expect?
        typ, boxes = conn.list()
        names = [b.decode("utf-8", "replace") for b in (boxes or []) if b]
        has_all_mail = any("All Mail" in n for n in names)
        print(f"  [{'ok' if typ == 'OK' else 'FAIL'}]   LIST returned {len(names)} mailboxes"
              f" ({'found' if has_all_mail else 'no'} [Gmail]/All Mail)")
        checks.append(typ == "OK")

        # 2. X-GM-RAW — the whole point. Gmail query syntax over IMAP.
        uids = _gmail.gmail_search(conn, "in:inbox newer_than:30d", readonly=True)
        print(f"  [ok]   X-GM-RAW search works — {len(uids)} inbox threads in the last 30d")
        checks.append(True)

        # 3. X-GM-LABELS — needed for both reading and (later) archiving.
        if uids:
            typ, data = conn.uid("FETCH", uids[-1], "(X-GM-LABELS FLAGS)")
            raw = b" ".join(part for part in data if isinstance(part, bytes)) if data else b""
            labels = _gmail.parse_labels(raw)
            ok = typ == "OK"
            print(f"  [{'ok' if ok else 'FAIL'}]   X-GM-LABELS readable — newest thread carries: "
                  f"{', '.join(labels) if labels else '(none)'}")
            checks.append(ok)
        else:
            print("  [skip] X-GM-LABELS — no threads in range to inspect")

        # 4. Are the Apps Script rule labels present? Tells us whether the two
        #    halves of the Gmail capability are looking at the same taxonomy.
        for label in ("Auto-Archive-1d", "Auto-Archive-1w", "Auto-Archive-1m",
                      "Don't-Auto-Archive"):
            found = _gmail.gmail_search(conn, f"label:{label}", mailbox="INBOX", readonly=True)
            state = f"{len(found)} in inbox" if found else "absent or empty"
            print(f"  [info] label {label!r}: {state}")
    finally:
        _gmail.close(conn)

    ok = all(checks)
    print()
    print("PROBE PASSED — IMAP route is viable; proceed to `gmail review`." if ok
          else "PROBE FAILED — see the [FAIL] lines above.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
