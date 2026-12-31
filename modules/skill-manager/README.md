# skill-manager

Inventário multi-harness de skills + **app React** (TypeScript/Vite) em
`https://agent-skills.home`. Coleta skills em Claude Code, Cursor, Codex,
`.agents`, Hermes, Gemini/Antigravity, Antigravity CLI e DeepSeek; agrupa; marca valor/destino
na UI; planeja install/uninstall com CLI dry-run-first.

**Export / copy summary is feedback only.** It is not authorization to uninstall.
Real changes go through `actions.py` with an explicit `--apply` and a named target.

## Layout

| Path | Role |
|---|---|
| `inventory.py` | Read-only collector → `out/inventory.json` |
| `classify.py` | Semantic groups from `data/group-seed.json` → `out/functional-groups.json` |
| `lifecycle.py` + `data/lifecycle.json` | Lifecycle kind of each skill — `scaffold` (expires when the model improves), `knowledge` (expires when the tool or process changes), `taste` (expires when Tiago changes his mind) — and why it exists. One kind per skill; skills with no entry are `unknown`. `build.py` puts it on each skill as `lifecycle`. Design: ana issue 0126 |
| `baseline.py` + `data/baselines/<skill>.json` | Retirement test of a `scaffold` skill: runs its case with and without the skill and records the verdict. Format: "Baseline de descarte" below. Design: ana issue 0130 |
| `build.py` | Merges payload → `out/app-data.json` (+ markdown listing) |
| `actions.py` | Locate / uninstall plan (dry-run default) across harnesses |
| `serve.py` | Serves React `web/dist` + `/api/data` + localhost refresh/tree/file APIs on `:8801` |
| `skill_fs.py` | Path-safe skill dir tree + file read for the detail page |
| `refresh.sh` | Debounced regenerate (button / WatchPaths / interval) |
| `web/` | React SPA: Review, detalhe de skill, inventário por harness e placeholders Learning/Evals |
| `../../skills/meta/skill-manager/` | Agent skill — apply inventory/group/uninstall changes (UI is draft only) |
| `regenerate.sh` | inventory → classify → build |
| `launchd/com.tjdsneto.skill-manager-refresh.plist` | WatchPaths on skill roots + 30m `StartInterval` |
| `out/` | Generated artifacts (gitignored) |
| `consider-later.md` | Packs already removed from global Claude that may return |

Legacy `template*.html` / monolithic `review.html` are **deprecated**; the React
app is the UI.

## Baseline de descarte (skills scaffold)

Uma skill `scaffold` existe porque o modelo de uma época falhava numa tarefa sem ela. O baseline guarda essa tarefa, para rodá-la de novo sem a skill quando sair um modelo novo. Se o modelo passar sozinho, a skill pode sair.

**Onde o caso fica.** Em `data/baselines/<skill>.json`, para skill própria e de terceiros. O repo de uma skill de terceiros não é nosso, e um lugar só mantém o comando simples. A pasta da skill vem do inventário (`out/inventory.json`); o campo `source` a substitui.

| Campo | O que é |
|---|---|
| `skill` | O nome da skill no inventário; igual ao nome do arquivo |
| `why` | A falha do modelo que a skill corrige |
| `task` | O pedido que a sessão recebe, como o Tiago escreveria |
| `files` | Opcional: arquivos (caminho relativo → texto) criados na pasta vazia antes da rodada |
| `pass` | O critério: o comportamento que a skill existe para produzir. `no_tools` (ferramentas que não podem ser chamadas), `final_matches` e `final_not_matches` (expressões regulares sobre a resposta final). Pelo menos um |
| `source` | Opcional: a pasta da skill, quando o inventário não serve |
| `runs` | Escrito por `--record`: data, modelo, versão do Claude Code, rodadas, placar com e sem a skill, veredito, custo estimado |

**Como roda.** Cada rodada são duas sessões `claude -p` numa pasta temporária vazia, com `--setting-sources project`: sem as configurações do usuário, não entram os plugins instalados, as skills pessoais nem os hooks. A sessão "com" recebe um plugin descartável, `baseline`, que só tem uma cópia da skill (`--plugin-dir`). A sessão "sem" não recebe nada. O comando confere o evento de início de cada sessão: a "com" tem que listar `baseline:<skill>`, e a "sem" não pode listar a skill com nenhum nome. Se não, para com erro. Ferramentas que pedem permissão são negadas (não há configurações); no piloto, só a escrita na pasta de rascunho da própria sessão passou. Por isso uma checagem conta a tentativa de chamar a ferramenta, não o arquivo criado.

**Qual modelo.** O modelo padrão do Claude Code, ou o de `--model`. O id que a sessão de fato usou vai para `runs`.

**Veredito**, com as mesmas checagens nas duas sessões:

| Veredito | Quando | O que fazer |
|---|---|---|
| `retire-candidate` | Sem a skill passou em todas as rodadas | Propor aposentar a skill |
| `still-needed` | Com a skill passou em todas, sem ela falhou em todas | Manter |
| `weak-case` | Com a skill falhou pelo menos uma vez | Ajustar o caso: ele não mostra o que a skill corrige |
| `mixed` | Sem a skill passou em parte | Rodar de novo com mais `--repeat` |

```bash
python3 baseline.py run brainstorming --repeat 3 --record   # decidir: 3 rodadas ou mais
python3 baseline.py run brainstorming --model haiku         # outro modelo
python3 baseline.py list                                    # casos e a última rodada gravada
python3 -m unittest test_baseline                           # testes, com um claude falso
```

**Por que não outros modos** (Claude Code 2.1.337, 2026-12-13): `--safe-mode` desliga também a skill passada por `--plugin-dir` (testado: o plugin carrega, a skill não aparece). `--bare` só aceita uma chave de API, não o login OAuth da assinatura (lido na ajuda do `claude`, não rodado). `claude plugin eval --ablation` tira um plugin inteiro, não uma skill (lido na documentação, não rodado).

**Limites.** O modelo varia de uma rodada para outra: uma rodada só não decide nada. Uma rodada custa por volta de US$ 0,50 no Opus 5.5 (piloto do brainstorming; o custo é a estimativa do Claude Code). Só o Claude Code por enquanto. As checagens olham a estrutura (que ferramentas foram chamadas, o texto final), não julgam qualidade. A pasta limpa é um teste mais duro que o ambiente real do Tiago, onde outras skills ou o CLAUDE.md podem cobrir a falta. O CLAUDE.md global parece não entrar nesse modo, mas isso não foi conferido de outro jeito além de perguntar ao modelo.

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

Dev (hot reload on `:8801`, API from `out/app-data.json` — stop launchd first or use another port):

```bash
bash regenerate.sh
cd web && npm run dev
```

Rotas: `/` Review · `/skills/:id` detalhe · `/harnesses` skills por harness ·
`/learning` placeholder · `/evals` placeholder.

A tela **Harnesses** tem uma aba para cada harness coberto, mesmo se o
diretório de skills ainda não existir. Cada aba conta nomes de skills distintos.
O selo **Symlink** indica que as ocorrências são links simbólicos; **Inclui
symlink** indica que só parte delas é. Expanda uma skill para ver o caminho,
o status da coleta e, para links simbólicos, o destino resolvido.
Essa aba não instala, habilita ou remove skills.

## Inventory refresh

`out/app-data.json` is a **snapshot**. Installing or deleting a skill on disk does not
change the UI until something runs the collector again. That something is `refresh.sh`
(thin wrapper around `regenerate.sh`).

### Triggers

| Trigger | How | Notes |
|---|---|---|
| Nav button **Atualizar inventário** | SPA `POST /api/refresh` → `refresh.sh --force` | Localhost only (serve refuses non-loopback) |
| Filesystem watch | launchd `WatchPaths` on harness skill roots | Fires when trees under those paths change |
| Periodic | launchd `StartInterval` 1800s (30 min) | Safety net if a watch is missed |
| Agent load | `RunAtLoad` | One pass when the refresh agent is (re)loaded |
| Manual CLI | `bash refresh.sh` or `bash refresh.sh --force` | From `modules/skill-manager/` |

Watched paths (see `launchd/com.tjdsneto.skill-manager-refresh.plist`):

- `~/.claude/skills`, `~/.claude/plugins/installed_plugins.json`
- `~/.cursor/skills`, `~/.codex/skills`, `~/.agents/skills`
- `~/.hermes/skills`, `~/.gemini/config/skills`, `~/.dsh/skills`

### Debounce and lock

`refresh.sh` avoids stampede when WatchPaths bursts or button + interval overlap:

- **Debounce:** skips if last success was &lt; `SKILL_MANAGER_REFRESH_MIN_SECONDS` (default **90**), unless `--force`.
- **Lock:** `tmp/refresh.lock.d` (mkdir). Concurrent callers exit 0 with “already running”. Stale lock older than 10 minutes is reclaimed. (mkdir, not `flock` — macOS has no `flock` by default.)
- **Stamp:** `tmp/last-refresh` (unix seconds) updated after a successful regenerate.

launchd also sets `ThrottleInterval` 120 so it will not re-fire the job more often than that.

### HTTP + UI

| Endpoint | Role |
|---|---|
| `GET /api/data` | Current `out/app-data.json` (`Cache-Control: no-store`) |
| `GET /api/meta` | `created_at`, `last_refresh_unix`, `app_data_present` |
| `POST /api/refresh` | Runs `refresh.sh --force`; **127.0.0.1 / ::1 only** |

The SPA polls `/api/data` every **60s** and replaces state when `created_at` changes, so a
background (WatchPaths / interval) refresh shows without a hard reload. Vite `npm run
dev` mirrors `/api/data` and `/api/refresh` for local work.

### Install / ops

`./install.sh` loads both agents:

- `com.tjdsneto.skill-manager` — KeepAlive serve on `:8801`
- `com.tjdsneto.skill-manager-refresh` — WatchPaths + interval

```bash
# status
launchctl print "gui/$(id -u)/com.tjdsneto.skill-manager-refresh"

# force a regenerate now (same as the button)
cd ~/projects/agent-tools/modules/skill-manager && bash refresh.sh --force

# logs
tail -f ~/projects/agent-tools/modules/skill-manager/tmp/refresh.log
```

After editing `serve.py` or the refresh plist, re-run `./install.sh` (or kickstart the
affected agent) so the running process picks up the change. `web/dist` is gitignored —
build with `(cd web && npm run build)` before expecting UI changes on `:8801`.

## Ícone do app

A estante de livros, escolhida pelo Tiago em 2026-12-31. A página declara os dois arquivos, que ficam em `web/public/`: `apple-touch-icon.png` (quadrado cheio e opaco; o celular e o Cockpit arredondam os cantos) e `favicon.svg` (o mesmo desenho numa grade de 16 px, para a aba do navegador). O PNG sai de `web/icon/apple-touch-icon.svg`:

```bash
cd web && rsvg-convert -w 512 -h 512 icon/apple-touch-icon.svg | magick - -alpha off -strip PNG24:public/apple-touch-icon.png
```

## Multi-harness actions (dry-run default)

```bash
python3 actions.py locate caveman
python3 actions.py uninstall caveman          # dry-run
python3 actions.py uninstall caveman --apply  # only with an explicit named target
```
