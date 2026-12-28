---
name: probe
description: >
  Use when the main intent still owns the outcome but some bounded work is
  only needed so the parent can continue — research, repro, fact-gathering,
  a short comparison — and a subagent can return a result the parent
  consumes. Also when deciding whether something is a probe, a conversation
  fork/side quest, or work to keep inline. Not for subject pivots or
  multi-turn judgment threads with Tiago (those stay in the conversation
  skill's drift check).
---

# Probe

A **probe** is bounded work the parent dispatches to a subagent so the parent can keep going. The parent still owns the outcome. Done looks like a **result** the parent can use — not a second conversation with Tiago.

Conversation's **side quest** / fork lane is a different thing: a human session split. Do not call a probe a side quest, and do not hand a fork-shaped thread to a subagent.

## One test

**Does done look like a result the parent can use, or like a conversation that needs its own history with Tiago?**

| Done looks like… | Do |
|---|---|
| A fact, report, repro output, or small artifact | Probe (or keep inline if tiny) |
| A judgment thread / subject pivot | Conversation drift: fork / park / keep here |
| Can't tell | Keep on the main line; open a topic; don't ask |

## When to probe

All of these should hold:

1. **Serves the current intent** — the parent still owns the outcome.
2. **Bounded** — clear question, clear return shape. Not open-ended exploration that will need steering.
3. **Isolated enough** — the dispatch prompt can carry what matters; the subagent does not need the full chat history.
4. **No mid-flight human judgment** — or tripwires are armed ("halt and report if X", with enough evidence to self-settle when possible).
5. **Worth the handoff** — more than a few tool calls, or context that would only pollute the parent (large searches, noisy runs, parallel independent digs).

### Examples

- What does this fixture actually assert?
- Does this fail the same way on a clean clone / fresh env?
- Which callers touch this hook?
- Run these three hypotheses against the logs; return which one fits.
- Survey how two sibling modules handle the same edge case; short comparison.

## When not to probe (fork instead)

Any of these → conversation drift check, not a probe:

- The chat subject is pivoting.
- The thread would still make sense without the rest of this intent (conversation's side-quest test).
- Tiago needs to be in the loop (design, taste, product calls, multi-turn steering).
- The next stretch is a second human chat surface, not a return blob.

A subagent cannot be the second conversation.

## When to keep inline

- One or two tool calls; the answer fits in the parent's next breath.
- Needs live conversational context the parent already has (his last clarification, an open decision, exact wording under debate).
- A probe would only bounce back to ask him mid-flight anyway.

## How to dispatch

1. Load this skill when the test above points at probe.
2. Write a self-contained work order: question, constraints, return shape, tripwires. Do not rely on shared chat history.
3. Default **read-only**. Mutating probes (edits, installs, pushes) only when the parent would have done that work under the same constraints — name tree ownership (worktree, Watts claim on a main dir, etc.). If the mutation *is* the work, that is an implementer phase (maestro conduct), not a probe.
4. If the probe hits a design fork: halt, report evidence; the parent runs conversation's drift/decision path. Do not silently widen scope inside the subagent.
5. Consume the return in the parent. Under conversation density: do not narrate the dispatch as a status item; surface the result when it needs his judgment or surprised you.

## Relation to other skills

- **conversation** — owns fork / park / keep; "side quest" means that lane only. It points here for bounded result-fetch.
- **dispatching-parallel-agents** — parallel independent main-line domains; a probe can be one of those domains when the parent is coordinating.
- **maestro conduct** — full implement → review → address phases. Probes are the small "go fetch / go check" sibling, not a substitute for a phase.
- **polish-prompt** — settleable facts via subagent are probes.
