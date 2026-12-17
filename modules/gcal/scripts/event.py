"""Calendar write operations: `gcal event <create|rsvp|move|delete> …`.

Propose → decide → execute: every subcommand is a dry-run by default and only
touches the calendar with --yes. Every call (proposed or executed) is appended
to data/mutations.log.
"""
import argparse
import datetime
import json
import sys

import _gcal


def build_body(args, tz):
    """Event resource for create/move from CLI args."""
    body = {}
    if getattr(args, "title", None):
        body["summary"] = args.title
    if getattr(args, "description", None):
        body["description"] = args.description
    if getattr(args, "attendees", None):
        body["attendees"] = [{"email": e.strip()} for e in args.attendees.split(",")]
    if getattr(args, "all_day", False):
        body["start"] = {"date": args.start}
        body["end"] = {"date": args.end or args.start}
    elif getattr(args, "start", None):
        body["start"] = {"dateTime": _iso(args.start, tz)}
        body["end"] = {"dateTime": _iso(args.end, tz)}
    return body


def _iso(value, tz):
    if not value:
        raise SystemExit("gcal event: timed events need both --start and --end")
    dt = datetime.datetime.fromisoformat(value)
    return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).isoformat()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    def common(p, needs_event=False):
        p.add_argument("--account", required=True, help="one account name")
        p.add_argument("--calendar", default="primary", help="calendar ID (default: primary)")
        p.add_argument("--yes", action="store_true", help="actually execute (default: dry-run)")
        if needs_event:
            p.add_argument("--event-id", required=True)

    p = sub.add_parser("create", help="create an event")
    common(p)
    p.add_argument("--title", required=True)
    p.add_argument("--start", required=True, help="ISO datetime, or date with --all-day")
    p.add_argument("--end", help="ISO datetime/date (all-day defaults to --start)")
    p.add_argument("--all-day", action="store_true")
    p.add_argument("--description")
    p.add_argument("--attendees", help="comma-separated emails")

    p = sub.add_parser("rsvp", help="respond to an invitation")
    common(p, needs_event=True)
    p.add_argument("--response", required=True,
                   choices=["accepted", "declined", "tentative"])

    p = sub.add_parser("move", help="reschedule an event")
    common(p, needs_event=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--all-day", action="store_true")

    p = sub.add_parser("delete", help="delete an event")
    common(p, needs_event=True)

    args = parser.parse_args(argv)
    cfg = _gcal.load_config()
    accounts = _gcal.resolve_accounts(cfg, args.account)
    if len(accounts) != 1 or args.account == "all":
        raise SystemExit("gcal event: pick exactly one --account")
    name, account = next(iter(accounts.items()))
    tz = _gcal.local_tz(cfg)

    detail = {k: v for k, v in vars(args).items()
              if k not in ("yes",) and v is not None}
    _gcal.log_mutation(name, args.action, detail, executed=args.yes)

    if not args.yes:
        print(f"DRY-RUN (add --yes to execute): {args.action} on "
              f"[{name}] calendar '{args.calendar}'")
        print(json.dumps(detail, indent=2, ensure_ascii=False))
        return 0

    creds = _gcal.get_credentials(name, account, cfg["secrets"])
    service = _gcal.build_service(creds)
    events = service.events()

    if args.action == "create":
        created = events.insert(
            calendarId=args.calendar, body=build_body(args, tz)
        ).execute()
        print(f"created: {created.get('id')}  {created.get('htmlLink', '')}")
    elif args.action == "rsvp":
        current = events.get(calendarId=args.calendar, eventId=args.event_id).execute()
        me = account["email"].lower()
        for attendee in current.get("attendees", []):
            if attendee.get("self") or attendee.get("email", "").lower() == me:
                attendee["responseStatus"] = args.response
                break
        else:
            raise SystemExit("gcal event: you are not an attendee of that event")
        events.patch(
            calendarId=args.calendar, eventId=args.event_id,
            body={"attendees": current["attendees"]},
        ).execute()
        print(f"rsvp: {args.response}")
    elif args.action == "move":
        events.patch(
            calendarId=args.calendar, eventId=args.event_id,
            body=build_body(args, tz),
        ).execute()
        print("moved")
    elif args.action == "delete":
        events.delete(calendarId=args.calendar, eventId=args.event_id).execute()
        print("deleted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
