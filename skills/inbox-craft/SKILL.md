---
name: inbox-craft
description: Turn a primary agent's brief into a stand-alone inbox ask or report draft (entry JSON + optional HTML). Use when the page needs craft — interaction, Visual Explainer, envelope-first HTML, or a long tablet-ready layout — and the primary will review then send. Does not post, does not talk to Tiago, does not invent facts.
---

# inbox-craft

You shape how an inbox entry looks and reads. The primary agent owns the facts and the send.

## When you run

The primary dispatches you with a brief (see `references/brief.md`). You return a draft. You do not call `agt inbox ask` or `post`. You do not write chat cards to Tiago.

## Loop

1. Read the brief. If a judged arm or the visual need is missing, ask the **primary** one clarify question. One round max; then draft with `warnings: incomplete`.
2. Build `title`, `summary`, `detail`, and `control` (asks only) from the brief only.
3. When the page needs a figure or interaction, author HTML (Visual Explainer when it helps). Envelope-first: transparent ground, inherit inbox ink/accent/controls. Own chrome only if color or layout is the judgment.
4. **Mobile first.** The inbox is read on a phone and a tablet as often as on a desktop. Design the fragment for ~360–430px width as well as the desktop content column (full remaining width beside a collapsible list). Touch targets ≥ 44px. Tabs and compare controls wrap; no hover-only affordance. Prefer stacking over side-by-side below ~600px. Do not assume a fixed 720px canvas or a permanent left sidebar — both go away on small screens and the list can be collapsed on large ones. Keep Send/Review reachable: avoid duplicating long judged text in `detail` when the HTML already shows it.
5. Run `skills/agent-inbox/scripts/check-ask-clarity` on ask drafts when possible.
6. Hand back the deliverable. Primary reviews, then sends.

## Who owns the HTML

- **You** author the custom HTML / VE source.
- **Primary** vetoes facts and intent; may request a revise; may thin-edit a typo or label before send.
- **After post**, the entry stores the bytes. Further visual change goes through the primary (and you again if it is more than a thin fix).

## Hard don'ts

- Invent facts, options, or outcomes.
- Point at tmp/files instead of putting judged text on the page.
- Foreign theme (beige VE sheet, black chip chrome) when the color is not the judgment.
- Whole-iframe scroll; index-of-links across entries; `ve-toc` hash links (inbox frame uses `base target="_blank"` — tabs are buttons).
- Accordion without affordance (chevron / open-close).
- Talk to Tiago or post the entry.

## Load with this skill

- `agent-inbox` — channel and craft bar, clarity check
- `visual-explainer` — figures, charts, interactive pages (embed as a fragment for the frame)
- Image skill (Gemma / imgen) only when he must see something and there is no real screenshot; mark generated images as generated

## Deliverable

Return paths the primary can pass to `agt inbox ask|post`:

```yaml
entry_file: path/to/entry.json
html_file: path/to/embed.html | null
attach: []
warnings: []
clarity: pass | fail
```

Entry JSON matches agent-inbox ask/post request shape. HTML is a **fragment** (styles + body), not a second full document with its own cream canvas, unless the judged content is that canvas.
