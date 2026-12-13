"""One-time interactive OAuth consent for one account: `gcal auth <account>`.

Run this in YOUR terminal (it opens a browser and needs 1Password approval).
The refresh token is piped into 1Password over stdin — it never touches disk
or a process argument list.
"""
import argparse
import json
import subprocess
import sys

import _gcal


def check_identity(expected_email, primary_id):
    """The identity guard: the authorized account must be the configured one.
    With both accounts signed into the browser, authorizing the wrong one is
    the easy mistake — mismatch means discard the token and abort."""
    return (primary_id or "").strip().lower() == expected_email.strip().lower()


def store_refresh_token(vault, item_title, refresh_token, account=None):
    """Create or update the 1Password item, passing the secret via stdin only."""
    acct = ["--account", account] if account else []
    probe = subprocess.run(
        ["op", "item", "get", item_title, "--vault", vault, "--format", "json", *acct],
        capture_output=True, text=True,
    )
    if probe.returncode == 0:
        item = json.loads(probe.stdout)
        for field in item.get("fields", []):
            if field.get("label") == "refresh_token":
                field["value"] = refresh_token
                break
        else:
            item.setdefault("fields", []).append({
                "id": "refresh_token", "label": "refresh_token",
                "type": "CONCEALED", "value": refresh_token,
            })
        cmd = ["op", "item", "edit", item_title, "--vault", vault, *acct]
        payload = json.dumps(item)
    else:
        payload = json.dumps({
            "title": item_title,
            "category": "API_CREDENTIAL",
            "vault": {"name": vault},
            "fields": [{
                "id": "refresh_token", "label": "refresh_token",
                "type": "CONCEALED", "value": refresh_token,
            }],
        })
        cmd = ["op", "item", "create", "--vault", vault, *acct]
    proc = subprocess.run(cmd, input=payload, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"gcal auth: 1Password write failed: {proc.stderr.strip()}")


def item_title_from_ref(ref):
    # op://<vault>/<item>/<field>
    return ref.split("/", 4)[3]


def main(argv=None):
    cfg = _gcal.load_config()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account", choices=sorted(cfg["accounts"]),
                        help="which account to authorize (one at a time)")
    args = parser.parse_args(argv)
    accounts = _gcal.resolve_accounts(cfg, args.account)
    name, account = next(iter(accounts.items()))
    secrets = cfg["secrets"]

    from google_auth_oauthlib.flow import InstalledAppFlow

    op_account = _gcal.op_account_for(account, secrets)
    client_id_ref, client_secret_ref = _gcal.client_refs(account, secrets)
    client_config = {
        "installed": {
            "client_id": _gcal.op_read(client_id_ref, op_account),
            "client_secret": _gcal.op_read(client_secret_ref, op_account),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": _gcal.TOKEN_URI,
            "redirect_uris": ["http://localhost"],
        }
    }
    flow = InstalledAppFlow.from_client_config(client_config, _gcal.SCOPES)
    print(f"gcal auth: authorize **{account['email']}** in the browser window…")
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

    if not creds.refresh_token:
        raise SystemExit("gcal auth: Google returned no refresh token — retry.")

    service = _gcal.build_service(creds)
    primary = service.calendarList().get(calendarId="primary").execute()
    if not check_identity(account["email"], primary.get("id")):
        raise SystemExit(
            f"gcal auth: ABORTED — you authorized '{primary.get('id')}' but the "
            f"'{name}' slot is configured for '{account['email']}'. Token discarded; "
            f"re-run and pick the right Google account."
        )

    vault = _gcal.vault_for(account, secrets)
    store_refresh_token(vault, item_title_from_ref(account["refresh_token"]),
                        creds.refresh_token, account=op_account)
    # Invalidate any stale access-token cache for this slot.
    _gcal._cache_path(name).unlink(missing_ok=True)
    print(f"gcal auth: done — refresh token for '{name}' stored in 1Password ({vault}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
