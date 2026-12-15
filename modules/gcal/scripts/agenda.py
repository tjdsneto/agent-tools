"""Merged multi-account agenda: `gcal agenda [--days N | --from A --to B]`.

Prints a chronological agenda across every unmuted calendar in every configured
account, and writes a JSON snapshot per account under data/<account>/ in the
home folder.
"""
import argparse
import json
import sys

import _gcal


def collect(cfg, accounts, time_min, time_max):
    """{account_name: [normalized event, ...]} across unmuted calendars."""
    per_account = {}
    for name, account in accounts.items():
        try:
            creds = _gcal.get_credentials(name, account, cfg["secrets"])
        except SystemExit as exc:
            # One account being unauthorized (e.g. work consent still blocked by
            # the Workspace admin) must not take down the whole agenda.
            print(f"gcal: warning: skipping '{name}': {exc}", file=sys.stderr)
            continue
        service = _gcal.build_service(creds)
        per_account[name] = []
        calendars = _gcal.unmuted(
            _gcal.list_calendars(service), account.get("mute")
        )
        raw_by_cal = _gcal.fetch_events(service, calendars, time_min, time_max)
        summaries = {c["id"]: c.get("summary", c["id"]) for c in calendars}
        events = [
            _gcal.normalize_event(name, summaries.get(cal_id, cal_id), raw)
            for cal_id, raws in raw_by_cal.items()
            for raw in raws
            if raw.get("status") != "cancelled"
        ]
        per_account[name] = events
    return per_account


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="all", help="account name, comma-separated names, or all")
    parser.add_argument("--days", type=int, help="window size from today (default: config)")
    parser.add_argument("--from", dest="start", help="window start (ISO date/datetime)")
    parser.add_argument("--to", dest="end", help="window end (ISO date/datetime)")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument("--no-snapshot", action="store_true", help="skip writing data/ snapshots")
    args = parser.parse_args(argv)

    cfg = _gcal.load_config()
    accounts = _gcal.resolve_accounts(cfg, args.account)
    time_min, time_max = _gcal.window(cfg, days=args.days, start=args.start, end=args.end)

    per_account = collect(cfg, accounts, time_min, time_max)
    if not args.no_snapshot:
        for name, events in per_account.items():
            _gcal.write_snapshot(name, events)

    merged = _gcal.merge_events(per_account)
    if args.json:
        print(json.dumps(merged, indent=2, ensure_ascii=False))
    else:
        print(f"Agenda {time_min[:10]} → {time_max[:10]} "
              f"({', '.join(accounts)}) — {len(merged)} events\n")
        print(_gcal.render_agenda(merged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
