---
name: end-session
description: Terminate the current Claude Code process (and optionally the terminal) with SIGTERM. In a Cursor CLI chat, SIGTERM that chat's own agent process. In a Cursor IDE or Agents chat there is no per-chat process — say so and leave the chat open. Destructive and unrecoverable — use ONLY on an unambiguous request to close/quit/exit the session ("end the session", "close this", "kill this session", "/end-session"). Do NOT use for "wrap up", "we're done", "that's all", or "goodbye" — those mean save state, not kill the process; route them to handoff, journal, karen wrap, or work-management instead.
user-invocable: true
argument-hint: "[--terminal]"
---

# End Session

Ends the current Claude Code session by killing its process. If `--terminal` is passed, also kills the terminal session.

Cursor is two surfaces. A CLI chat is its own `agent` process; end that process. An IDE or Agents-window chat has no process of its own; do not kill the editor or a shared host.

## In Cursor

`agent --help` on 2026.12.15-99da7c2 lists `resume`, `ls`, `create-chat`, and `persist`. The command is `ls`, not `list`. There is no close or archive command. `agent persist list` reported no persist sessions. `agent persist stop` only stops a named persist session.

Walk the shell's ancestors. Do not print full process arguments: some Cursor worker hosts carry secrets on the command line.

```bash
# Print the CLI chat's agent pid, or nothing when this is an IDE/Agents chat.
pid=$$
agent_pid=""
while [ -n "$pid" ] && [ "$pid" -gt 1 ]; do
  args=$(ps -p "$pid" -o args=)
  argv0=${args%% *}
  name=${argv0##*/}
  case " $args " in
    *" worker "*|*"worker-server"*) ;;
    *)
      if [ "$name" = "agent" ] || [ "$name" = "cursor-agent" ]; then
        agent_pid=$pid
        break
      fi
      ;;
  esac
  pid=$(ps -p "$pid" -o ppid= | tr -d ' ')
done
printf '%s\n' "$agent_pid"
```

### CLI chat (an `agent` or `cursor-agent` ancestor that is not a worker host)

Checked on 2026-12-21 in a headless `agent --print` run: the shell's ancestor was that chat's own `agent` process (pid 31223), and the live registry row for the same conversation recorded that pid. A dry-run of the walk above named pid 31223 and did not signal it.

On an unambiguous end request, SIGTERM that pid, the same way Claude Code is ended. Do not SIGTERM a `cursor-agent worker` host, `worker-server`, `grok-agents`, or Cursor.app. `--terminal` is Claude-only; do not kill the parent terminal.

```bash
kill -TERM "$agent_pid"
```

### IDE or Agents-window chat (no `agent` / `cursor-agent` ancestor)

Checked on 2026-12-21: two live IDE Cursor chats on the registry board had `pid` null. Those chats are not their own OS process. The Claude recipe (`kill` the parent of the shell) would signal the editor or a shared host.

Say the chat stays open, that the person can archive it in the Agents sidebar, and stop. Do not edit Cursor's chat database. Do not invent a close command.

## How it works (Claude Code)

The current Claude Code PID is the parent of the bash subprocess. Find it and send SIGTERM:

```bash
# Find claude PID (parent of this bash process)
CLAUDE_PID=$(ps -o ppid= -p $$ | tr -d ' ')
kill -TERM $CLAUDE_PID
```

To also kill the terminal (the parent of the claude process):

```bash
CLAUDE_PID=$(ps -o ppid= -p $$ | tr -d ' ')
TERMINAL_PID=$(ps -o ppid= -p $CLAUDE_PID | tr -d ' ')
kill -TERM $CLAUDE_PID $TERMINAL_PID
```

## When to use

Only on an **unambiguous request to terminate the process** — the user wants this window gone:

- "end the session", "close this", "kill this session", "quit", "exit", "/end-session"

This is destructive and unrecoverable: the transcript stops mid-turn and anything unsaved is
lost. Never use it speculatively, and never as the closing move of a task unless asked.

In a Cursor IDE or Agents chat, the same phrases still do **not** mean kill a process. Follow **In Cursor** above. In a Cursor CLI chat, they mean SIGTERM that chat's `agent` process.

## When NOT to use — "wrapping up" is not "kill the process"

Several phrases *sound* terminal but mean **save state**, not exit. They belong elsewhere:

| The user says | They want | Use instead |
|---|---|---|
| "wrap up", "wrap this up" | day/week close-out over Tray + GoFlow | `karen` (wrap mode) / `work-management` |
| "we're done", "that's all", "goodbye" | acknowledgement, maybe a timer stop | offer `gtr stop` (`goflow-work-session`); do nothing else |
| "hand this off", "save context for later", "wrap up for the next agent" | rich resumable boot for later / next agent | `/handoff:handoff` |
| "fresh continuation", "continue in a fresh session", "context full keep going" | slim boot + resume cmd for immediate clean continue | `fresh-continuation` |
| "log what we did", "journal this" | durable dated record | `journal` |
| "park this" | step away from a thread without losing it | `parked-ideas` |

If the phrasing is one of those, do **not** kill anything — even when the user also sounds
finished. When both readings are live ("ok we're done here, close it out"), ask which they mean
in one line. A wrong guess here destroys the session; a wrong guess the other way costs a
sentence.

## Steps

1. Confirm intent if there's **any** doubt — see the table above.
2. If this is Cursor, follow **In Cursor**. On a CLI chat, SIGTERM that chat's agent process. On an IDE or Agents chat, say it stays open and stop.
3. Offer to stop a running GoFlow timer first (`gtr list --json`); a killed process leaves it running.
4. Run the appropriate kill command via Bash.
5. (No response needed after — the process will be gone.)
