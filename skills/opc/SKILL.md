---
name: opc
description: Run the 1Password CLI with cached auth so non-interactive/agent shells don't re-prompt on every call. Use `opc <op args>` instead of `op` for programmatic reads (item get, read) — approve once per window, then promptless. Use when op keeps prompting biometric in agent or scripted shells, or when reading a secret/reference from 1Password.
user-invocable: true
argument-hint: "[<op args> | status | reset | log]"
---

# opc — cached 1Password CLI

Trades the 1Password CLI's per-command biometric prompt for **one approval per time window**. The `opc` command (agent-tools, linked into `~/.local/bin`; `agt opc` is the same command) runs `op` inside a **persistent tmux session** that stays authorized, so every later call — even from a fresh, short-lived shell — is promptless.

## Why this exists

With 1Password **desktop-app integration**, `op` delegates auth to the app and does **not** issue a reusable session token (`op signin --raw` returns nothing). The app caches biometric approval **per shell process**. An agent's shell tool (Claude Code's Bash tool, for one) starts a *new* shell every call, so each one re-triggers the prompt — and a non-interactive shell can't answer it, so it hits an "authorization timeout." `opc` fixes this by keeping **one long-lived shell** (a tmux session, whose server is a daemon that outlives the agent's shells) authorized: approve once, reuse many.

## Usage

```bash
opc item get "<item>"
opc read "op://<vault>/<item>/<field>"
opc item list --tags <tag>
```

Anything after `opc` is passed straight to `op`, with the configured account added (see Account below). The **first** auth-requiring call prompts once (approve on your Mac); everything after is instant until your 1Password cache window lapses, at which point the next call prompts again.

| Command | Effect |
|---------|--------|
| `opc <op args>` | Run an `op` command through the cached session. |
| `opc status` | Is the persistent session up? Which account? Which config file? How to watch. |
| `opc reset` (`opc stop`) | Kill the session so the next call re-authenticates from scratch. |
| `opc log [n\|-f\|path]` | What the `op` shim routed here vs. sent to the real CLI, and why. |

## Setup

Run agent-tools' `./install.sh`; it links `opc` into `~/.local/bin`. Needs `tmux` (`brew install tmux`) and `op` signed in through the desktop app.

The config is optional. It lives in `$AGT_OPC_HOME/config.toml`, default `~/.config/agent-tools/opc/config.toml` (or under `$XDG_CONFIG_HOME`):

```toml
account = "<account>.1password.com"   # which account opc targets; absent = op's own default
op_shim = false                       # true: install.sh also links the `op` shim (below)
```

`opc status` prints the config path it read, or says none was found.

## The `op` shim — so callers don't need to type `opc`

The shim is a file named `op` that shadows the real CLI on `PATH` and forwards reads to `opc` on its own. It is **opt-in**: set `op_shim = true` and re-run `./install.sh`, which links `~/.local/bin/op` to it (`~/.local/bin` has to come before the real CLI's directory on `PATH`). The point is the callers that were never going to be edited — MCP servers, third-party scripts, an agent reaching for `op` out of habit — which otherwise stall on an approval prompt no non-interactive shell can answer.

It hands off **only** when every one of these holds, and falls through to the real `op` otherwise:

| Condition | Why |
|---|---|
| **stdout** is not a TTY | Output going to a terminal means a human is reading it and wants op's own colour/pager/auth. Output being captured, piped or redirected means something is consuming it programmatically. See below — the choice of stream is load-bearing. |
| The subcommand is a known read | `read`, `item get/list`, `document get`, `vault get/list`, `account get/list`. Writes stay on the real CLI so a confirmation prompt can't be stranded in a detached pane. |
| Not `--help`/`--version` | No auth needed, and position-free — `op item get --help` falls through too. |
| `OP_SHIM_OFF` unset | The escape hatch: `OP_SHIM_OFF=1 op …` is always the real CLI. |
| `opc` + `tmux` usable | Missing machinery must degrade to plain `op`, not to a failure. |

### Why stdout, and not stdin

`-t` (is-a-tty) asks the OS whether there's a terminal on the other end of a stream. It's a **presence** detector, not an interactivity detector — and stdin is the wrong stream to ask it about, because a child process inherits its parent's streams. A script you launch from a terminal has that terminal on stdin the whole way down, so `op` three levels inside `./deploy.sh` is indistinguishable from you typing it, and would be sent off to prompt for a fresh approval per call. At the file-descriptor level those two cases are the same bytes; there is no honest signal that separates them.

Judging by **stdout** asks the question that actually matters — is anything *consuming* this output programmatically?

| what runs | stdin | stdout | → |
|---|---|---|---|
| you type `op read x` | tty | tty | direct — op's own colour, pager, auth |
| you type `op read x \| pbcopy` | tty | pipe | proxy |
| `./deploy.sh` → `V=$(op read x)` | tty | pipe | proxy |
| an agent / cron / an MCP server | socket | pipe | proxy |

The trade: reads you type yourself use the cached session whenever you pipe or redirect them. They become promptless, but they draw on the cached full-account grant rather than a fresh per-call approval, and they can queue up to 60s behind an in-flight call. A bare read at your prompt is untouched.

**Anything added to the allowlist must not read stdin.** `opc` drives op through `tmux send-keys`, which is write-only, so a proxied command can never be handed the caller's stdin — and the shim does **not** detect a payload to protect you. It once tried, and the attempt was worse than the gap: Claude Code's Bash tool wires stdin to a *socket*, that tripped the check, and every read from the one caller the shim exists for went to the uncached path. None of the allowlisted verbs consume stdin, and that invariant is what keeps the omission safe.

**It does not force an account.** Typed by hand, `opc` adds the account from its config — right for you, wrong for a shim, because a tool asking for an item in another account would be silently answered from the configured one. So the shim exports `OPC_ACCOUNT=""`, and `opc` treats *empty-but-set* as "force nothing" while *unset* still means the config's account. `op`'s own configured default wins on the shim path.

### The loop this could have been

`opc` runs `op` **inside** the tmux session, and that session inherits the same `PATH` — so a bare `op` there would resolve to the shim, whose job is to call `opc`, which types `op` again. Unbounded. Four independent brakes, because a fork bomb wearing a credential manager's clothes deserves more than one:

1. `opc` invokes the real binary by **absolute path** (`lib/op-real.sh` resolves it as "PATH lookup minus the shim", comparing files with `-ef` so a symlink to the shim is skipped too, and it survives op moving). Structural, not advisory.
2. The command typed into the pane is prefixed `OP_SHIM_OFF=1`, covering anything *else* in that pane that reaches `op` by name.
3. `OP_SHIM_DEPTH` caps a leaked hop at one iteration instead of letting it spin.
4. The shim recognises `$TMUX` naming opc's own session and stands down.

A different loop needs its own brake: **two `op` shims on one `PATH`** (an older copy left in another bin dir, say). Each one's `op_real_path` skips only itself, so each takes the other for the real CLI and they pass through to each other forever — every `op` call spins, your own terminal's included. Every hop is an `exec`, so the pid never changes; the shim records its pid in `OP_SHIM_PASS_PID` when it passes through, and a call that arrives with its own pid already there exits **126** with `op: <path> leads back to this shim; remove the other op shim from PATH`. A nested `op` call from a child of the real CLI (a script under `op run`) has its own pid, so it is not mistaken for the loop. The cure is to remove the other shim.

A script that must always reach the real CLI directly (one that pipes private keys into `ssh-add` from an ssh `Match exec` hook, say, where a tmux round-trip mid-config-parse is a poor idea) should set `OP_SHIM_OFF=1` at its top. Every bare `op read` from a non-interactive shell is exactly the shim's target, so without that it gets proxied.

### Seeing what it did — `opc log`

The failure mode of a PATH shim is **invisibility**: when something 1Password-shaped misbehaves, the first thing you need to know is whether the shim was even involved. So every call is recorded, proxied or not.

```bash
opc log            # last 40 decisions
opc log 200        # last 200
opc log -f         # follow live
opc log path       # just print the file path
```

```
2026-01-05T12:33:44  proxy  vault list       caller=zsh     target=(none)
2026-01-05T12:34:19  proxy  read             caller=node    target=op://<vault>/<item>/password
2026-01-05T12:31:38  direct item edit        caller=node    reason=not-a-read
2026-01-05T12:31:40  direct read             caller=zsh     reason=tty-stdout
```

`caller` is the parent process — usually the most useful column, since it tells you *which tool* is hitting 1Password. `reason` is the guard that declined: `shim-off`, `shim-depth`, `opc-session`, `help-or-version`, `tty-stdout`, `not-a-read`, `no-opc`, `no-tmux`.

- Default path `~/.local/state/op-shim.log` (under `$XDG_STATE_HOME` when set), capped at 256KB (trimmed to the last 400 lines).
- `OP_SHIM_LOG=0` disables it; `OP_SHIM_LOG=<path>` redirects it.
- **No secrets, by construction.** Only the verb, the first positional (an `op://` reference or item title — a *pointer* to a secret, never one), and the caller. Flag *values* are never recorded, which is where a `--session` token or a `--password` would live. Output is never touched. `target` is omitted for non-proxied calls.
- Only the shim logs. Calls you type as `opc …` directly bypass it and won't appear.

## Watching it

The session is a normal tmux session named `opc` (`OPC_TMUX` renames it):

```bash
tmux attach -t opc      # watch live (every op command + approval)
tmux attach -t opc -r   # read-only
```

Any terminal can be the viewer; tmux is the engine that keeps the shell alive.

## Account

The account comes from `account` in `config.toml`; with no config, or no `account` key, `opc` adds no `--account` and op's own default account applies. Two ways to target another account for one call — an env override, or pass `--account` yourself, in any position:

```bash
OPC_ACCOUNT=<other>.1password.com opc item get "<item>"
opc --account <other>.1password.com item get "<item>"
opc read --account=<other>.1password.com "op://<vault>/<item>/password"
OPC_ACCOUNT= opc read "op://<vault>/<item>/password"    # empty: op's default, ignore the config
```

A caller-supplied `--account` (either `--account X` or `--account=X`) **overrides** the default instead of being duplicated: op errors on the flag twice, and the override is what lets an existing `op read --account=…` call site switch to `opc` as a one-word change.

Each distinct account can get its own tmux session name via `OPC_TMUX` if you want them separate.

## Scope & security

- The cached session is your **full account** (all vaults) for the window — the deliberate trade for convenience. It lives only on your Mac, is watchable, and expires on your 1Password cache window. One approval per window is the human gate.
- It does **not** touch your interactive `op` — your own terminal keeps normal full access + biometric. `opc` is the agents' path. The `op` shim mostly preserves this: output to a terminal means passthrough. The exception is a read you pipe or redirect yourself, which does go through the cached session (see "Why stdout, and not stdin").
- **stdout and stderr stay separate.** Folding them together (`2>&1`) would be harmless for a command only ever typed by hand, but it would make `opc` unusable as a stand-in for `op`: `op item get x 2>/dev/null | jq` would be handed 1Password's error text as though it were the JSON it asked for. So there are two fifos, drained **concurrently** — draining them in sequence would deadlock, since op writing more than a pipe buffer (~64KB) to stderr would block on a reader that didn't exist yet, so it would never exit and stdout would never EOF.
- Same secret-injection rules as `op`: never echo a fetched value into tool output; pipe/assign in one expression. Don't cache real passwords/keys to disk — 1Password stays canonical.
- **The secret never touches disk.** op runs inside the tmux session, so there's no parent/child pipe to stream through — the two processes need a *name* to meet at. That name is a **FIFO** (`mkfifo` at `$TMPDIR/opc.XXXXXX/out`), which is a filesystem entry with no storage behind it: bytes move kernel-buffer to kernel-buffer and no block is ever allocated. `opc` streams the fifo straight to stdout, so the value isn't held in `opc`'s memory either, and output stays byte-exact. Only the exit code rides a regular file.
- **Encryption was considered and rejected as the wrong tool.** Encrypting a regular file would need the key delivered to the tmux side via `send-keys` — i.e. into argv and pane history — and anyone who can read a 0700 temp file can read those too. It buys nothing against a same-uid attacker, and the only threat it *would* address (bytes persisting on the block device) is the one the FIFO eliminates outright, with no key management and no garbled-output failure mode.

## Gotchas

- `op whoami` reports **"not signed in"** under app integration even when reads work — don't use it as a health check. Use `opc status` (session presence) or just run a read.
- **Concurrent `opc` calls are safe** — they queue. All calls share one tmux shell (that's what keeps the approval alive, so it can't be parallelised), and an atomic `mkdir` lock at `$TMPDIR/opc-<session>.lock` serialises them; without it, overlapping calls would interleave their keystrokes in the same pane and could read each other's output. A call waits up to 60s for its turn, then exits **125**. A lock whose owner died is reaped automatically.
- If a call hangs, a 1Password approval is probably waiting on your Mac (or the window lapsed — approve, or `opc reset` then retry). `opc` waits indefinitely on purpose once op is running, so a prompt you're about to approve is never abandoned; Ctrl-C is the escape hatch.
- **`opc: no result — the tmux session may be wedged`** (exit 124) means the opposite: op never started, so nothing ever opened the fifo and the 120s watchdog fired. Usually a pane left with a foreground process running (`send-keys` then types into *that* instead of the shell). Look with `tmux attach -t opc`, or just `opc reset` and retry.
- **A caller killed mid-call does not wedge the session.** A caller killed by a timeout (a credential hook with a short limit, for one) leaves a forked shell in the pane, blocked forever opening a fifo whose reader is gone. Every later call would then type into that busy pane, so `op` never ran and no 1Password prompt ever appeared — silently, for as long as nobody looked. So each call, once it holds the lock, checks whether the pane's foreground process group is the shell's own. If not, it prints `opc: pane busy with a leftover call — interrupting it` and sends Ctrl-C, which also makes the tty discard stale typed-ahead commands. If the pane is still busy, it recreates the session, which costs one fresh approval. Run dirs left by killed callers (`$TMPDIR/opc.XXXXXX`, empty fifos only) older than an hour are swept on each call.
- **Don't point an always-on daemon's credential hook at `opc`.** A first call after the cache window lapses waits for a human approval. A daemon that kills the call after a few seconds discards that prompt and leaves a leftover behind. Daemons should use a 1Password service account (`OP_SERVICE_ACCOUNT_TOKEN`) instead, which needs no desktop-app approval.
- **Non-ASCII arguments depend on the pane's line editor.** `opc` types the command into the pane, so an item title with accents or an em dash reaches op only if the pane's shell reads it intact. A zsh pane does, and so does any pane in a UTF-8 locale. A bash pane with no locale set drops those bytes when the caller's bash is 4 or later (bash 3.2 escapes them to plain ASCII first). If an accented title comes back "not found", check `tmux attach -t opc` and the pane's `LANG`.
- `op://` references can't hold some characters in item or field names (parentheses, for one). For an item like `My Item (Work)`, use `opc item get "My Item (Work)" --fields label=password` instead of `opc read "op://..."`.

## Turning the shim off

Set `op_shim = false` (or delete the key) and re-run `./install.sh`: it removes `~/.local/bin/op` when that is its own link, and leaves any other file there alone. `opc` keeps working either way, since it resolves the real binary by absolute path rather than relying on the shim's absence.
