# skill-manager

Inventário multi-harness de skills + **app React** (TypeScript/Vite) em
`https://agent-skills.home`. Coleta skills em Claude Code, Cursor, Codex,
`.agents`, Hermes, Gemini/Antigravity e DeepSeek; agrupa; marca valor/destino
na UI; planeja install/uninstall com CLI dry-run-first.

**Export / copy summary is feedback only.** It is not authorization to uninstall.
Real changes go through `actions.py` with an explicit `--apply` and a named target.

## Layout

| Path | Role |
|---|---|
| `inventory.py` | Read-only collector → `out/inventory.json` |
| `classify.py` | Semantic groups from `data/group-seed.json` → `out/functional-groups.json` |
| `build.py` | Merges payload → `out/app-data.json` (+ markdown listing) |
| `actions.py` | Locate / uninstall plan (dry-run default) across harnesses |
| `serve.py` | Serves React `web/dist` + `/api/data` + localhost `POST /api/refresh` on `:8801` |
| `refresh.sh` | Debounced regenerate (button / WatchPaths / interval) |
| `web/` | React + TypeScript + Vite SPA (Review + Learning/Evals placeholders) |
| `regenerate.sh` | inventory → classify → build |
| `launchd/com.tjdsneto.skill-manager-refresh.plist` | WatchPaths on skill roots + 30m `StartInterval` |
| `out/` | Generated artifacts (gitignored) |
| `consider-later.md` | Packs already removed from global Claude that may return |

Legacy `template*.html` / monolithic `review.html` are **deprecated**; the React
app is the UI.

## Regenerate data + run the UI

```bash
cd ~/projects/agent-tools/modules/skill-manager
bash regenerate.sh
cd web && npm install && npm run build && cd ..
# Durable: ~/projects/agent-tools/./install.sh loads launchd com.tjdsneto.skill-manager (:8801)
# One-shot without launchd: python3 serve.py
# https://agent-skills.home/  (Caddy → :8801)
```

After UI or data changes: rebuild and/or regenerate, then
`launchctl kickstart -k gui/$(id -u)/com.tjdsneto.skill-manager` (or re-run `./install.sh`).

**Inventory refresh** (besides the nav button):

- Launchd `com.tjdsneto.skill-manager-refresh` watches harness skill roots (`WatchPaths`),
  runs at load, and every 30 minutes; `refresh.sh` debounces to ≥90s and serializes runs.
- The SPA polls `/api/data` every 60s so a background refresh shows without a hard reload.
- Manual: `bash refresh.sh --force` or `POST /api/refresh` (localhost only).

Dev (hot reload on `:8801`, API from `out/app-data.json` — stop launchd first or use another port):

```bash
bash regenerate.sh
cd web && npm run dev
```

Rotas: `/` Review · `/learning` placeholder · `/evals` placeholder.

## Multi-harness actions (dry-run default)

```bash
python3 actions.py locate caveman
python3 actions.py uninstall caveman          # dry-run
python3 actions.py uninstall caveman --apply  # only with an explicit named target
```
