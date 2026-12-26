# Second-Mac install acceptance matrix

How to tell whether another person can install agent-tools on their own Mac, and what is still in the way. The goal comes from ana item 0118 (the audit); this matrix is ana item 0143. Each row has a setup, a check, and a pass/fail line decided before the run, and maps to the item that owns the fix.

Two tools carry the scriptable rows:

- `tests/acceptance/second-mac-check.sh` is read-only. It prints `PASS`, `FAIL`, `SKIP` or `INFO` per row id below and exits 1 when any row failed. It runs on the stock macOS bash 3.2. `--log <file>` adds the install-log rows, `--offline` skips the rows that ask live services.
- `tests/acceptance/rehearse-install.sh` runs `./install.sh` twice under a throwaway HOME with a stock PATH (`/usr/bin:/bin:/usr/sbin:/sbin`), stubbed `launchctl`, and an optional stubbed `tailscale`, then the offline check. It is a rehearsal, not the acceptance run: it shares this Mac's `/opt/homebrew`, `/Applications` and launchd, so rows T5, T8 and every S and R row only count on the disposable account. It creates missing module venvs inside the checkout, which needs the network.

`tests/acceptance/test_second_mac_check.sh` is the fixture test for the check script itself.

## The disposable account

A second macOS user on any Mac is enough (0118). It is not a stock Mac: `/opt/homebrew`, `/Applications`, `/usr/local` and the Command Line Tools are shared with the first user. A new user's shell does not put `/opt/homebrew/bin` on PATH until their own `~/.zprofile` runs `brew shellenv`, so phase A still sees stock tools. Rows T5 and T8 test absolute Homebrew paths and pass on a second account when the first user has Homebrew; read them as "not checked" there.

Creating the user needs an admin, and launchd's `gui/<uid>` domain needs that user logged in at the screen (fast user switching), so the run is attended.

## Procedure

Run every step as the disposable user, in Terminal, from their home.

1. **Setup.** System Settings → Users & Groups → Add User, type Standard. Log in as that user through fast user switching. `xcode-select -p` should print a path; if not, run `xcode-select --install`.
2. **Phase A, stock tools.** `git clone https://github.com/tjdsneto/agent-tools.git ~/agent-tools`, then `cd ~/agent-tools && ./install.sh 2>&1 | tee ~/install-A.log`, then `tests/acceptance/second-mac-check.sh --log ~/install-A.log | tee ~/check-A.txt`. The clone path is deliberately not `~/projects/agent-tools`, so rows I2 and I5 catch fixed paths.
3. **Phase B, prerequisites.** Make Python 3.11+ the `python3` on PATH (`eval "$(/opt/homebrew/bin/brew shellenv)"` uses the shared Homebrew, or install from python.org), and install Claude Code so `claude` is on PATH. Sign in to Claude Code once. Before the install, add one hook of your own to `~/.claude/settings.json` (any `Notification` hook running `true` will do), and copy the file to `~/settings-before.json`. Then `./install.sh 2>&1 | tee ~/install-B.log` and `tests/acceptance/second-mac-check.sh --log ~/install-B.log | tee ~/check-B.txt`.
4. **Phase C, a live session.** Start `claude` in `~/agent-tools`, send one prompt, and in a second Terminal run `agt registry list` and `agt registry status`. Save the first lines of the session-start context the session shows (`/context` or the hook output). Exit the session and run `agt registry list` again.
5. **Phase D, second install.** `shasum ~/.claude/settings.json`, `./install.sh 2>&1 | tee ~/install-D.log`, `shasum ~/.claude/settings.json` again, and confirm your own hook is still in the file.
6. **Phase E, optional infrastructure.** Wait five minutes after phase B, then run the check again (`tests/acceptance/second-mac-check.sh | tee ~/check-E.txt`). Do not install Postgres or sign in to Tailscale on this account.
7. **Evidence.** Copy `~/install-*.log`, `~/check-*.txt` and the phase C output into the item's `## Work`, or attach them to its inbox post.
8. **Teardown.** Log out, then delete the user in Users & Groups and choose to delete the home folder.

## Matrix

"Maps to" names the item that owns the fix. **Mech** is a mechanical fix with no open decision; **Dec** needs Tiago's decision first.

### T — tool prerequisites

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| T1 | `python3` on PATH imports `tomllib` | 3.11+ | 3.9 (stock). A fail in phase A is expected; it passes 0118's first criterion only when L1 shows the install stopping with a message naming what to install | 0118 audit blocker 1 · Mech, done (manifest prints `needs Python 3.11+ (tomllib); try: brew install python`) |
| T2 | `scripts/manifest harnesses` runs | exit 0 | exits non-zero | as T1 |
| T3 | `bash` on PATH is 4+ | major ≥ 4 | 3.2 (stock): `session-locate` fails on `declare -A` | 0118 audit §5 · Mech, no child yet |
| T4 | `jq` on PATH | present | missing: secret-guard stays off | 0118 audit §5 · Mech (this Mac, Darwin 27, has `/usr/bin/jq`; older macOS may not) |
| T5 | `/opt/homebrew/bin/python3` exists | present | missing: the skill-manager agent cannot start | 0118 audit §5 · Mech, no child yet |
| T6 | `claude` on PATH | present | missing: H1, R1 cannot pass | 0142 (shipped): install prints the command to run later |
| T7 | `npm` on PATH | info only | — | 0118 audit §5: skill-manager web build |
| T8 | `postgresql@17` installed | info only | — | 0118 audit blocker 4 |

### L — the install log

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| L1 | the log ends with `agent-tools install complete`, or its last line names what to install (`needs X; try: …`) | either | stops on anything else (a tool's own error, `Logged out.`) | 0118 first criterion |
| L2 | count of skip and warning lines | info; read each against S rows | — | 0118 fourth criterion |
| L3 | no `Traceback`, `command not found`, `No such file or directory` | none | any | 0118 first criterion |

### I — identity

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| I1 | files reachable from every installed skill root (symlinks followed) never match `Tiago\|tjdsneto` | 0 files | any | 0118 audit §1, §7 · Dec (0118 open questions 1 and 2) |
| I2 | the same files name no `/Users/<name>` other than `$HOME` | none | any | 0118 audit §2 · Mech once I1 is decided |
| I3 | `skills/talk/conversation/CORE.md`, injected at every session start, names no one | clean | names the owner | 0118 open question 2 · Dec |
| I4 | no file in `~/Library/LaunchAgents` is labelled `com.tjdsneto.*` | none | any | 0118 audit §1 · Dec (label namespace; renaming moves the owner's own agents too) |
| I5 | installed plists name no `/Users/<name>` other than `$HOME` | none | any | 0118 audit §1 · Mech |
| I6 | manual: the phase C session-start context names no one | clean | names the owner | as I3 |

### H — Claude hooks and plugin (the row 0142 moved here)

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| H1 | `claude plugin list --json` has `agent-registry@…` with `enabled: true` and `readFromFolder` = this checkout's `modules/registry/plugin` | both | missing, disabled, or another folder | 0142 (shipped) |
| H2 | `~/.claude/settings.json` has exactly one registry `hook-log` on SessionStart, UserPromptSubmit, PreToolUse, Stop and SessionEnd | one each | zero or several | 0142 |
| H3 | manual, phase D: `settings.json` checksum before and after the second install, and the user's own hook | same checksum, own hook kept | checksum changed or hook gone | 0142 |
| H4 | manual: the session hooks tjdsneto-setup wires (`agt sessions context`, autorename, stop sound, waker deregister) | info: present or absent | — | 0118 audit blocker 3, 0012 · Dec (which move into agent-tools) |

### R — registry presence (the row 0142 moved here)

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| R1 | `agt registry list` runs | exit 0 | error | 0142 |
| R2 | manual, phase C: while the session runs, `agt registry list` shows it with type `claude` and cwd `~/agent-tools` | shown | absent | 0142 |
| R3 | manual, phase C: `agt registry status` (or `agent-registry.log`) shows that session's SessionStart and UserPromptSubmit hooks firing | both fired | either missing | 0142 |
| R4 | manual, phase C: after exit, the session is marked ended | ended | still active | 0142 |

### S — services and optional infrastructure

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| S1 | each LaunchAgent whose plist names this checkout: a `KeepAlive` agent with 3+ runs and a non-zero last exit is respawning | none respawning | any respawning (expected for the inbox with no Postgres) | 0118 audit blocker 4 · Dec (does the inbox ship to others, or load only when its database exists) |
| S2 | something listens on 5433 | info | — | 0118 audit blocker 4 |
| S3 | with `tailscale` installed, `tailscale serve status` shows no 8444/8445 inbox route after a base install | no route, or no tailscale | route present, or L1 stopped on `Logged out.` | 0141 · Mech, reviewed, ship blocked on its fixture |
| S4 | the inbox answers on `127.0.0.1:8797` | info | — | 0118 audit blocker 4 |
| S5 | manual: every owner-infrastructure feature (inbox Postgres, Tailscale serve, Hermes/Telegram, Kokoro, maestro, untitled-oversight) is skipped with a message or opt-in | each one named in the log or the README | loaded silently | 0118 fourth criterion · Dec (0118 open question 1) |

### B — what the install leaves behind

| Row | Check | Pass | Fail | Maps to |
|---|---|---|---|---|
| B1 | manual: an existing `~/.local/bin/<name>` the user owns survives the install | kept, with a collision message | replaced | 0140 · Mech, reviewed, ship blocked on its fixture |
| B2 | manual: config for a harness that is not installed (`~/.cursor`, `~/.codex`, `~/.dsh`, `~/.gemini`) | not written | written | 0118 audit §6, 0120 and 0124 (per-user harnesses) · Dec, designed in the skill-sources spec |

## Evidence

### 2026-12-13: rehearsal on `main` at `eec326a`, no disposable account

**Missing access.** This Mac has one account at UID 500 or above (`dscl . list /Users UniqueID` lists only `tjdsneto 501`). Creating a second user needs an admin and a login at the screen, so phases A–E were not run and rows H3, H4, I6, R2–R4, S1–S5, B1 and B2 have no result from a disposable account. What follows is the rehearsal, plus reading the code on `main`.

**Rehearsal A, stock Python** (`rehearse-install.sh`): both installs exited 1 on `manifest: needs Python 3.11+ (tomllib); try: brew install python`, before linking any skill. T1 and T2 fail as expected; L1 passes because the stop names what to install, which is the "stops early with a message naming what to install" half of 0118's first criterion. T3 and T6 fail too, I1 and H2 fail because nothing was installed, and I3 fails on CORE.md, which does not depend on the install.

**Rehearsal B, Homebrew Python 3.15.2 and a logged-out Tailscale stub** (`rehearse-install.sh --python /opt/homebrew/bin/python3 --tailscale down`): both installs linked 43 skills into the Claude root and 27 commands, wired the hooks, built all eight module venvs on 3.15.2, wrote six LaunchAgent plists (24 stubbed `launchctl` calls), then exited 1 on `Logged out.` from `tailscale serve --bg --yes --https=8444 …`. That confirms audit blocker 2 by running it, not only by reading it. `settings.json` had the same checksum after both runs (H3 offline: `adf77c6fbe7d` twice). Offline check rows:

- PASS: T1, T2, T4, T5 (shared Homebrew), L3, H2 (one `hook-log` per event).
- FAIL: T3 (bash 3.2), T6 (no `claude` on the stub PATH), L1 (`Logged out.`), I1 (85 installed skill files name the owner), I2 (`/Users/tjdsneto` in installed skills), I3 (CORE.md names Tiago), I4 (six `com.tjdsneto.*` plists plus glue-miner's backup), I5 (plists name `/Users/tjdsneto`: here the checkout is outside the throwaway HOME, so this row only counts on the disposable account).
- B2 by observation: the install wrote `~/.codex/config.toml`, `~/.codex/hooks.json`, `~/.cursor/hooks.json` and skill roots for Cursor, Codex, DeepSeek Harness and Antigravity, none of which was on PATH.

**Online rows against this Mac's own install** (read-only, `--root ~/projects/agent-tools`): H1 PASS (`enabled=True`, folder is the main checkout), H2 PASS, S1 no respawning agent among the seven this checkout installed, S2 Postgres up, S3 FAIL (8444/8445 served; on this Mac that is the owner's intended setup), S4 200, R1 seven claude rows. This exercises the online code paths; it says nothing about a clean account.

**Audit leads checked by reading `main`** (not by running them): inbox plist `KeepAlive` true (blocker 4); `web.py:1121` `login.startswith("tjdsneto@")`; inbox DSN port 5433; `modules/inbox/bin/backup:6` hardcoded `pg_dump` path; skill-manager plist runs `/opt/homebrew/bin/python3`; `session-locate:147-148` `declare -A` under `#!/usr/bin/env bash`; `models.py:282` DeepSeek key only from `opc`; `budget-usage.py:256` `op read` with no guard for a missing `op`; `session-waker:58` and `claude-budget:41` try `~/.nvm/versions/node/v20.20.2/bin/claude` first. All still as the audit describes.

**New lead from the rehearsal:** the registry installer prints `skip: keeping ~/.local/bin/agent-registry (-> …/shims/agent-registry); use agent-tools install.sh for agt shims` during `./install.sh` itself. Harmless, but it reads as an error to a new user. 0118 audit §6, CI.

## Remaining gaps, ordered

Mechanical first (each can be done and tested without a decision), then decisions.

1. **Re-ship 0141 and 0140.** Both passed review and are blocked on the same fixture problem: their install fixtures do not copy `modules/opc/lib/install-shim.sh`. Rows S3/L1 and B1. Rehearsal B shows S3 still aborts the install on `main`.
2. **Bash 3.2 in `session-locate`** (T3). No child item; 0118 audit §5.
3. **Hardcoded `/opt/homebrew/bin/python3` in the skill-manager plist** (T5), and LaunchAgent PATHs without `/usr/local/bin` or nvm. 0118 audit §5.
4. **Fixed paths in skills** (I2): `recover-pasted-files`, `session-review`, `chrome-as-me`, the `~/projects/agent-tools/...` references. 0118 audit §2. Mechanical once item 7 settles who the skills address.
5. **glue-miner's raw `launchctl bootstrap`** (no retry). 0118 audit §6.
6. **Secrets fallbacks** (`models.py` DeepSeek key, `budget-usage.py` missing `op`). 0118 audit §4. Not on the install path.
7. **Decision: which features ship to others** (0118 open question 1). Decides S1, S5 and untitled-oversight: whether the inbox, its backup and oversight load for everyone, load only when their prerequisites exist, or are opt-in.
8. **Decision: the conversation core and owner-addressed skills** (0118 open question 2). Decides I1, I3, I6.
9. **Decision: the LaunchAgent label namespace** (I4). Renaming `com.tjdsneto.*` is mechanical, but it migrates the owner's running agents and the shipper's restart rule names those labels.
10. **Decision, already designed: per-user harnesses and skill sources** (B2). 0120 waits on Tiago; 0121–0125 follow it.
11. **Decision: the remaining session hooks from tjdsneto-setup** (H4). 0012.
12. **The live run itself.** Phases A–E on a disposable account, after items 1–3 ship, to replace this rehearsal with results for every row.
