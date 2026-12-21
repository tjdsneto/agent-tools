---
name: session-review
description: Analyse a Claude Code or Cursor session transcript for tool usage. Surfaces redundant reads, excessive tool calls, and, on Claude, context injection events. Works on the current session or any archived session.
user-invocable: true
argument-hint: "[--timeline] [session-id-or-keyword]"
---

# Session Review

Analyse a transcript to spot excessive tool calls, redundant reads, and context injection bloat. Cursor transcripts contribute tool calls and repeated reads. Claude transcripts also contribute hook and context-injection events.

## Script

```
agt sessions review <transcript.jsonl>
agt sessions review <cursor-session-id>
agt sessions review <transcript.jsonl> --timeline
```

A Cursor session id is resolved through the recorded chat kind. The command prints the path it opened. A path that belongs to a later same-id store is refused.

## Current session

In Claude Code, the current transcript path is in the `system-reminder` context injected at the top of each turn:

```
The transcript for this session is stored at: /Users/tjdsneto/.claude/projects/.../<session-id>.jsonl
```

In Cursor, the current chat id is `CURSOR_CONVERSATION_ID`. Resolve the path with the recorded chat kind, then review that file:

```
agt sessions transcript <id>
```

That command prints the path it used. Classic chats live under `~/.cursor/projects/`, Agents chats under `~/.grok/agent-host-daemon/projects/`, and CLI chats under `~/.cursor/chats/` plus a project jsonl. A later same-id file in another store is not the original history.

Then run:

```bash
agt sessions review <transcript-path>
```

## Past session

Claude Code: `agt sessions list | grep <keyword>`, then pass the `.jsonl` path.

Cursor: `agt sessions search --source cursor <keyword>` prints matching session ids and the path it used. `agt sessions review <id>` opens that store.

Then run the review script on that file or id.

## Interpreting output

After running the script, read the output and:

1. **WARNINGS** — surface each one with a one-line suggestion:
   - "Read `.claude/settings.json` called 3x — assign its content to a variable on first read"
   - "Hook `rename-claude-sessions` exited 1 — check the script for errors"

2. **TOOL USAGE** — if Bash dominates (>50% of calls), check BASH COMMANDS for repeated patterns that could be collapsed into a single invocation.

3. **READ FILES** — any ⚠ file is a candidate for caching in a variable instead of re-reading.

4. **CONTEXT INJECTIONS** — high `hook_success` counts are normal; high `task_reminder` counts (>5) mean TodoWrite/TaskUpdate are firing frequently.

Do not attempt to fix inefficiencies automatically — only report and suggest.
