# evals

Graded scenarios for agent behavior — not the unit suite under `tests/`.

Layout:

```
evals/
  <area>/           # e.g. conversation, inbox, registry
    <eval-name>/    # one kind of judgment, reusable over time
      scenarios/
      runs/
      scripts/
      README.md
```

Each `<eval-name>` owns fictional situations, a gold answer, a rubric, and dated run files so we can compare models and skill edits over time.

| Area | Eval | What it grades |
|---|---|---|
| `conversation/` | `context-clarity/` | Under messy time pressure, does the reply make priorities and next actions clear — with `conversation` on, and optional style overlays |

Add new areas as siblings of `conversation/`, not as flat folders under `evals/`.
