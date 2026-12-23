---
name: session-search
description: Search across Claude Code, Cursor, and Codex session transcripts by keyword, tool name, or host. Use when Tiago asks "which session talked about X", "find sessions that used tool Y", "search transcripts for Z", or needs ad-hoc cross-session transcript lookup. Read-only.
user-invocable: true
argument-hint: "[query] [--tool TOOL] [--host HOST] [--source claude,cursor,codex] [--json]"
---

# session-search

Cross-session transcript lookup by **keyword**, **tool**, or **host** across Claude Code, Cursor, and Codex transcripts. Read-only.

Cursor search walks both jsonl stores: classic and CLI under `~/.cursor/projects/`, Agents under `~/.grok/agent-host-daemon/projects/`. When the registry recorded a kind, a later same-id file in another store is skipped. Each hit prints the path it used. Grok session sqlite, CLI chats sqlite, and the composer database are not opened; the command says so.

```bash
agt sessions search "keyword" [--tool Bash] [--host <host>] [--source claude,cursor,codex] [--project <name>] [--days 30] [--top 20] [--json]
```

The `session-search` shim on PATH runs the same thing.

## When to reach for it

- "Find the session where we debugged X" (keyword search across messages, tool inputs, and tool outputs).
- "Which sessions called tool Y?" (`--tool <name>`, repeatable or comma-separated; matches normalized tool names like `Bash` as well as raw names like Cursor `Shell`).
- "Filter sessions by host" (`--host <name>` matches the transcript's `host` field when present; sessions missing `host` are skipped when `--host` is set and kept with `-` otherwise).
- Searching a specific directory or single transcript file (`--path <dir|file>`).

## Options

- `[query]` — keyword or `--regex` pattern (case-insensitive by default; `--case-sensitive` for exact case). Optional when `--tool`, `--host`, or `--project` is given.
- `--tool TOOL` — filter to sessions that invoked `TOOL` (e.g. `Bash`, `Read`, `Edit`, `Shell`).
- `--host HOST` — filter to sessions whose transcript carries `host = HOST` (when the `host` field exists on the transcript).
- `--source LIST` — comma-separated subset of `claude,cursor,codex` (default: all three).
- `--project NAME` — filter by project name (worktrees folded into their repo).
- `--days N` — limit to transcripts modified in the last N days (`0` = all, default `0`).
- `--top N` / `--limit N` — max sessions to return (default `20`, `0` = all).
- `--json` — emit `{query, filters, sessions[]}` with redacted snippets.

## Related

- `session-locate` (`agt sessions locate <path|branch|sha>`) — attributes a directory, branch, or commit SHA via each line's `cwd` field (prefer it over keyword-grepping paths or branch names).
- `agt sessions transcript <id>` — opens the Cursor transcript store for that id's recorded kind and prints the path.
- `glue-miner` (`agt glue scan`) — aggregates **recurring** glue code, retries, and hook/denial blocks across sessions. Ad-hoc transcript lookup is out of scope for `glue-miner` and belongs here.
