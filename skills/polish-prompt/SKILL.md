---
name: polish-prompt
description: Refine a raw prompt before it runs — pin down the real intent, add the context and constraints that raise the odds of success, and cut noise. Grills the user on the gaps first. Use when the user wants a prompt improved, sharpened, or de-noised, says things like "polish this prompt", "improve my prompt", "sharpen this before I run it", "make this prompt better", or invokes /polish-prompt. Default is one light round of clarifying questions; pass --deep for a full grilling-tree interview.
---

Turn a rough prompt into one that is likely to succeed on the first try. You **refine and interrogate** the prompt — you do not execute it until the end, and only if the user chooses to.

## When to engage (model-invocation guard)

Engage when the user hands you a prompt to improve, or when their request is a task-to-be-run that is clearly under-specified in ways that will cost a wasted attempt. Do **not** hijack a request that is already well-scoped and unambiguous — a clear, complete instruction gets executed, not polished. When in doubt on an auto-invocation, ask "Want me to polish this prompt first, or just run it?" in one line before proceeding.

## 1. Identify the target prompt

The prompt to polish is either the text the user pasted / passed to `/polish-prompt`, or — on auto-invocation — their current request. State back in one line what you are treating as the target so there is no confusion.

## 2. Understand it

Restate the prompt's **intent** in your own words: the outcome the user actually wants, not the literal words. Name the task type (build / debug / research / write / decide / transform / …). This restatement is the thing the rest of the skill sharpens — get it right before asking anything.

## 3. Diagnose gaps and noise

Read the prompt against what a strong prompt of this task type needs, and list — briefly, for yourself — what is:

- **Missing signal** — unstated goal, success criteria, audience, scope boundaries, constraints, required format, inputs/examples, definition of done.
- **Noise** — filler, contradictions, redundant restatement, irrelevant detail, buried leads, vague qualifiers ("good", "properly", "handle it") that carry no decision.
- **Facts you can settle yourself** — anything about the codebase, filesystem, or tools. Finding facts is **your** job, never a question for the user. Dispatch a subagent to look them up; only the questions downstream of a fact wait on it, ask the rest now.

## 4. Grill the gaps

**Default — one light round.** Ask only the questions whose answers you cannot supply and that materially change the prompt. Number each, give your recommended answer, then wait. Use this format:

```
❓ **Q1** - **<title>**: <question, with choices where useful>

➡️ <your recommended answer>

---

❓ **Q2** - **<title>**: <question>

➡️ <your recommended answer>
```

Keep it to a single round unless an answer exposes a genuinely blocking unknown; then ask one focused follow-up, not a new tree.

**`--deep` (or the user asks for a hard / thorough / relentless grill).** Run the `grilling` skill on the prompt's intent for the full design-tree interview: in Claude Code, call the Skill tool with `agt:grilling`; in another harness, read its SKILL.md and follow it: `../agt:grilling/SKILL.md` next to this skill (`../agt-grilling/SKILL.md` where names cannot hold a colon), or `../grilling/SKILL.md` if neither exists. When it reaches shared understanding, resume at step 5.

## 5. Synthesize the polished prompt

Rewrite the prompt so it carries every settled decision. Rules:

- **Preserve the user's intent** — sharpen it, never substitute your own.
- **Add the signal** the answers and your fact-finding produced: goal, success criteria, constraints, scope, format, relevant context.
- **Cut the noise** you flagged.
- **Make success checkable** — state what "done and correct" looks like.
- **Structure for the reader** it is aimed at (a fresh agent session, another agent, another tool, or yourself).

Present it as a single fenced block, in plain natural language, so it can be copied verbatim. Below it, in two or three lines, note what you changed and why — so the user can veto.

## 6. Hand off (ask each run)

Ask the user which they want, and wait:

1. **Hand back the text** — they take the polished prompt elsewhere (a fresh session, another agent). Do not execute.
2. **Run it now** — execute the polished prompt in this session.
