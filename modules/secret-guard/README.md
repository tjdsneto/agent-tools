# secret-guard

A pre-shell hook that blocks a command which would print a secret file's **contents** to stdout. An agent's shell output flows back into the transcript, which is stored on disk and sent to the model provider, so a printed key or token is a real leak that then needs rotation.

The guard exists for one recurring mistake class: an agent checks that a key is set with something like `grep KEY .env`, and the grep prints the matching value lines instead. The guard denies that call and tells the agent how to check without printing values.

## What it blocks

The command is split on `|`, `;` and `&` (outside quotes) into segments. A segment is blocked only when a value-emitting reader reads a secret path **in that same segment**:

- **Secret paths:** `.env` and `.env.<local|prod|production|dev|development|staging|test>`, dotfiles named `.<name>_env`, anything with `credential` in it, `.pem`, `.key`, `id_rsa`, `id_ed25519`, `.netrc`, `.npmrc`, `.p12`, `.pfx`, `.aws/credentials`.
- **Readers**, in command position (first word of the segment, after `sudo`, `env`, `nohup`, `nice`, `command`, `builtin`, `timeout N` or `VAR=value`): `cat`, `head`, `tail`, `less`, `more`, `xxd`, `od`, `strings`, `nl`, `bat`, `tac`; and `grep`, `egrep`, `fgrep`, `rg`, `ag` unless a value-stripping flag is present (`-c`, `-l`, `-L`, `-o`, `-q`, `--count`, `--files-with-matches`, `--files-without-match`, `--only-matching`, `--quiet`).

Always allowed:

- Any command naming an `.example`, `.sample`, `.template` or `.dist` file.
- A segment that redirects stdout to a file or `/dev/null` (`cat .env > /tmp/x`).
- A secret path handed to a non-reader, or a reader that reads a pipe instead of the file (`ls .env | tail`, `op read op://<vault>/<item>/credential | head -c 4`).
- A reader word that is not being run, such as inside a commit message or an `echo`.

It errs toward allowing: a missed case is a gap, not a crash, and the agent's standing rule never to print secret files still applies. Known gaps, kept on purpose: a reader inside a command substitution (`echo "$(cat .env)"`) is not in command position, and backslash-escaped quotes or a quote spanning lines are not tracked (that only ever joins segments, which leans toward deny).

The deny reason tells the agent what to do instead: check with value-stripping operations (`grep -c '^KEY=' .env`, `cut -d= -f1 .env`, `grep -oE '^[A-Z_]+=' .env`) or redirect to a file or `/dev/null` and check the exit code.

## Harnesses

Every harness runs the same check in `bin/secret-guard`; only the input and output shapes differ.

| Harness | Hook point | Entry | Wired by `install` into |
|---|---|---|---|
| Claude Code | `PreToolUse`, matcher `Bash` | `bin/secret-guard claude` (Claude's hook JSON in, a `permissionDecision: "deny"` out) | `~/.claude/settings.json` |
| Antigravity (`agy`) | `PreToolUse`, matcher `run_command` | `bin/secret-guard agy` (`{"toolCall":{"name","args":{"CommandLine"}}}` in, `{"decision":"deny","reason"}` out) | `agy plugin install` of `antigravity/` → `~/.gemini/config/plugins/secret-guard` |
| DeepSeek Harness (`dsh`) | Cordis `tools/pre-execute` on `bash`, `pwsh` and `shell` calls | `dsh/index.js`, which calls `bin/secret-guard claude` and returns `{ kind: 'deny', reason }` | an insert in `~/.dsh/profiles/{desktop,tui,web,headless}/cordis.patch.yml` |

Cursor and Codex have no adapter yet.

Every entry fails open: a malformed payload, a missing `jq` or guard, or a timeout never blocks a command. The hook modes always exit 0.

## Install

`./install.sh` at the repo root runs `modules/secret-guard/install`, which wires every enabled harness from `manifest.toml` in the table above. Run it on its own to rewire after moving the checkout. Each merge keeps the harness's other hooks and replaces only what it wrote, so it is safe to run again:

- **Claude Code:** removes any hook command whose program is `…/modules/secret-guard/bin/secret-guard` (or `secret-leak-guard-hook`, this guard's earlier name), then appends one `PreToolUse` `Bash` group. Other hooks in the file keep their place.
- **Antigravity:** `agy plugin install` copies the plugin out of the repo, so `install` stages a copy whose command carries this checkout's absolute guard path. A later install replaces the copy. No `agy` on `PATH` means the step is skipped.
- **DeepSeek Harness:** the insert names the entry file (`…/dsh/index.js`), because Cordis imports `name` as an ES module and a directory fails with `ERR_UNSUPPORTED_DIR_IMPORT`. It uses the registry plugin's merge (`modules/registry/plugin/dsh/merge_cordis_patch.py`), which keeps every other patch entry, the registry's insert included. Only profiles that exist are touched.

A new hook takes effect in sessions started after the install.

There is no home folder or config: the guard has no personal settings.

## Try it

```bash
agt secret-guard check 'grep KEY .env'      # deny: … (exit 1)
agt secret-guard check 'grep -c KEY .env'   # allow (exit 0)
```

## Requirements

bash, `jq`, `awk` and `grep` for the guard (`install` warns when `jq` is missing, because the guard is off without it); Node (the one DeepSeek Harness runs on) for the DeepSeek plugin; Python 3.11+ for `install` (it reads `manifest.toml`).

## Tests

```bash
bash modules/secret-guard/tests/test_secret_guard.sh   # every fixture in tests/cases.tsv through check, claude, agy and dsh
bash modules/secret-guard/tests/test_install.sh        # install against a temp HOME with a fake agy
```

`tests/cases.tsv` holds the fixtures (`allow` or `deny`, a tab, the command). Add a case there and every harness entry runs it.
