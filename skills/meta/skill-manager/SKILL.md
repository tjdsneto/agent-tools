---
name: skill-manager
description: Use when managing global agent skills across harnesses — inventory, grouping, enable/disable, uninstall plans, or when Tiago asks to change skill groupings, review installed skills, act on decisions from https://agent-skills.home, or classify a skill's lifecycle kind (scaffold / knowledge / taste) and judge which skills a newer model makes obsolete. Also for "skill manager", "inventário de skills", "desinstalar skill X", "skill obsoleta".
---

# skill-manager

Multi-harness skill inventory and actions live in `~/projects/agent-tools/modules/skill-manager/`.
The web UI at `https://agent-skills.home` is **feedback and browsing only** — it does not install,
uninstall, or rewrite groups. **You** (the agent) do that, with this skill and the CLI.

## When to load this

- Change functional groups / seed (`data/group-seed.json`) or scope proposals
- Act on UI decisions (habilitar / desabilitar / desinstalar). **Revisar** in the UI opens the skill detail page to read content — it is not an apply intent.
- Refresh inventário, locate a skill across harnesses, plan uninstall
- Explain what is installed where (Claude, Cursor, Codex, `.agents`, Hermes, Gemini, DSH)
- Classify a skill's lifecycle kind, or say which skills could be retired after a model upgrade

## Source of truth

| Piece | Role |
|---|---|
| `inventory.py` → `out/inventory.json` | Live disk scan |
| `classify.py` + `data/group-seed.json` | Semantic groups |
| `lifecycle.py` + `data/lifecycle.json` | Lifecycle kind and why, per skill |
| `baseline.py` + `data/baselines/<skill>.json` | Retirement test of a `scaffold`: its case and the recorded runs |
| `build.py` → `out/app-data.json` | Payload the UI reads |
| `refresh.sh` / launchd WatchPaths | Rebuild snapshot (debounced) |
| `actions.py` | Locate / uninstall plan (**dry-run default**) |
| UI localStorage | Human draft decisions — not authorization |

```bash
cd ~/projects/agent-tools/modules/skill-manager
bash refresh.sh --force          # or: regenerate.sh
python3 actions.py locate NAME
python3 actions.py uninstall NAME          # dry-run
python3 actions.py uninstall NAME --apply  # only with explicit named target
```

## Rules

1. **UI export ≠ apply.** A “Desinstalar” mark in the app is intent for you to plan; never delete from the browser alone.
2. **Dry-run first.** `--apply` only after Tiago confirms the named target and harness list.
3. **Adapted forks** (`adapted from` / `adaptada de` in SKILL.md) — never silent delete; surface and ask.
4. **Plugin cache members** — disable/uninstall the plugin as a unit; do not `rmtree` one skill inside a plugin cache.
5. **Group changes** — edit `data/group-seed.json`, regenerate, and say what moved. Do not invent groups only in localStorage.
6. **Install/uninstall across every harness** where the skill lives (see user AGENTS.md). Inventory first; act on all hits when safe.
7. **Lifecycle kind** — every skill has one kind, named for what makes it obsolete: `scaffold` (makes up for a limit of today's model; expires when a better model no longer needs it), `knowledge` (describes a private tool, process or convention no model can see; expires when that changes), `taste` (Tiago's own choice; expires only when he changes his mind). Record it with its `why` in `data/lifecycle.json`, then run `python3 -m unittest test_lifecycle` and regenerate. The kind follows from why the skill exists, not from its text: the same rule can be a `scaffold` or a `taste`, so when the why is Tiago's call, ask him rather than guess. A skill that mixes kinds is a candidate to split, one skill per kind. Never retire a `knowledge` or `taste` skill because a model got smarter.
8. **Retiring a scaffold** — a `scaffold` is retired on evidence, not on a hunch. Its case is `data/baselines/<skill>.json` (format in the module README, "Baseline de descarte"). Run `python3 baseline.py run <skill> --repeat 3 --record`: it gives the task to Claude Code with only that skill and without it, and records the model and the verdict. Propose retiring only on `retire-candidate`; on `weak-case`, fix the case first. A scaffold with no case gets one before anyone proposes retiring it.

## UI ↔ agent loop

1. Human browses list / detail at `https://agent-skills.home`, marks habilitar · desabilitar · desinstalar · revisar.
2. Human (or you) exports the draft JSON / summary.
3. You load this skill, refresh inventário if stale, map marks to `actions.py` / seed edits, dry-run, then apply only when asked.

README: `modules/skill-manager/README.md` (refresh triggers, launchd, API).
