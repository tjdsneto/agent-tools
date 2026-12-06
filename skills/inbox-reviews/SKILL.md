---
name: inbox-reviews
description: Read inbox entry reviews from Postgres, triage the points with Tiago (or propose them), and file ana issues for the ones that should become work. Use when he asks to pull reviews, turn Review feedback into issues, or have an agent scan reviews and open issues.
---

# inbox-reviews

Reviews are how Tiago marks how an inbox ask or report read. They live in the **Postgres** database `agent_inbox` (default `localhost:5433`), table `reviews` — one row per entry (`entry_id` PK, FK to `entries`, cascade delete). Columns: `verdict` (`worked` | `mixed` | `failed`), `note`, `tags` (jsonb), timestamps. Saving a review does **not** write an events row and does **not** wake the asking agent.

Tags (UI → store): `context`, `digest`, `visual-missing`, `visual-noise`, `channel`.

## When to run

- He asks where reviews are, or to pull what was reviewed.
- He wants to decide which review points become issues.
- He asks an agent to scan reviews and create issues (attended with cards, or unattended with a clear “file these” brief).

## Read

```bash
agt inbox reviews --json
agt inbox reviews --verdict failed --verdict mixed --json
agt inbox reviews --tag digest --tag context --json
agt inbox get ib-xxxx   # includes entry.review when present
```

Default text table is for a glance; triage uses `--json`.

## Triage (attended)

1. Load this skill. Run `agt inbox reviews --json` (filter as needed).
2. For each row worth discussing, one short point: entry title + id/url, verdict, tags, note gist, and a **proposed fix** (skill edit, inbox UI, craft recipe, channel rule, etc.).
3. Put long lists in `./tmp/` and give the link + a three-line gist.
4. Ask him which points become issues (decision cards, at most two; rest in inbox or the tmp file). Recommended defaults: `failed` and `mixed` with a concrete note → issue; bare `worked` with empty note → skip; `worked` with a useful note → optional polish issue.
5. For each accepted point, file an **ana** issue in the right project (agent-tools or the entry’s project): `ana issue new <slug> "<title>"`. Put the review note, entry url, verdict/tags, and a done criterion in the issue body. Do **not** open a GitHub issue unless he asks for a public ticket.
6. Record chat answers with `agt inbox answer` when the decision was an inbox ask.

## Agent-led (he asked you to review the reviews)

Same read step. Then:

1. Group related notes (same tag / same skill surface) so you do not open five issues for one recipe gap.
2. Propose a short list: each item title, why, suggested project, suggested assignee (`worker` when ready for the queue).
3. **Attended:** show the list and wait for yes / edit / drop (cards). After yes, file the ana issues.
4. **Unattended / explicit “just file them”:** file ana issues for every `failed` and every `mixed` with a non-empty note; skip empty `worked`; post one inbox report summarizing what you filed (`agt inbox post --script inbox-reviews`).

Never invent a review that is not in the table. Never wake askers by “fixing” a review.

## Related

- Collecting a review: the Review button on an entry (web).
- Craft of asks/reports: `inbox-craft` / `agent-inbox`.
- Channel rules: `conversation`.
