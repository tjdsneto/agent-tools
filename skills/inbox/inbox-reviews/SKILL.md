---
name: inbox-reviews
description: Read the feedback Tiago left with Leave feedback on inbox asks/reports, summarize the points, triage with him (or propose), and file ana issues for the work that should follow. Use when he asks to pull inbox reviews, turn that feedback into issues, or have an agent scan those reviews and open issues. Not ana's issue-review workflow.
---

# inbox-reviews

This is **feedback on inbox entries**, not ana issue review.

When Tiago opens an ask or report and picks **Leave feedback** (in the Improve menu, or in the "…" menu when the entry has no Improve), the page saves how that entry read (worked / mixed / failed, optional tags, a note). That row is for later skill and product work. It does **not** wake the agent that filed the entry.

## Where it lives

Postgres database `agent_inbox` (default `localhost:5433`), table `reviews` — one row per entry. Fields: `verdict`, `note`, `tags` (`context`, `digest`, `visual-missing`, `visual-noise`, `channel`), timestamps. Also available on `agt inbox get ib-xxxx` as `entry.review` when present.

There is **no** public `agt inbox reviews` CLI. This skill reads through its script (or `get` on a known id).

## When to run

- He wants the points from Review feedback brought into chat.
- He wants to decide which of those points become work items.
- He asks an agent to scan inbox reviews and create issues.

## Read

```bash
# from agent-tools (or any cwd; script adds the inbox package path)
skills/inbox/inbox-reviews/scripts/list-reviews
skills/inbox/inbox-reviews/scripts/list-reviews --verdict failed --verdict mixed
skills/inbox/inbox-reviews/scripts/list-reviews --tag digest --tag context
```

Output is JSON. Each row includes `entry`, `url`, `title`, `verdict`, `tags`, `note`, `kind`, `project`.

## Triage (attended)

1. Run `list-reviews` (filter if he named a verdict/tag).
2. Summarize worth-keeping points: title, link, verdict/tags, note gist, **proposed fix** (craft skill, envelope UI, channel rule, etc.).
3. Long lists → `./tmp/` + link + three-line gist.
4. Ask which points become issues (cards, max two in chat). Defaults: `failed` / `mixed` with a real note → issue; empty `worked` → skip.
5. For accepted points, file an **ana** issue in the right project (`ana issue new …`) describing the inbox-entry feedback and the done criterion. That issue is *work to fix the inbox craft* — it is not “ana review”. GitHub only if he asks for a public ticket.

## Agent-led (“review the reviews”)

Same read. Group related notes. Propose a short list. Attended: wait for yes. Explicit “just file them”: open ana issues for every `failed` and every `mixed` with a note; skip empty `worked`; optionally post one inbox report summarizing what you filed (`agt inbox post --script inbox-reviews`).

Never invent a review. Never treat this as ana’s reviewer/verdict flow.

## Related

- Button that collects feedback: Review on the entry page.
- Craft of asks/reports: `inbox-craft`, `agent-inbox`.
