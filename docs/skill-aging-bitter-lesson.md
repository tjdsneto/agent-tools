# Skill aging, the bitter lesson, and tagging guidance — notes for our skill management

Source: TikTok by **snackoverflowgeorge** (George Wang Yu), 133 s, reviewed 2026-12-25 — https://www.tiktok.com/@snackoverflowgeorge/video/7717002187280321813
Caption: *"As models get better, a lot of these coding skills become obsolete. So I built my own coding agent and ranked which rules should go first. On GitHub, search georgewangyu/GeorgeCodingAgent for my setup, addyosmani/agent-skills, cursor/plugins for PStack, and mattpocock/skills."*

## The argument

**The bitter lesson:** set the **rules of the game** for the agent so it performs well, **don't over-instruct it** (don't script every step). As models improve, a lot of skills written today will be obsolete because they violate this — they dictate procedures the model already does on its own. In the video, the presenter ranks which rules should go first.

## The three philosophies he compares

| Who | Category | Idea | Repo |
|---|---|---|---|
| **Addy Osmani** | **Process** | A clear path from **0 → 1**: a master index / tree ("don't know what you want yet → interview me"; "implementing → a series of steps"). Most linear, easy to understand. | `addyosmani/agent-skills` |
| **Lauren Tan** | **Environment / codebase** | **Top-down: harden the codebase.** CI/CD required checks, lint rules, types, tests — everything lives in the code base so you don't need bottom-up instructions. Works very well for **brownfield** projects. | `cursor/plugins` (PStack) |
| **Matt Pocock** | **Product** | Find the **product direction**: grill-me → PRD → edge cases; focused on the product itself. | `mattpocock/skills` |

His own **George Coding Agent** combines the three (Process + Constraints + Product) and puts a **ranking** on every rule by how likely it is to survive better models.

## The ranking mechanism (public repo)

From `georgewangyu/GeorgeCodingAgent` (README + `tools/bitter_lesson.py`):

- **Inline tags** on headings/steps in SKILL.md: `[bl: invariant]` → `[bl: strong]` → `[bl: soft]` — "least to most likely to be made unnecessary by a smarter model". `strong` requires a `review` field; `soft` requires `review` + `delete-when`.
- A **`BITTER_LESSON.md` sidecar** next to the skill: one table row per tagged item — `item · tag · why · review · delete-when · ablation`.
- `bitter_lesson.py report` = **the cleanup list**; `bitter_lesson.py ablate` = the soft and past-review items with their text, for a **with/without eval**. CI fails if tags are missing/malformed.
- Slide: *mark the guidance → soft guidance: test with and without it → remove only if results hold*.
- His skills are thin by design: "only a few skills stay in the tool's skill list (a router names every other skill with its file)". (Not from the video; read in the README.)

## How this maps to what we already have (skill-manager)

`modules/skill-manager` already has the **per-skill** version of this:

- `lifecycle.json` — **scaffold** (expires when the model improves) / **knowledge** (expires when the tool or process changes) / **taste** (expires when Tiago changes his mind); rule 7 of the skill-manager SKILL.
- `data/baselines/<skill>.json` + `baseline.py run <skill> --repeat 3 --record` — the **with/without A/B** on `claude -p`, verdicts `retire-candidate` / `still-needed` / `weak-case` / `mixed`. That is exactly the video's "test with and without it, remove only if results hold" at skill granularity.
- `skill-manager` rule 8: retire a scaffold only on evidence from the baseline, never on a hunch.

So the missing piece is not the taxonomy — it is **per-guidance** granularity and a **style rule for writing scaffolds**:

1. **Tag guidance inside a skill** (invariant / strong / soft, with why / review / delete-when) — a skill usually contains both "this is Tiago's convention, never change" (invariant) and "this is a procedure because the model used to forget it" (soft). One lifecycle kind per skill can hide that.
2. **A cleanup list per skill** — the soft items, reviewed when a model changes; `baseline.py` can stay the skill-level gate while the per-item ablation is the first triage.
3. **Prefer environment over instruction (Lauren Tan)** — if a rule can be enforced in the repo (lint, CI check, type, test, hook), put it there instead of in a skill that tells the agent to remember it. An environment rule doesn't age with the model. (For us: agent-tools' hooks/CI, the repo's lint, the `agy` manifest — not a paragraph in SKILL.md.)
4. **Don't over-instruct (the bitter lesson)** — write skills as goals + constraints + how we name things, not click-by-click procedures the model can figure out. A step-by-step skill is the most likely to be obsolete first.
5. **Product direction is a separate layer** — the "what are we building, which edge cases" (Matt Pocock's grill-me → PRD) is not a skill about tooling; it's the product spec the agent reads. We have this in Cockpit/am-videos briefs and specs, not in skills — fine.
6. **A small visible skill list** — George's router (only 1–3 skills in the tool's list, the rest named by the router) vs our ~100 skills across harnesses: our inventory already shows the bloat; this is another argument for the skill-manager's grouping/scope work.

## What we did not do

Nothing changed in `modules/skill-manager` data or code. The note is reading material; if we adopt the tagging, it would be a new issue (per-item tags + cleanup report + per-item ablation), plus a pass over our own scaffold skills that write step-by-step procedures.
