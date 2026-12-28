# Cursor Stop hook and Inbox experiment

This opt-in experiment follows the explicit per-conversation listener, short wait windows, and
Stop re-arm pattern from [cursor-chat-bridge's Stop hook at
`3ff20741cee33da15560d15c526e8908012864af`](https://github.com/udah1/cursor-chat-bridge/blob/3ff20741cee33da15560d15c526e8908012864af/hooks/bridge-stop.mjs).
It uses the existing `agt inbox poll` command and requires macOS or Linux with Python 3.11+.
[Cursor documents the Stop follow-up pattern in its agent guide](https://cursor.com/blog/agent-best-practices).

## Run in a disposable workspace

1. Point the experiment at a disposable Inbox database with no delivery daemon and no production
   entries. Use a local test DSN without credentials. The existing delivery daemon could otherwise
   race with the hook for the same answered entry.
2. Create a private runtime directory under the disposable workspace. Add the hook to that
   workspace's `.cursor/hooks.json`. Substitute absolute paths for both placeholders and use the
   worktree copy of `stop.py`.

   ```json
   {
     "version": 1,
     "hooks": {
       "stop": [
         {
           "command": "INBOX_CURSOR_EXPERIMENT_DIR='/absolute/runtime' python3 '/absolute/stop.py' 2>>'/absolute/runtime/stop.ndjson'",
           "timeout": 5,
           "loop_limit": 3
         }
       ]
     }
   }
   ```

3. For the exact Cursor conversation ID, create a disposable Inbox question with engine `cursor`
   and that session ID. Arm the listener by creating `<conversation-id>.json` in the runtime
   directory before recording an answer. These example timestamps are Unix seconds. Set fresh
   values for each experiment. Keep the marker unchanged while the hook is running.

   ```json
   {
     "active": true,
     "entry_id": "ib-demo",
     "armed_at": 1796679460,
     "deadline": 1796679466,
     "dsn": "host=localhost port=5433 dbname=agent_inbox_test"
   }
   ```

4. Use harmless answer and initial-turn markers. Each completed turn gets a polling window of
   up to two seconds. A window that ends before the total budget emits the harmless re-arm
   prompt. The final window exits without another turn. When an eligible answer is found, the
   hook creates a receipt before emitting the follow-up. This intentionally favors suppressing
   duplicate turns if Cursor exits between those two steps. A separate question needs a new entry
   and a fresh marker. Delete the marker to disarm, then remove the disposable workspace config,
   runtime, and test Inbox data after the process exits.

## Experiment result

See [CLI evidence](cli-evidence.md) for installed versions and the live matrices. On Cursor
Agent CLI `2026.12.15-99da7c2` and `2026.12.23-045d656`, project hooks load in `-p` mode
(`sessionEnd`, tool hooks) but **`stop` never fires**. An unattended interactive TUI in a PTY
does fire `stop`. The 2026-12-24 matrix records inactive, budget re-arm then exit, Inbox
unavailable, and duplicate-answer suppression from those live Stop events. See
[IDE evidence](ide-evidence.md) for the attended classic and Agents/Glass two-chat matrix. The
test suite covers the hook-to-Inbox integration against the test store, including a live no-answer
re-arm.
