---
name: parked-ideas
description: Park a session thread/idea for later, and recall parked ideas by topic or timeframe. Use when the user says "park this", "park this thread/idea", "add this to the parking lot", "what did we park about X", "remember that thing we parked", "clean up the parking lot", or "bury that one". Backed by the `park` CLI (`agt park`), which keeps the store in its home folder.
user-invocable: true
argument-hint: "[park|recall|bury]"
---

# Parked Ideas

A two-tier store for session threads the user wants to step away from without losing:

- **Parking lot**: active, deliberately small. Threads parked on purpose.
- **Graveyard**: deeper archive for stale parked ideas (never deleted).

Recall is always started by the user; there is no active resurfacing. The `park` CLI owns the JSON; this skill handles summarizing, detecting context, and fuzzy recall. Run `park --help` for the full command surface. `park` and `agt park` are the same command.

The store is `parked-ideas.json` in the park home folder: `$AGT_PARK_HOME`, default `${XDG_CONFIG_HOME:-~/.config}/agent-tools/park` (`PARK_STORE` overrides the whole file path). It needs no setup: the first `park add` creates it. If a read prints `park: no store at … yet`, nothing has been parked under that home; say so and name the path rather than reporting an empty lot as fact when the user expected entries.

## Park it

Triggers: "park this", "park this thread/idea", "add this to the parking lot".

1. **Session ID:** take this session's id from the harness. Claude Code shows it in the injected session context ("This chat session's ID is: <uuid>") and sets `CLAUDE_CODE_SESSION_ID`; Cursor sets `CURSOR_CONVERSATION_ID`, Codex `CODEX_THREAD_ID`, Antigravity `AGY_CONVERSATION_ID`, DeepSeek Harness `DSH_SESSION_ID`. Do not guess: if none is visible, ask.
2. **Working context (best-effort, all optional):**
   - `cwd`: `pwd`
   - `branch`: `git rev-parse --abbrev-ref HEAD 2>/dev/null`
   - `repo`: `git remote get-url origin 2>/dev/null` (reduce to an `org/repo` slug)
   - `pr`: `gh pr view --json url -q .url 2>/dev/null` (empty if none)
   Skip any that fail; they are nullable.
3. **Generate** a short `title`, a 2–4 sentence `summary` (what the thread was about + *why it is being parked* + the next step), and 3–6 `keywords` (comma-separated topic tags).
4. **Show the user the drafted entry** and ask whether to add a `--note`. Wait for confirmation.
5. **Call the CLI** (omit flags you could not detect):

   ```bash
   park add --session "<uuid>" \
     --title "<title>" \
     --summary "<summary>" \
     --keywords "kw1,kw2,kw3" \
     --project "<repo-or-dir-name>" \
     --cwd "<pwd>" \
     --branch "<branch>" \
     --pr "<pr-url>" \
     --repo "<org/repo>" \
     --note "<optional note>"
   ```

   Outside Claude Code, put the harness in the note (for example `harness: codex`) so recall can name the right resume command.

6. Report back the id the CLI printed (`Parked <id>: <title>`). Re-parking the same session updates its entry rather than duplicating.

## Recall

Triggers: "what did we park about X?", "remember that thing we parked a few days ago".

1. **Topic cue** → `park search <terms> --json`. If nothing relevant comes back, retry with `--all` to reach the graveyard.
2. **Purely temporal cue** ("a few days ago") → `park list --json` (add `--all` if needed) and reason over `parkedAt`.
3. **Rank** the candidates by how well they fit the user's description/timeframe. Present the top few with: title, one-line summary, age, and how to pick it back up: the resume command of the harness that ran the session (Claude Code: `claude --resume <sessionId>`; it works only on the machine where the session ran), plus the PR/branch links if present.
4. If nothing matches, say so plainly rather than guessing.

## Bury / gardening

Triggers: "clean up the parking lot", "bury that one".

1. Run `park list` and surface the entries flagged `⚠ stale — graveyard candidate`.
2. Confirm which ones the user wants to move, then `park bury <id>` each. **Never bury automatically.**
3. To restore something: `park unpark <id>`.

## Adjusting the stale threshold

Default is 30 days. `park config staleDays <N>` sets a new persistent default; `park list --stale-days <N>` is a one-off override.
