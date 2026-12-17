# Host plugin

> **Scope:** `plugin/`, `.claude-plugin/marketplace.json`, and the `PYTHONPATH` line in `bin/agent-registry`.
> **Baseline:** main @ 3c95360

Claude Code, Codex, Cursor, Antigravity, and DeepSeek Harness presence hooks, plus the skill those agents follow. Each line below states what the code does and ends with the file that does it.

## Layout

Folder map with install targets: `plugin/README.md`.

- The Python package is `src/agent_registry`. The launcher puts `src/` on `PYTHONPATH` and runs `python -m agent_registry.cli`. — `bin/agent-registry`
- The marketplace name is `agent-registry` and its only plugin is `plugin/`. — `.claude-plugin/marketplace.json`

## Hooks

- Claude Code runs `ensure` on SessionStart, `ping` on UserPromptSubmit and PreToolUse, `heartbeat` on Stop, and `end` on SessionEnd. The hook file sits under `.claude-plugin/` so Codex does not treat it as its own. — `plugin/.claude-plugin/hooks/hooks.json`, `plugin/.claude-plugin/plugin.json`
- Codex runs `ensure` on SessionStart, `ping` on UserPromptSubmit, `heartbeat` on Stop, and `end` on SessionEnd from `~/.codex/hooks.json` and from `plugin/.codex-plugin/hooks.json`. Those commands pass `codex`. — `plugin/.codex-plugin/hooks.json`, `plugin/install`
- Cursor runs `ensure` on sessionStart and subagentStart, `ping` on beforeSubmitPrompt, `heartbeat` on stop, and `end` on sessionEnd and subagentStop. A Cursor `ping` prints `{"continue":true}`; Cursor `ensure` prints `{"additional_context": …}` when the session has a topic line; other Cursor events print `{}`. A payload with `cursor_version` or a lowercase hook event name is registered as cursor, and the directory is the first workspace root when `cwd` is absent. — `plugin/cursor/hooks.json`, `plugin/scripts/registry-hook`
- Antigravity (`agy`) installs a real plugin from `plugin/antigravity`: `plugin.json` declares the bundled `agent-registry` skill, and the root `hooks.json` runs `ensure` on SessionStart, `ping` on PreInvocation, and `heartbeat` on Stop through the absolute `registry-hook` path. `agy plugin install` copies it to `~/.gemini/config/plugins/agent-registry`; the source template keeps a `__REGISTRY_HOOK__` placeholder that `plugin/antigravity/build.py stage` replaces. — `plugin/antigravity/plugin.json`, `plugin/antigravity/hooks.json`, `plugin/antigravity/build.py`
- DeepSeek Harness (`dsh`) has no `hooks.json`. A Cordis plugin `apply(ctx)` listens for `session/created` → `ensure`, `session/event` `user/message` → `ping`, `session/event` `turn/end` → `heartbeat`, and `session/disposed` → `end`, using `session.id` as the stable id. — `plugin/dsh/index.js`, `plugin/scripts/registry-hook`
- Cursor hook payloads do not carry a chat title. When `ensure` or `heartbeat` receives no `--title` for a cursor session, it reads the composer `name` from Cursor's `state.vscdb` and records that as `title` (not as `summary`). A changed name bypasses the heartbeat throttle. — `plugin/scripts/registry-hook`, `lifecycle._resolve_title`, `usage.cursor_composer_names`
- Claude hooks often omit `session_title` even when the jsonl has `customTitle` / `aiTitle`. When `ensure` or `heartbeat` receives no `--title` for a claude session, it reads the latest of those from `~/.claude/projects/*/<session_id>.jsonl`. — `lifecycle._resolve_title`, `usage.claude_session_title`
- A headless Claude or Codex run (ana autopilot, budget, rename helpers) often has no parent and no `session_title` in the hook payload. When those fields are empty, `ensure` or `heartbeat` uses `AGENT_REGISTRY_PARENT_SESSION` and `AGENT_REGISTRY_TITLE` from the environment for every host. A value in the payload wins. — `plugin/scripts/registry-hook`
- When a Claude `ensure` still has no parent, the CLI walks ancestor pids from its own process and sets the parent to the nearest listed session other than itself. A session wake (`AGENT_REGISTRY_WAKE`) does not. Already-registered rows are not walked. — `agent_registry.cli._parent_from_process`, `agent_registry.process_parent.match_parent`
- On a Claude Code or Codex `UserPromptSubmit`, `ping` prints `hookSpecificOutput.additionalContext` with the session's topic line from `topic-context`, before it sends the heartbeat so a slow daemon start cannot cut it off. A Claude `PreToolUse` ping prints nothing. — `plugin/scripts/registry-hook`
- Claude `ensure` appends the topic line to the SessionStart context. Cursor `ensure` prints it as `additional_context`; Cursor `ping` still prints only `{"continue":true}`, because `beforeSubmitPrompt` can't add context. — `plugin/scripts/registry-hook`
- `ping` sends `heartbeat --status working` (and `--model` when the payload has a model slug, including Cursor's `default`) and then exits. When that heartbeat says the session was never recorded, and the payload has a workspace, `ping` records it with `ensure` before exiting. A `stop` heartbeat does the same. — `plugin/scripts/registry-hook`
- `heartbeat` sends `heartbeat --status idle` and then runs `summarize`, except on Claude Code when a background task it started (`run_in_background` Bash, async subagent, or `Monitor`) is still in flight — then it sends `heartbeat --status waiting`. Claude Code's Stop hook input does not include background task state (only `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name`, `stop_hook_active`, `last_assistant_message`). Detection inspects the session transcript JSONL (after the current process's `startedAt` from `~/.claude/sessions/*.json`) for launched background Bash/subagent/`Monitor` tasks not yet closed by `<task-notification>` (terminal `<status>` or `[Monitor expired`), `TaskStop`, or Monitor timeout, and falls back to non-MCP/LSP/git-helper/hook child processes of the `claude` PID when the transcript is unavailable (and prunes OS-backed Bash/Monitor tasks when the live `claude` PID has no such child processes, e.g. killed from the UI). Where this can be wrong: a background subagent killed silently without a transcript notification stays `waiting` until the next turn or process restart; a `run_in_background` command that finishes just as Stop fires before `<task-notification>` is flushed stays `waiting` until the wakeup turn ends; and the child-process fallback misses in-process subagents and can false-positive on custom sidecar processes whose cmdlines do not look like MCP or LSP servers. Cursor, Codex, and Antigravity keep `idle` on Stop: Cursor shares one app process across tabs and tracks subagents as separate rows (`subagentStart`/`subagentStop`); Codex and Antigravity Stop payloads and hooks have no background-task ledger wired here. — `plugin/scripts/registry-hook`, `agent_registry.claude_tasks`
- `ensure`, `heartbeat`, and `end` call the CLI with `--type` set to the host. Claude also reads `~/.claude/sessions/<pid>.json` for the peer address and prints SessionStart context. — `plugin/scripts/registry-hook`
- `heartbeat` and `end` also run `summarize` for that session. The hook exits 0 when the CLI is missing or the command fails. — `plugin/scripts/registry-hook`
- Every `registry-hook` invocation appends one `debug` line (`msg=hook`) to the agent-registry log with `host`, `lifecycle` (`ensure`/`ping`/`heartbeat`/`end`), payload `hook` name when present, and `session`. Log failure never changes the hook exit. — `plugin/scripts/registry-hook`, `agent_registry.applog`
- User hooks that do not go through `registry-hook` can run `plugin/scripts/hook-log`, which writes the same `debug` line with `lifecycle=user-hook`. On a Claude/Codex/Cursor `SessionEnd` / `sessionEnd`, it also runs `agent-registry end` so a settings SessionEnd still unregisters when the plugin SessionEnd path was skipped. — `plugin/scripts/hook-log`
- The log file defaults to `~/.local/share/agent-registry/agent-registry.log` (override `AGENT_REGISTRY_LOG_PATH`). `AGENT_REGISTRY_LOG_LEVEL` filters lines (`debug` < `info` < `warning` < `error`); default is `debug`. CLI: `agent-registry log <level> <message> …`. — `agent_registry.applog`, `cli`

## Install

- `plugin/install` links `bin/agent-registry` into `~/.local/bin`, links the skill into `~/.claude/skills/agent-registry`, `~/.codex/skills/agent-registry`, and `~/.dsh/skills/agent-registry`, and removes a `tjdsneto-setup/bin/agent-registry` symlink when that symlink points at this repo. — `plugin/install`
- It enables the Claude Code plugin `agent-registry@agent-registry`, removes registry commands from `~/.claude/settings.json`, inserts `plugin/scripts/hook-log` on SessionStart, UserPromptSubmit, PreToolUse, Stop, and SessionEnd there, and records the marketplace. — `plugin/install`
- It points the six Cursor events at `plugin/scripts/registry-hook` and deletes `~/.cursor/hooks/agent-registry.sh`. — `plugin/install`
- It stages `plugin/antigravity` with absolute hook commands, runs `agy plugin install`, and removes the old `agent-registry` named hook from `~/.gemini/config/hooks.json` while keeping every other named hook. The source folder is never edited. — `plugin/install`, `plugin/antigravity/build.py`
- It writes a Cordis `insert` for `plugin/dsh/index.js` into `~/.dsh/profiles/desktop`, `tui`, `web`, and `headless` `cordis.patch.yml` (absolute entry-file path; a directory fails `ERR_UNSUPPORTED_DIR_IMPORT`, and `dsh plugin add` still needs pnpm). `desktop` is managed by the Electron app but its patch layer is still a plain file. — `plugin/install`, `plugin/dsh/README.md`
- It adds the Codex marketplace and enables `agent-registry@agent-registry` in `~/.codex/config.toml`, and writes the four Codex events into `~/.codex/hooks.json`. It does not write `com.tjdsneto.agent-registry.plist`. — `plugin/install`

## Skill

- Agents list before claiming work and update on a focus change. Hooks own ensure, heartbeat, and end. `registry_id` stays out of shared artifacts. — `plugin/skills/agent-registry/SKILL.md`

## Notes outside the behavior-line rule

- A trusted Codex session runs SessionStart, UserPromptSubmit, and Stop. SessionEnd clears the live row. Codex skips hooks until they are trusted, or the invocation passes `--dangerously-bypass-hook-trust`.
- Claude Code loads the plugin from `plugin/`. Codex and Cursor also read their user `hooks.json` files. Codex runs `.codex-plugin/hooks.json` from its plugin cache and does not run the Claude hook file.
