---
name: audit-skill
description: Audit one skill (or agent/command prompt) for coherence drift and rewrite it into a coherent whole — detects contradictions, duplicated rules, insertion-scar step numbering, dangling cross-references, and bulk that belongs in references/. Proposes a diff for approval; never auto-applies. Use when a skill has grown by accretion and reads like a pile of appended features rather than one instruction, or before relying on a skill that has not been consolidated in a long time.
---

# Audit Skill

## Overview

Skills grow by append. Each addition is individually correct, nobody ever goes back, and the file
becomes a sediment of features instead of one coherent instruction. This skill finds that drift in a
single skill and rewrites it — **preserving every behavioral rule**, which is the whole difficulty.

## When to Use

- A skill has grown large and nobody has consolidated it (check the grow/shrink history — Step 2)
- Step numbers have decimals (`Step 1.5`, `4.2`) or are out of order — insertion scars
- Two parts of a skill seem to say different things
- Before trusting a skill you're about to lean on heavily
- User asks to "polish", "clean up", "audit", or "consolidate" a skill

**Scope: one skill *audited* per run — referrer updates travel with it.** Auditing several at once
produces a diff nobody can review. But a renumber that breaks another file's reference is not a second
audit, it is the first one finishing: Step 3 fixes every referrer it breaks, in the same commit. The
guarantee is that only one skill is *rewritten*, never that only one file is *touched* — a reader who
reads it the stricter way is exactly the reader who renumbers and leaves the referrers stale, which is
the silent failure Step 3 exists to prevent.

## The Risk This Skill Must Not Cause

**A PR description is a record. A skill is executable instruction.** If a consolidation drops a
guardrail — `cd -P` on a `${BASH_SOURCE}` walk, "do NOT read `diff.patch`", a severity threshold, an
exemption clause — you do not get a worse document. You get **silently wrong agent behavior**, with no
error and no test to catch it.

Every rule in this skill exists to make that outcome impossible:

1. **Inventory the rules before touching a single line** (Step 1). The inventory is the contract.
2. **Prove every rule survives** (Step 5). Mechanical, not vibes.
3. **Propose only** (Step 4). A human approves the diff. Never auto-apply.

If you cannot complete Step 1 for a skill, do not rewrite it. Report the findings and stop.

## Two Kinds of Drift — treat them differently

| | What it is | Cost | Fix |
|---|---|---|---|
| **Semantic** | Two places state the same rule with **different** thresholds, orderings, or exemptions | Real. An agent picks one arbitrarily, so behavior is nondeterministic | Always fix — this is the point of the audit |
| **Structural** | Decimal step numbers, out-of-order sections, bulk in the wrong file | Cosmetic *unless* something references it | Fix only with a cross-reference sweep (Step 3) |

**Semantic contradictions are the reason to run this skill.** Structural tidying is a bonus and
carries the renumbering trap below — never let it become the main event.

## Core Workflow

### Step 1: Inventory the rules (do this first, always)

Read the skill and every file in its `references/`. Extract **every behavioral directive** into a
numbered list. A directive is anything that changes what an agent does:

- `MUST` / `NEVER` / `always` / `do not` statements
- Numeric thresholds, caps, limits, counts, severities
- Exemptions and conditionals ("skip for Refactor/Chore", "only when the branch is checked out")
- Tool constraints ("use `git difftool`, never `diff`")
- Ordering requirements ("this step runs BEFORE diff analysis on purpose")
- Output format contracts (markers like `<!-- create-pr-skill -->`, JSON shapes, file paths)

Create the working directory first, then write the inventory into it — this is the workflow's first
write, and the only other `mkdir -p` lives in the reference file that Step 2 loads:

```bash
S=create-pr; mkdir -p "tmp/audit-skill-$S"
```

One rule per line in `tmp/audit-skill-<name>/rule-inventory.md`, with its source line number.

**Rules that state *why* they exist are the highest-risk to lose** — an explanatory clause reads like
prose and gets "tightened" away, taking the reason with it. Flag those: a rule whose rationale is
recorded is a rule someone already got wrong once.

### Step 2: Static findings

The recipes and the commands in this file assume the skill lives at `.claude/skills/<name>/` in the
repo root. For another layout (`.cursor/skills/`, `.agents/skills/`, a repo's own `skills/`), set `F` to
the skill's `SKILL.md` and read `.claude/skills` as that folder throughout.

Run the detections in [`references/detection-recipes.md`](./references/detection-recipes.md). It covers:
consolidation history, insertion-scar numbering, inbound cross-references, duplicated and contradictory
rules, dangling internal references, orphaned `references/` files, extraction candidates, duplicate field
labels with divergent value sets, **unresolved placeholders in executable code blocks**, and history
narration.

Run recipe 7 over the **artifacts the skill produces** (its templates) as well as the skill itself — a
label collision usually lives in the output, not in the prose describing it.

Record findings in `tmp/audit-skill-<name>/findings.md`, **semantic first**.

### Step 3: Cross-reference integrity (before proposing any renumbering)

**Step numbers are an interface.** Other skills, commands, and agents reference them by number — and a
stale reference fails *silently*: a command that says "run create-pr Step 1.5" doesn't error when that
becomes Step 2, it just sends the agent to the wrong place.

Find inbound references before changing any heading (recipe 3 in the reference file). Then:

| Inbound references | Action |
|---|---|
| None | Renumber freely |
| Some, all in this repo | Renumber **and** update every referrer in the same commit — list them in the proposal |
| Some, across sync namespaces (`.claude/skills` ↔ `.claude/agents` ↔ `.claude/commands`) | Prefer **leaving the numbering alone**. Add stable anchors instead and migrate referrers separately |

**When in doubt, don't renumber.** Ugly-but-referenced beats tidy-but-broken.

### Step 4: Propose (never apply)

Write the rewrite to `tmp/audit-skill-<name>/proposed-SKILL.md` and show the diff — same `S=` convention
as [`references/detection-recipes.md`](./references/detection-recipes.md), so nothing in the block needs
substituting by hand:

```bash
S=create-pr                      # the skill under audit — set this to the one you are auditing
git difftool --no-index ".claude/skills/$S/SKILL.md" "tmp/audit-skill-$S/proposed-SKILL.md"
```

Present with the findings that motivated each change. State explicitly:

- Which **semantic contradictions** were resolved, and **which way you resolved them** — this is a
  behavior decision, not an editorial one, so the human must see the choice. If two thresholds
  conflict and you cannot tell which is intended, **ask**; do not pick the newer one by default.
- What moved to `references/` (nothing deleted)
- Whether numbering changed, and every referrer updated with it

### Step 5: Prove rule preservation

For every rule in the Step 1 inventory, locate it in the proposal and mark:

- **`kept`** — present, same meaning (note the new location)
- **`merged`** — combined with a duplicate; quote the surviving text
- **`dropped`** — requires an explicit reason and **human sign-off**. A rule dropped silently is the
  failure this skill exists to prevent

Output a table. **Any `dropped` row without sign-off blocks the change.** If the count of `kept` +
`merged` + signed-off `dropped` doesn't equal the inventory total, the proposal is incomplete — go back
rather than shipping an unaccounted rule.

**That arithmetic only catches a bookkeeping slip, so it is not the whole check.** The inventory is
produced by the same session that then grades itself against it: if Step 1 extracted 47 of 50 real
rules, this balances 47/47 and reports success — and the three rules never inventoried are exactly the
ones now at risk. Recall, not arithmetic, is what stands between this skill and the outcome it exists to
prevent. Measure it one of two ways:

```bash
S=create-pr; F=".claude/skills/$S/SKILL.md"
# A mechanical floor, derived from the file rather than from the session reading it.
{ grep -oiE "\b(MUST|NEVER|ALWAYS|REQUIRED|DO NOT|don't)\b" "$F"
  grep -oE "\b[0-9]+ (words|chars|characters|lines|max)\b" "$F"; } | wc -l
```

Report that number **next to** the inventory count. It counts occurrences, not rules — one rule can say
`MUST` twice, and prose says "never" rhetorically — so it is a floor on the *evidence available*, never
an expected total, and it must not be asserted as an equality. Treat an inventory materially below it as
unexplained until you can say which occurrences collapsed into which rules.

**For a hot skill, prefer the stronger version:** have a second, independent pass extract the inventory
from scratch and diff the two lists. The delta *is* the recall estimate, and any disagreement is the
signal. It costs one extra read.

**Record the floor and the inventory count in the proposal itself.** The inventory lands in
`tmp/audit-skill-<name>/`, which is gitignored, so nothing a later reviewer can reach preserves what
this session claimed to have found.

### Step 6: Verify empirically (optional, strongly preferred for hot skills)

Static proof shows the rules are *present*. It cannot show the rewritten skill still *works*.

Anthropic's `skill-creator` plugin (Claude Code) ships exactly this: a blind A/B harness that runs two
skill versions on the same task, grades expectations against the transcripts, and reports which won
without knowing which is which. If it's installed, use it — old version vs. proposal, on 2–3 tasks the
skill actually handles.

If it isn't installed, say so in the proposal and record the verification gap rather than implying the
rewrite is proven. For a skill on a hot path (one most sessions run, such as a PR-creation or review
skill), get it installed before consolidating; for a rarely-used skill, static proof plus review is
proportionate.

### Step 7: Apply and commit

Only after approval. Commit the skill and any referrer updates from Step 3 **together** — a renumber
split across commits leaves the repo transiently broken.

Message: what drift was found and how it was resolved. Name resolved contradictions explicitly; a
future reader needs to know a behavior question was decided, not just that prose was tidied.

## What This Skill Is Not

- **Not a length reducer.** A skill's reader is an agent that reads the whole file regardless, so
  length is not the cost — **contradiction is**. Do not give skills a word budget; that pattern belongs
  to documents read by humans with finite attention. A 500-line skill that never contradicts itself is
  healthier than a 200-line one that does.
- **Not a deletion pass.** The lever is **extraction** into `references/`, which the loader pulls in on
  demand. A small `SKILL.md` over a large `references/` is the shape to aim for.
- **Not an authoring tool.** Use a skill-authoring skill (such as `skill-creator`) for new skills.
- **Not automatic.** Never wire this into a pre-commit hook or run it on every skill edit — that
  produces churn in files whose stability is the point. Run it deliberately.
- **Not a corpus sweep.** One skill per run.
