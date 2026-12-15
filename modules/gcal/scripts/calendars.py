"""List every calendar each account can see: `gcal calendars [--account NAME]`.

Use the output to populate the `mute` lists in config.toml.
"""
import argparse
import sys

import _gcal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="all", help="account name, comma-separated names, or all")
    args = parser.parse_args(argv)

    cfg = _gcal.load_config()
    for name, account in _gcal.resolve_accounts(cfg, args.account).items():
        creds = _gcal.get_credentials(name, account, cfg["secrets"])
        calendars = _gcal.list_calendars(_gcal.build_service(creds))
        mute = set(account.get("mute", []))
        print(f"\n[{name}] {account['email']} — {len(calendars)} calendars")
        for cal in sorted(calendars, key=lambda c: c.get("summary", "")):
            muted = "  (muted)" if cal["id"] in mute or cal.get("summary") in mute else ""
            primary = "  *primary*" if cal.get("primary") else ""
            print(f"  {cal.get('summary', '?')}{primary}{muted}")
            print(f"    id: {cal['id']}  role: {cal.get('accessRole')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
