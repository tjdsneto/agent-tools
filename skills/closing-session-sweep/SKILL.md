---
name: closing-session-sweep
description: Use when about to close, finish, or wrap up a work session. First recap the session — its intention, its topics, and what finished — then surface every loose end before stopping (uncommitted or unpushed changes this session made, running timers, held dev-env locks, stale agent-registry focus, unwritten handoffs, open todos, scratch files in ./tmp). Triggers include "prepare to close", "wrap up", "what's unfinished", "loose ends", "recap the session", and running before /end-session. Not for killing the process — that is end-session.
---

# Closing Session Sweep

## Overview

A session ends cleanly only when every loose end has an explicit decision. Before that decision, the sweep recaps the session: its intention, the topics under it, and what finished. Then two strict phases: **scan and report** (read-only, always first), then **dispose** — for each loose end the user chooses to **tie it now**, **save it for later**, or **ignore it**. You never act during the scan, and "save for later" routes to whatever that project actually uses, not a hardwired default.

## When to Use

- "Prepare to close", "wrap up", "I'm done for now", "what's unfinished", "any loose ends", before `/end-session`, before walking away.
- As the audit step inside a persona's `wrap` mode (Karen, Pedro, etc.).

**When NOT to use:** `end-session` kills the OS process — run this sweep *before* that, never instead of it. Not for routine mid-task note-taking.

## Phase 1 — Scan and report (read-only)

Run every check below, then report what you found. **Do not act on anything in this phase.**

| Category | Check | Flag when |
|---|---|---|
| **Git state** | `git status --porcelain` | a file **this session** created, edited, or staged is still uncommitted, and that change belongs to this session's work |
| | `git log @{upstream}..HEAD --oneline 2>/dev/null` (else `git log origin/$(git branch --show-current)..HEAD --oneline`) | a commit **this session** made is unpushed, and it belongs to this session's work |
| **Work tracking** | `gtr list --running` | a GoFlow timer is still running |
| | current TodoWrite list | any `pending` / `in_progress` todo left |
| | footer items / ideas raised this session | surfaced but never captured anywhere |
| **Coordination locks** | `dev-env status` | a main-dir claim or queue entry is held by *this* session id |
| | `agent-registry self …` then `agent-registry status` | focus/status left stale and misleading to peers (hooks unregister on exit, but a wrong focus string lingers) |
| **Session** | `agt registry topics` | a topic other than the intent is still `open` |
| **Continuity + scratch** | in-flight multi-step work | task unfinished and no handoff written |
| | `ls -la ./tmp/ 2>/dev/null` | scratch / review artifacts worth keeping or cleaning |
| | `gh pr list --author @me` (as needed) | a PR you touched this session awaits your action |

### Git changes — only what this session owns

The git commands are the scan, not the loose-end list. A dirty tree is normal. Flag a change only when both are true:

- This session made it. A file this session created, edited, or staged, or a commit this session created. You know that from what you did in this chat. There is no snapshot of the tree at session start.
- It belongs to this session's work: it serves the intention or a topic in the recap.

Leave out a dirty file or an unpushed commit that was already there, that the user or another session made, or that you are not sure is yours. Do not list it, and do not offer to commit or push it. If nothing this session still has uncommitted or unpushed, git contributes no loose ends.

When he says to tie a commit, stage only the files named in that loose end.

### Session recap — before the loose ends

Run `agt registry topics` for this session (no flags). It prints JSON: `intent` (the session's intention, `{title}` or null) and `topics` (every record it touched, in order, each with `title`, `status`, and `notes`). Status is `open`, `done`, `parked`, or `forked`. A note with `event` `note` is a session note: `kind` is `done`, `discussed`, or `decided`, and `text` is the sentence. Any other note is inbox activity. Leave those out of the recap.

Print the recap as markdown, then the loose-end table. Copy titles and note text as recorded. There is no line cap: print every topic and every session note. A heading is a heading, a label is bold, and two or more notes of one kind are a bullet list.

```markdown
## Session recap

**Intent:** Ship the journeys refactor

**Decided:** The split keeps the old URLs.

### Plan the split — **done**

**Discussed:** The includes move is the risky part.

**Completed:** The split is planned.

### Move the includes — **done**

**Completed:**
- The includes moved.
- The old imports still resolve.

### Write the migration note — **open**

**Discussed:** The note should name the old paths.
```

- **Intent** — a `## Session recap` heading, then `**Intent:**` and `intent.title`, then that record's session notes (the topic whose id is the intent's). If the intent is null, or the command fails because this session has no registry identity: `**Intent:** none recorded`, then what this chat was for, discussed, decided, and finished, in the same shape. Do not invent any of it.
- **Topics** — each topic other than the intent, in order, as `### <title> — **<status>**`, then its session notes. If there are none: say so in one line, then the threads this chat actually covered, in the same shape.
- **Notes** — under the record they belong to, in the order they were written. `discussed` under `**Discussed:**`, `decided` under `**Decided:**`, `done` under `**Completed:**`. One note stays on the label's line. Two or more of the same kind become a bullet list under the label. Omit a label that has nothing under it. A topic whose status is `done` and that has no `done` note still gets `**Completed:**` and its title.

The recap is a report. It is not numbered and not a decision. A topic that is still `open`, and is not the intent, also goes in the loose-end table. Parked and forked topics stay in the recap only.

### Report format — one numbered table, Suggested column

Present every loose end in a **single numbered table**, not grouped prose. The number is what the user replies with. Columns: `#` | `Loose end` | `Suggested`. Keep each loose-end cell to the specific fact (what, and the one detail that decides it); keep the suggestion to a few words naming the disposition.

```
Loose ends — your call per item (tie now / save / ignore):

| # | Loose end                                                        | Suggested              |
|---|------------------------------------------------------------------|------------------------|
| 1 | includes/journey.php still uncommitted (this session's refactor) | Tie now — commit       |
| 2 | 2 commits this session made on tn/fix/foo, not pushed            | Tie now — push         |
| 3 | GoFlow timer "Review PR #2393" still running (1h12m)             | Tie now — offer stop   |
| 4 | dev-env claim on local-backend held by this session             | Tie now — release      |
| 5 | tmp/review-notes.md (PR review scratch)                          | Save → file as issue   |
| 6 | half-drafted idea for a batch-dial helper                        | Ignore (or park)       |
| 7 | topic "Write the migration note" still open                      | Save → handoff         |

Tell me which to tie, save, or drop — or "tie 1-3, ignore rest" and I'll run it.
```

Close the report with that one-line prompt so the user can answer by number in shorthand (`tie 1-4`, `save 5`, `ignore rest`). Only then move to Phase 2.

## Phase 2 — Dispose (only on the user's per-item choice)

For each reported item the user picks one:

- **Tie now** — do it: commit, push, release the lock, write the handoff, delete the tmp file. (Timers are the exception — see mistakes.)
- **Save for later** — capture it so it survives the close. **Route per project** (below).
- **Ignore** — drop it, and say plainly that you dropped it.

### Routing "save for later" — detect the project's own mechanism first

Do **not** default to the global `parked-ideas`/`tray`. Detect what *this* repo uses, in order, and use the first that applies:

1. **Ana project** — if `.ana/` exists, file it as an ana issue with `ana issue new` (the `ana-project` skill has the format). `.ana/todo.md` is retired: never add to it, even when an older project still has one, and do not create a root `todo.md` or `todos.md`.
2. **Project-specific skill** — scan `.claude/skills/` and the repo's `CLAUDE.md`/`AGENTS.md` for an issue-filing, parking, or journaling skill. Use it.
3. **GitHub-backed repo** — "save" may mean file an issue: a `create-issue` skill if present, else `gh issue create`.
4. **File-based issue/todo system** — an `issues/` dir of MD files, or another backlog file the repo documents. Append there in that repo's format.
5. **Project journal** — a `JOURNAL.md` or repo journal convention. Write there.
6. **Globals, only if none of the above fit** — `parked-ideas` (idea/thread), `tray add` (actionable follow-up), `journal` skill (narrative), `handoff` / `fresh-continuation` (resume in-flight work).

Disposition → mechanism, once the project's flavor is known:

| Loose end | Save-for-later target |
|---|---|
| Unfinished thought / idea thread | project park → else `parked-ideas` |
| Actionable follow-up / bug | project issue system / `create-issue` / `gh issue create` → else `tray add` |
| Record of what happened | project journal / `journal` skill → else the running GoFlow timer note |
| In-flight work to resume next session | `handoff` skill (write) or `fresh-continuation` |

## Common Mistakes

- **Acting during the scan.** Phase 1 is read-only. The user decides every disposition.
- **Flagging the whole dirty tree.** Other uncommitted files and older unpushed commits are not this session's. Leave them out. A commit you tie stages only the files in that loose end.
- **Defaulting to global park/tray** when the repo has its own issue or journal system — the whole point is to detect and honor the project's mechanism.
- **Treating "wrap up" as `end-session`** and killing the process before the sweep even runs.
- **Auto-stopping the GoFlow timer as a "tie".** The global rule is never stop a timer unless explicitly asked. For a running timer, "tie now" means *offer* to stop — do not stop it yourself.
- **Leaving a coordination lock held.** A dev-env claim you don't release blocks the queue after you're gone; a stale agent-registry focus misleads peers. Surface both even when everything else is clean.
- **Numbering the recap, capping it, or asking him to confirm it.** The recap is a report, as long as the notes are. Only the loose-end table is a decision.
- **Treating the intent's open status as unfinished work.** The intention stays open for the life of the session. Flag a topic that is still open; do not flag the intent itself.
- **Printing the recap as plain labels.** It is markdown: a heading per topic, a bold label per kind, a bullet list when a kind has more than one note.
- **Paraphrasing recorded titles or notes, or inventing a finish.** Copy them. A Completed line is a `done` note, or the title of a topic marked done that has none.
- **Putting inbox questions in the recap.** Asked, posted, answered and closed notes are not what was discussed or decided. Leave them out.
