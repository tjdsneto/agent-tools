---
name: end-session
description: Terminate the current Claude Code process (and optionally the terminal) with SIGTERM. In Cursor there is no per-chat process to kill — say so and leave the chat open. Destructive and unrecoverable — use ONLY on an unambiguous request to close/quit/exit the session ("end the session", "close this", "kill this session", "/end-session"). Do NOT use for "wrap up", "we're done", "that's all", or "goodbye" — those mean save state, not kill the process; route them to handoff, journal, karen wrap, or work-management instead.
user-invocable: true
argument-hint: "[--terminal]"
---

# End Session

Ends the current Claude Code session by killing its process. If `--terminal` is passed, also kills the terminal session.

In Cursor, do not kill anything. A Cursor chat is not its own OS process. Say that plainly, and leave the chat open. The person can archive or close it in the Agents window.

## In Cursor

Checked on 2026-12-20 in a Cursor Agents chat:

- The shell's ancestor is the shared `grok-agents` process, not a process for this chat alone. The Claude recipe (`kill` the parent of the shell) would signal that shared host.
- `agent --help` lists resume, list, create-chat, and persist. It has no close or archive command for the current chat.
- `agent persist list` reported no persist sessions. `agent persist stop` only stops a CLI persist session, which this chat is not.
So there is no supported command this skill can run to close a live Cursor chat. Do not invent one: do not edit Cursor's chat database, and do not kill `grok-agents` or the editor.

If the user asked to end the Cursor session: say the chat stays open, that they can archive it in the Agents sidebar, and stop.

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

In Cursor, the same phrases still do **not** mean kill a process. Follow **In Cursor** above.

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
2. If this is Cursor, follow **In Cursor** and stop. Do not run the kill commands.
3. Offer to stop a running GoFlow timer first (`gtr list --json`); a killed process leaves it running.
4. Run the appropriate kill command via Bash.
5. (No response needed after — the process will be gone.)
