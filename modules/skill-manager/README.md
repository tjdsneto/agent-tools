# skill-manager

Permanent home for the multi-harness skill inventory and review UI that started
in `tmp/global-skills-review/`. Collect skills across Claude Code, Cursor,
Codex, shared `.agents`, Hermes, Gemini/Antigravity, and DeepSeek Harness;
group them; mark value/destination in a local HTML board; plan install/uninstall
actions with a dry-run-first CLI.

**Export / copy summary is feedback only.** It is not authorization to uninstall.
Real changes go through `actions.py` with an explicit `--apply` and a named target.

## Layout

| Path | Role |
|---|---|
| `inventory.py` | Read-only collector → `out/inventory.json` |
| `classify.py` | Semantic groups from `data/group-seed.json` → `out/functional-groups.json` |
| `build.py` | Static UI → `out/review.html` |
| `actions.py` | Locate / uninstall plan (dry-run default) across harnesses |
| `regenerate.sh` | inventory → classify → build |
| `template*.html` | UI sources (versioned) |
| `out/` | Generated artifacts (gitignored) |
| `consider-later.md` | Packs already removed from global Claude that may return |

## Regenerate the inventory and open the UI

```bash
cd ~/projects/agent-tools/modules/skill-manager   # or the 0063 worktree path until shipped
bash regenerate.sh
# Pretty Tailnet URL (ledger: local-sites id agent-skills → :8801):
python3 -m http.server --directory out --bind 127.0.0.1 8801
# then open https://agent-skills.home/review.html
# fallback without Caddy: open out/review.html
```

`regenerate.sh` prints counts and warnings (unclassified skills, seed names not
on this machine, read errors). Filters in the HTML: semantic group, origin/source,
invocation means, surface, value, destination.

Mark value (keep/remove/reflect) and destination (global / project / on-demand)
in the browser. Use **Preparar resumo** / **Baixar rascunho JSON** to export.
Nothing in that flow touches installations.

## Multi-harness actions (dry-run default)

Documented test target used in development: `caveman` (directory under
`~/.agents/skills` with symlinks on Cursor/Codex/Gemini/DSH). Replace with any
skill directory name.

```bash
# List hits
python3 actions.py locate caveman

# Plan uninstall (no changes)
python3 actions.py uninstall caveman

# Real removal — only when Tiago names the target
python3 actions.py uninstall <name> --apply
# Adapted forks stay blocked unless also --force-adapted
```

Each hit shows harness, path, symlink vs directory, whether it looks like an
adapted fork, and the proposed action (`unlink`, `rmtree`, or `skip-confirm`).

## Follow-ups (out of this module's first ship)

- `learning-skill` — absorb durable lessons into skills from session evidence
- Evals: skill-assisted vs plain model on fixed tasks
- Optional board/inbox surface (this v1 is local HTML only)
