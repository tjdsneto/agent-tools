"""Shared plumbing for the gcal scripts: the home folder, config, credentials,
API client, event normalization, snapshots, and the mutation audit log.

Home folder: every config and data file lives in $AGT_GCAL_HOME, default
${XDG_CONFIG_HOME:-~/.config}/agent-tools/gcal. Inside it: `config.toml`,
`.cache/` (access tokens) and `data/` (snapshots, mutation log). The code never
writes next to itself.

Secrets policy: refresh tokens and the OAuth client live in 1Password and are
read at runtime via `op read`. Only the short-lived access token is cached on
disk (0600). Never print a secret. In a non-interactive shell `op` may prompt
for approval on every call; a caching wrapper on PATH named `op` (such as opc)
keeps cron and agent shells promptless.
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tomllib

HOME_ENV = "AGT_GCAL_HOME"


def home_dir(env=None):
    """The folder holding config.toml, .cache/ and data/: $AGT_GCAL_HOME, else
    ${XDG_CONFIG_HOME:-~/.config}/agent-tools/gcal."""
    env = os.environ if env is None else env
    explicit = env.get(HOME_ENV)
    if explicit:
        return pathlib.Path(explicit).expanduser()
    base = env.get("XDG_CONFIG_HOME") or str(pathlib.Path.home() / ".config")
    return pathlib.Path(base).expanduser() / "agent-tools" / "gcal"


HOME = home_dir()
CONFIG_PATH = HOME / "config.toml"
CACHE_DIR = HOME / ".cache"
DATA_DIR = HOME / "data"
MUTATIONS_LOG = DATA_DIR / "mutations.log"

SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]
TOKEN_URI = "https://oauth2.googleapis.com/token"
# Refresh the access token this many seconds before its stated expiry.
EXPIRY_SLACK = 120


def load_config(path=None):
    path = pathlib.Path(path or CONFIG_PATH)
    try:
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except FileNotFoundError:
        raise SystemExit(
            f"gcal: no config at {path} (set {HOME_ENV} to the folder holding config.toml)"
        ) from None
    if not cfg.get("accounts"):
        raise SystemExit(f"gcal: no [accounts.*] configured in {path}")
    return cfg


def resolve_accounts(cfg, selector):
    """Return {name: account_cfg} for 'all', one name, or comma-separated names."""
    accounts = cfg["accounts"]
    if selector in (None, "", "all"):
        return dict(accounts)
    picked = {}
    for name in selector.split(","):
        name = name.strip()
        if name not in accounts:
            raise SystemExit(
                f"gcal: unknown account '{name}' (have: {', '.join(accounts)})"
            )
        picked[name] = accounts[name]
    return picked


def op_read(ref, account=None):
    """Resolve an op:// reference. Returns the secret — callers must never print it."""
    cmd = ["op", "read", ref]
    if account:
        cmd += ["--account", account]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(
            f"gcal: failed to read {ref} from 1Password "
            f"(is the item created? did `gcal auth` run?): {proc.stderr.strip()}"
        )
    return proc.stdout.strip()


# ---------------------------------------------------------------- credentials

def client_refs(account_cfg, secrets):
    """op:// refs for the OAuth client this account should authenticate with.

    One client per *Google account*, not per tool: an account slot may override
    the shared [secrets] client. A Workspace account often has to: a Workspace
    that refuses external OAuth apps needs a client registered inside its own
    organization, with an Internal consent screen.

    Both halves must be overridden together: an id from one client paired with
    the secret of another authenticates as neither, and Google answers with an
    opaque `invalid_client` that says nothing about the real cause.
    """
    has_id = "client_id" in account_cfg
    has_secret = "client_secret" in account_cfg
    if has_id != has_secret:
        missing = "client_secret" if has_id else "client_id"
        raise SystemExit(
            f"gcal: account override is missing '{missing}' — set both "
            "'client_id' and 'client_secret' on the account, or neither "
            "(to inherit the shared [secrets] client)."
        )
    if has_id:
        return account_cfg["client_id"], account_cfg["client_secret"]
    return secrets["client_id"], secrets["client_secret"]


def op_account_for(account_cfg, secrets):
    """Which 1Password *account* holds this slot's secrets.

    Defaults to the pinned [secrets].account; a slot can override it so a
    work-owned client secret can live in the work 1Password account rather than
    the personal one.
    """
    return account_cfg.get("op_account") or secrets.get("account")


def vault_for(account_cfg, secrets):
    """Which 1Password *vault* `gcal auth` writes this slot's token into.

    Travels with op_account: a slot pointed at the work 1Password account also
    needs a vault that exists there ("Private" is personal-only).
    """
    return account_cfg.get("vault") or secrets.get("vault", "Private")


def _cache_path(account_name):
    return CACHE_DIR / f"{account_name}-access.json"


def _read_cache(account_name, now=None):
    """Return a still-valid cached access token, else None."""
    path = _cache_path(account_name)
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        expiry = datetime.datetime.fromisoformat(blob["expiry"])
    except (KeyError, ValueError):
        return None
    if expiry - datetime.timedelta(seconds=EXPIRY_SLACK) <= now:
        return None
    return blob.get("token") or None


def _write_cache(account_name, token, expiry):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(account_name)
    payload = json.dumps({"token": token, "expiry": expiry.isoformat()})
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)


def get_credentials(account_name, account_cfg, secrets):
    """Credentials for one account: disk-cached access token, else refresh
    from the 1Password-held refresh token and re-cache."""
    from google.oauth2.credentials import Credentials

    cached = _read_cache(account_name)
    if cached:
        return Credentials(token=cached, scopes=SCOPES)

    op_account = op_account_for(account_cfg, secrets)
    client_id_ref, client_secret_ref = client_refs(account_cfg, secrets)
    creds = Credentials(
        token=None,
        refresh_token=op_read(account_cfg["refresh_token"], op_account),
        token_uri=TOKEN_URI,
        client_id=op_read(client_id_ref, op_account),
        client_secret=op_read(client_secret_ref, op_account),
        scopes=SCOPES,
    )
    from google.auth.transport.requests import Request

    creds.refresh(Request())
    expiry = creds.expiry
    if expiry and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=datetime.timezone.utc)
    _write_cache(account_name, creds.token, expiry)
    return creds


def build_service(creds):
    from googleapiclient.discovery import build

    return build("calendar", "v3", credentials=creds, cache_discovery=False)


# ------------------------------------------------------------------ calendars

def list_calendars(service):
    """All calendarList entries the account can see."""
    items, token = [], None
    while True:
        resp = service.calendarList().list(pageToken=token).execute()
        items.extend(resp.get("items", []))
        token = resp.get("nextPageToken")
        if not token:
            return items


def unmuted(calendars, mute):
    """Filter calendarList entries against the config mute list (id or summary)."""
    mute = set(mute or [])
    return [
        c for c in calendars
        if c["id"] not in mute and c.get("summary", "") not in mute
    ]


# --------------------------------------------------------------------- events

def fetch_events(service, calendars, time_min, time_max):
    """Batched events.list across calendars; recurring events expanded
    server-side. Returns {calendar_id: [raw_event, ...]}."""
    results = {}
    errors = []

    def make_callback(cal_id):
        def cb(request_id, response, exception):
            if exception is not None:
                errors.append((cal_id, exception))
            else:
                results.setdefault(cal_id, []).extend(response.get("items", []))
                token = response.get("nextPageToken")
                if token:
                    results.setdefault("_pending", []).append((cal_id, token))
        return cb

    def list_request(cal_id, page_token=None):
        return service.events().list(
            calendarId=cal_id,
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            orderBy="startTime",
            maxResults=250,
            pageToken=page_token,
        )

    batch = service.new_batch_http_request()
    for cal in calendars:
        batch.add(list_request(cal["id"]), callback=make_callback(cal["id"]))
    batch.execute()

    # Rare: follow-up pages, sequentially.
    pending = results.pop("_pending", [])
    while pending:
        cal_id, token = pending.pop()
        resp = list_request(cal_id, token).execute()
        results.setdefault(cal_id, []).extend(resp.get("items", []))
        token = resp.get("nextPageToken")
        if token:
            pending.append((cal_id, token))

    for cal_id, exc in errors:
        print(f"gcal: warning: calendar {cal_id}: {exc}", file=sys.stderr)
    return results


def normalize_event(account_name, calendar_summary, raw):
    """Flatten a raw API event into the gcal event model."""
    start = raw.get("start", {})
    end = raw.get("end", {})
    all_day = "date" in start
    rsvp = None
    for attendee in raw.get("attendees", []):
        if attendee.get("self"):
            rsvp = attendee.get("responseStatus")
            break
    meet_url = raw.get("hangoutLink")
    if not meet_url:
        for ep in raw.get("conferenceData", {}).get("entryPoints", []):
            if ep.get("entryPointType") == "video":
                meet_url = ep.get("uri")
                break
    organizer = raw.get("organizer", {})
    return {
        "account": account_name,
        "calendar": calendar_summary,
        "id": raw.get("id"),
        "title": raw.get("summary", "(no title)"),
        "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"),
        "all_day": all_day,
        "status": raw.get("status"),
        "rsvp": rsvp,
        "meet_url": meet_url,
        "organizer": organizer.get("displayName") or organizer.get("email"),
    }


def event_sort_key(event):
    """Chronological key; all-day events sort before timed ones on their day."""
    start = event["start"] or ""
    day = start[:10]
    return (day, not event["all_day"], start)


def merge_events(per_account_events):
    """Flatten {account: [event]} into one chronologically sorted list."""
    merged = [e for events in per_account_events.values() for e in events]
    merged.sort(key=event_sort_key)
    return merged


# ------------------------------------------------------------------ rendering

def render_agenda(events, tz=None):
    """Plain-text agenda grouped by day."""
    if not events:
        return "No events in this window."
    lines = []
    current_day = None
    for event in events:
        day = (event["start"] or "")[:10]
        if day != current_day:
            if current_day is not None:
                lines.append("")
            try:
                label = datetime.date.fromisoformat(day).strftime("%a %d %b %Y")
            except ValueError:
                label = day
            lines.append(label)
            current_day = day
        lines.append("  " + render_event_line(event))
    return "\n".join(lines)


def render_event_line(event):
    if event["all_day"]:
        when = "all day     "
    else:
        when = f"{_hhmm(event['start'])}–{_hhmm(event['end'])}"
    parts = [f"{when}  [{event['account']}] {event['title']}"]
    if event["rsvp"] and event["rsvp"] != "accepted":
        parts.append(f"({event['rsvp']})")
    if event["meet_url"]:
        parts.append(event["meet_url"])
    return " ".join(parts)


def _hhmm(iso):
    try:
        return datetime.datetime.fromisoformat(iso).strftime("%H:%M")
    except (TypeError, ValueError):
        return "??:??"


# ---------------------------------------------------------- snapshots & audit

def write_snapshot(account_name, events, now=None):
    now = now or datetime.datetime.now()
    out_dir = DATA_DIR / account_name
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"snapshot-{now.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(
        json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return path


def log_mutation(account_name, action, detail, executed):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "account": account_name,
        "action": action,
        "detail": detail,
        "executed": executed,
    }
    with open(MUTATIONS_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ----------------------------------------------------------------- time utils

def local_tz(cfg):
    name = (cfg.get("defaults", {}) or {}).get("timezone") or ""
    if name:
        import zoneinfo

        return zoneinfo.ZoneInfo(name)
    return datetime.datetime.now().astimezone().tzinfo


def window(cfg, days=None, start=None, end=None, now=None):
    """RFC3339 (time_min, time_max) for the agenda window."""
    tz = local_tz(cfg)
    now = now or datetime.datetime.now(tz)
    if start:
        t0 = datetime.datetime.fromisoformat(start)
        t0 = t0 if t0.tzinfo else t0.replace(tzinfo=tz)
    else:
        t0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if end:
        t1 = datetime.datetime.fromisoformat(end)
        t1 = t1 if t1.tzinfo else t1.replace(tzinfo=tz)
    else:
        span = days if days is not None else cfg["defaults"].get("days", 7)
        t1 = t0 + datetime.timedelta(days=span)
    return t0.isoformat(), t1.isoformat()
