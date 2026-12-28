# opc

Runs the 1Password CLI through one long-lived tmux shell, so an agent's short-lived shells can read a secret after one approval per 1Password cache window instead of stalling on a biometric prompt they cannot answer. An opt-in `op` shim routes plain `op` reads through it, for callers that were never taught about `opc`.

**Skill:** [`skills/act/opc`](../../skills/act/opc/SKILL.md) — the why, the shim's rules, the loop brakes, the security notes and the gotchas.

## Files

| File | What it is |
|---|---|
| `bin/opc` | The command. `agt opc` and the `opc` shim in `~/.local/bin` run it. |
| `bin/op` | The `op` shim. Linked as `~/.local/bin/op` only when the config turns it on. |
| `lib/op-real.sh` | `op_real_path`: finds the genuine CLI on `PATH`, skipping the shim even through a symlink. Both executables use it. |
| `lib/config.sh` | Finds the home folder and reads `config.toml` in plain bash. |
| `lib/install-shim.sh` | `opc_install_shim`, which `install.sh` calls to link or remove `~/.local/bin/op`. |
| `tests/test_opc.sh` | Tests against a fake `op`. |

Both executables resolve their own symlink chain, so `lib/` and the shim's `opc` are always the ones next to the real files.

## Install

`./install.sh` from the repo root links `opc` into `~/.local/bin`, and `~/.local/bin/op` too when `op_shim = true`. Needs `tmux` (`brew install tmux`) and the 1Password CLI signed in through the desktop app. The shim only works when `~/.local/bin` comes before the real CLI's directory on `PATH`.

## Config

The home folder is `$AGT_OPC_HOME`, default `${XDG_CONFIG_HOME:-~/.config}/agent-tools/opc`. It holds one optional file, `config.toml`:

```toml
account = "<account>.1password.com"   # absent or empty: op's own default account
op_shim = true                        # absent or false: no op shim
```

With no folder or no file, both defaults apply; `opc status` names the path it looked at. The reader takes top-level `key = value` lines with a quoted string (no escapes) or a bare `true`/`false`, so opc starts no interpreter on each call.

Turning `op_shim` on or off takes effect on the next `./install.sh`. Install removes `~/.local/bin/op` only when it is a link into this repo; any other file there is left alone with a one-line note.

## Environment

| Variable | Effect |
|---|---|
| `AGT_OPC_HOME` | The home folder above. |
| `OPC_ACCOUNT` | Unset: the config's account. Set and empty: no `--account` at all (the shim uses this). Set to a value: that account. A `--account` in the arguments beats all three. |
| `OPC_TMUX` | tmux session name, default `opc`. The lock is per session. |
| `OP_SHIM_OFF` | Any value: the shim passes straight through to the real CLI. |
| `OP_SHIM_LOG` | Shim decision log, default `${XDG_STATE_HOME:-~/.local/state}/op-shim.log`; `0` turns it off. Read it with `opc log`. |
| `OP_REAL_FALLBACK` | Colon-separated places to look for the real CLI when `PATH` has none, default `/opt/homebrew/bin/op:/usr/local/bin/op`. Set and empty means none. |

## Tests

```bash
bash modules/opc/tests/test_opc.sh
```

Plain bash; prints `OK test_opc` or the first `FAIL`, and skips with a message when tmux is missing. A fake `op` stands in for the real CLI: every command runs under `env -i` with a temp `HOME` and a `PATH` of temp dirs plus `/usr/bin:/bin`, `OP_REAL_FALLBACK` is empty, and tmux runs its own server under a temp socket dir, so a live opc session is never touched. Covers argument pass-through, exit codes, stdout/stderr separation, the account rules, the home-folder lookup, `status`/`reset`/`log`, the lock, busy-pane recovery, the shim's routing and log, the brake on two shims passing through to each other, `op_real_path` skipping a symlinked shim, and the install link function. Each call is capped at 30s, because some regressions hang on a fifo rather than fail.
