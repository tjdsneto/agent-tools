# Registry plugins

One folder per harness. Every folder is mounted by the same entry point, `install`, and all of them keep the same session row current through `scripts/registry-hook`.

| Folder | Harness | Manifest | Hooks | Installed to |
|---|---|---|---|---|
| `.claude-plugin/` | Claude Code | `plugin.json` | `hooks/hooks.json` (SessionStart, UserPromptSubmit, PreToolUse, Stop, SessionEnd) | `~/.claude/settings.json` (`enabledPlugins`, `extraKnownMarketplaces`) + `~/.claude/plugins/known_marketplaces.json`, then `claude plugin install agent-registry@agent-registry --scope user` |
| `.codex-plugin/` | Codex | `plugin.json` | `hooks.json` (SessionStart, UserPromptSubmit, Stop, SessionEnd) | `~/.codex/config.toml` (marketplace + enabled plugin) + `~/.codex/hooks.json` |
| `cursor/` | Cursor | — | `hooks.json` (sessionStart, beforeSubmitPrompt, stop, sessionEnd, subagentStart, subagentStop) | merged into `~/.cursor/hooks.json` |
| `antigravity/` | Antigravity (`agy`) | `plugin.json` (declares `./skills/`) | root `hooks.json`, one named hook `agent-registry` (SessionStart, PreInvocation, Stop) | `agy plugin install` → `~/.gemini/config/plugins/agent-registry` |
| `dsh/` | DeepSeek Harness (`dsh`) | `package.json` (Cordis package) | `index.js` (`session/created`, `user/message`, `turn/end`, `session/disposed`) | `~/.dsh/profiles/{desktop,tui,web,headless}/cordis.patch.yml` |
| `scripts/` | — | — | `registry-hook` (all lifecycle commands), `hook-log` (fire line for user hooks) | referenced by every manifest |
| `skills/` | all | — | — | `~/.claude/skills`, `~/.codex/skills`, `~/.dsh/skills`; Antigravity gets a copy inside its plugin (kept in sync by `tests/test_antigravity_plugin.py`) |

Claude Code's marketplace manifest sits one level up, at `../.claude-plugin/marketplace.json` (inside `modules/registry/`); it lists `./plugin` as its only plugin source. Everything else in this folder is mounted directly.

`.claude-plugin/` and `.codex-plugin/` start with a dot because that is where Claude Code and Codex look for a plugin manifest. They are hidden in Finder and in a plain `ls` — use `ls -a` (or <kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>.</kbd>) to see them. Do not rename them to `claude/` / `codex/`: the loaders would stop finding the plugin.

## Install

```bash
modules/registry/plugin/install
```

That one script writes every target above. The repo's `install.sh` runs it with the other module hook installers. It is idempotent: it replaces the managed entries and keeps unrelated config (other Cursor events, other Antigravity named hooks such as `impeccable`, unrelated dsh patches).

Details worth knowing:

- **Claude / Codex / Cursor** hooks can point into the repo directly, so the repo is the live source.
- **Claude Code**: on a fresh HOME the settings keys alone leave the plugin out of `claude plugin list` (checked on Claude Code 2.1.337). So the script runs `claude plugin install agent-registry@agent-registry --scope user` when `claude` is on `PATH`, and prints that command otherwise. The marketplace is a directory, so the plugin loads in place from this checkout and a repeat install reports "already installed". A failed install warns and the script goes on.
- **Antigravity** copies the plugin into `~/.gemini/config/plugins/`, so `antigravity/build.py stage` renders an absolute `registry-hook` path and copies the shared skill in. `agy plugin install` refuses a symlink that leaves the plugin folder. A later install replaces the copy.
- **DeepSeek** mounts the Cordis package, so the overlay must name the **entry file** (`dsh/index.js`) — a directory fails `ERR_UNSUPPORTED_DIR_IMPORT`.

The agent-tools global skills (the `skills/` folder at the repo root) are separate from these plugins: `install.sh` links them per `manifest.toml`.

## Check what is installed

```bash
ls -a modules/registry/plugin                 # the folders above
agy plugin list                               # agent-registry, 1 skill, 1 hook
grep -n 'agent-registry' ~/.cursor/hooks.json
grep -n 'index.js' ~/.dsh/profiles/*/cordis.patch.yml
grep -n 'agent-registry@agent-registry' ~/.claude/settings.json ~/.codex/config.toml
```

A dsh plugin that fails to import is reported in the profile's startup log (`~/.dsh/logs/`); `dsh --dump-config` only checks composition.
