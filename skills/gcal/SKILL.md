---
name: gcal
description: Read and manage the person's Google Calendar across every configured account (for example personal and work) via the `gcal` CLI. Use when they ask about their schedule, agenda or meetings, want an event created, moved or declined, or when another agent needs calendar awareness (briefings, planning). Works outside a chat session too (cron).
user-invocable: true
argument-hint: "[agenda | calendars | event | auth]"
---

# gcal

Multi-account Google Calendar CLI. Command: `gcal` (same as `agt gcal`). Full docs: `modules/gcal/README.md` in agent-tools.

Config and data live in `$AGT_GCAL_HOME`, default `~/.config/agent-tools/gcal/`: `config.toml` (accounts and mute lists), `.cache/` (access tokens), `data/` (snapshots, audit log). If a command fails with "no config at …", the home is not set up: point the person at the README's one-time setup. Do not create `config.toml` with guessed accounts.

## Reading (safe, no approval needed)

```sh
gcal agenda                                  # merged 7-day agenda, every account
gcal agenda --days 30 --account work
gcal agenda --from 2026-09-01 --to 2026-09-05 --json   # machine-readable
gcal calendars                               # every calendar + mute status
```

- Prefer `--json` when you need to reason over events; the text view is for the person.
- Each agenda run snapshots per-account JSON into `data/<account>/` in the home folder.
- The first run after about an hour refreshes the access token through 1Password (`op read`). In a non-interactive shell that can need the person's approval unless a caching `op` wrapper is on `PATH`.
- An account that fails to authorize is skipped with a warning; the rest of the agenda still prints. Report the warning rather than hiding it.

## Writing (propose → decide → execute)

`gcal event <create|rsvp|move|delete>` is a **dry run by default**: it prints the proposal and logs it. Only add `--yes` after the person approves that specific change:

```sh
gcal event create --account personal --title "Dentist" \
  --start 2026-08-11T14:00 --end 2026-08-11T15:00           # proposal
# … the person approves …
gcal event create … --yes                                    # execute
gcal event rsvp --account work --event-id <id> --response declined --yes
```

Every call lands in `data/mutations.log` (the audit trail), executed or not. Get event ids from `gcal agenda --json`.

## Rules

- **Never run `gcal event … --yes` without the person's explicit approval of that change.**
- **Never print token values**, and never read or cat files under the home's `.cache/`.
- `gcal auth <account>` is interactive (browser consent + 1Password): the person runs it in their own terminal. Tell them to; don't run it in an agent shell.
- Auth failures: the token cache is disposable (delete `.cache/<account>-access.json` in the home). If the refresh itself fails, the refresh token in 1Password is stale: the person runs `gcal auth <account>` again.
