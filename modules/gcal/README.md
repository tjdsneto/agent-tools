# gcal — multi-account Google Calendar CLI

Gives an agent, and anything outside an agent session (cron, headless briefings), visibility into several Google calendars at once: a personal account and a work account, say, merged into one agenda. Calendar connectors built into chat apps usually reach one account, and only inside a session.

**Skill:** [`skills/google/gcal`](../../skills/google/gcal/SKILL.md) — how an agent should use it.

`gcal`, `agt gcal` and `modules/gcal/bin/gcal` are the same command. It needs Python 3.11 or later (for `tomllib`; the pins were resolved on 3.14) and the Google client libraries in `requirements.txt`, installed into `modules/gcal/.venv`. `install.sh` builds that venv; `bin/gcal` also rebuilds it whenever the Google libraries stop importing, because a Homebrew Python upgrade leaves a venv's `python` symlink dangling and cron would otherwise fail cryptically.

## Usage

```sh
gcal agenda                          # merged 7-day agenda, every account
gcal agenda --days 30 --account work
gcal agenda --from 2026-09-01 --to 2026-09-05 --json
gcal calendars                       # list calendars → fill the mute lists in config.toml
gcal event create --account personal --title "Dentist" \
  --start 2026-08-11T14:00 --end 2026-08-11T15:00        # DRY RUN by default
gcal event rsvp --account work --event-id <id> --response accepted --yes
gcal auth <account>                  # one-time OAuth consent, in your own terminal
gcal test                            # the pytest suite
```

**Write safety:** every `gcal event` call is a dry run unless `--yes` is passed (propose → decide → execute), and every call, proposed or executed, is appended to `data/mutations.log`.

## Home folder

Every config and data file lives outside this repo, in `$AGT_GCAL_HOME`, default `${XDG_CONFIG_HOME:-~/.config}/agent-tools/gcal`:

| Path in the home | What |
|---|---|
| `config.toml` | accounts, 1Password references, mute lists (required) |
| `.cache/<account>-access.json` | the ~1h access token, 0600; disposable, delete freely |
| `data/<account>/snapshot-*.json` | one JSON snapshot per account per agenda run |
| `data/mutations.log` | one JSON line per `gcal event` call |

A missing home or `config.toml` fails with one line naming the path and `AGT_GCAL_HOME`. `.cache/` and `data/` are created on the first write. Keep the home out of any repo, or gitignore `.cache/` and `data/` in it.

### config.toml

```toml
[defaults]
days = 7          # agenda window when --days is not given
timezone = ""     # IANA name; empty = the system's local timezone

[secrets]
# Pin the 1Password account: plain `op` otherwise searches the CLI's default
# account, and two accounts can both have a "Private" vault.
account = "my.1password.com"
vault = "Private"
# The default OAuth client, inherited by any account that doesn't override it.
client_id = "op://<vault>/<item>/Client ID"
client_secret = "op://<vault>/<item>/Client Secret"

[accounts.personal]
email = "you@example.com"
refresh_token = "op://<vault>/<item>/refresh_token"
# Calendar ids (or exact summaries) to skip in the agenda. Fill via `gcal calendars`.
mute = []

[accounts.work]
email = "you@work.example"
# Optional overrides: another 1Password account and vault, and its own OAuth
# client. Set BOTH client_id and client_secret or neither.
op_account = "<work 1Password account>"
vault = "<work vault>"
client_id = "op://<vault>/<item>/Client ID"
client_secret = "op://<vault>/<item>/Client Secret"
refresh_token = "op://<vault>/<item>/refresh_token"
mute = []
```

The account names (`personal`, `work`) are yours to choose; `--account` takes them, comma-separated names, or `all`. `op://` references reject parentheses in item or field names.

## How it works

- Reads batch `events.list` across every unmuted calendar (`singleEvents=true` expands recurrences server-side), normalize to a flat event model, merge across accounts, sort (all-day first on its day), render.
- **OAuth client per account.** `[secrets]` holds the default client. A client is shareable across tools; a refresh token never is. Any `[accounts.*]` slot can override it with its own `client_id` + `client_secret`, both or neither, since a mixed pair fails as an opaque `invalid_client`. A slot can also point at another 1Password account and vault (`op_account`, `vault`); the vault travels with the account, because a personal "Private" vault does not exist in a work 1Password account.
- **Secrets.** The OAuth client and each account's refresh token live in 1Password, read at runtime through `op read`. Only the short-lived access token is cached on disk. In a non-interactive shell `op` can prompt on every call; a caching `op` wrapper on `PATH` keeps cron and agent runs promptless.
- One account failing to authorize (a Workspace admin still blocking the client, a missing 1Password item) does not take down the agenda: that account is skipped with a warning on stderr.

## One-time setup

1. **Create or pick a GCP project** with the Google Calendar API enabled.
2. **Audience:** if the OAuth consent screen's publishing status is *Testing*, publish it to *In production*. Non-negotiable: Testing-status refresh tokens expire every 7 days, which silently kills cron. An unverified production app works fine for personal use; it only shows a warning screen at consent.
3. **Data Access:** add the scopes `calendar.readonly` and `calendar.events`.
4. **Clients:** create an OAuth client of type *Desktop app*. Google deletes clients unused for 6 months, so prefer a fresh one over an old one.
5. Put the client's id and secret into 1Password and their `op://` references into `[secrets]`.
6. `gcal auth <account>` for each account, in your own terminal: it opens a browser for consent. An identity guard aborts if you authorize a different Google account than the slot's `email` (easy to do with two accounts signed into the browser). The refresh token is piped into 1Password over stdin, into the item named by `refresh_token`; it never touches disk or a process argument list.
7. `gcal calendars`, then prune noise through each account's `mute` list.
8. `gcal agenda`.

A Google Workspace that refuses external OAuth apps answers `access_not_configured` at consent. That account needs its own client, registered inside the Workspace organization with an *Internal* consent screen, set on its `[accounts.*]` slot.

## Tests

```bash
cd modules/gcal && .venv/bin/python -m pytest tests -q
```

The tests point `AGT_GCAL_HOME` at a copy of `tests/fixtures/home` (a fake config); no network, no 1Password, no Google library needed for the dry-run and parsing paths they cover.
