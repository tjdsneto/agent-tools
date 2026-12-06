# Skills / plugins para considerar depois

Atualizado: 2026-12-06T16:44:17-03:00

Plugins removidos da instalação global do Claude Code (CE, Superpowers, MemPalace, Typesafe); nomes preservados aqui para reavaliar. Não reinstalar sem decisão explícita.

## compound-engineering

Origem: `compound-engineering@compound-engineering-plugin`

Skills que vinham deste plugin (inventário de 2026-12-06):

- `agent-browser`
- `agent-native-architecture`
- `agent-native-audit`
- `andrew-kane-gem-writer`
- `ce:brainstorm`
- `ce:compound`
- `ce:compound-refresh`
- `ce:ideate`
- `ce:plan`
- `ce:review`
- `ce:work`
- `ce:work-beta`
- `changelog`
- `claude-permissions-optimizer`
- `deploy-docs`
- `dhh-rails-style`
- `document-review`
- `dspy-ruby`
- `every-style-editor`
- `feature-video`
- `frontend-design`
- `gemini-imagegen`
- `git-clean-gone-branches`
- `git-commit`
- `git-commit-push-pr`
- `git-worktree`
- `lfg`
- `onboarding`
- `orchestrating-swarms`
- `proof`
- `rclone`
- `report-bug-ce`
- `reproduce-bug`
- `resolve-pr-feedback`
- `setup`
- `slfg`
- `test-browser`
- `test-xcode`
- `todo-create`
- `todo-resolve`
- `todo-triage`

## superpowers

Origem: `superpowers@superpowers-marketplace`

Skills que vinham deste plugin (inventário de 2026-12-06):

- `brainstorming`
- `dispatching-parallel-agents`
- `executing-plans`
- `finishing-a-development-branch`
- `receiving-code-review`
- `requesting-code-review`
- `subagent-driven-development`
- `systematic-debugging`
- `test-driven-development`
- `using-git-worktrees`
- `using-superpowers`
- `verification-before-completion`
- `writing-plans`
- `writing-skills`

## mempalace

Origem: `mempalace@mempalace`

Skills que vinham deste plugin (inventário de 2026-12-06):

- `mempalace`
- `mempalace-recall`

## typesafe (desinstalado; não na lista de reinstall global)

Origem: `typesafe@typesafe-ai` — skill de produto TypeSafe/System One. Overlap com `jev-decide`/`decide` para uso de Jev no agente; se voltar, só project-scoped.

Skills: `typesafe-ai`

## Ainda instalados (3rd-party / marketplace) — não mexidos

### Habilitados
- `caveman@caveman` — ~22 skills
- `ui-ux-pro-max@ui-ux-pro-max-skill` — 7 skills
- `visual-explainer@visual-explainer-marketplace` — 1 skill (você já escolheu adotar)
- `i-have-adhd@i-have-adhd` — 1 skill

### Instalados, desabilitados
- `brag@brag`
- `claudish-to-english@gvzdv-plugins`

### Fora desta lista (próprios / stack / LSP)
- `tn@tjdsneto-local`, `goflow-cli@tjdsneto`, `ana-learnings@ana`, `agent-registry@agent-registry`
- `handoff` / `hotline` / `maestro` @ `jtsternberg`
- LSPs oficiais: `php-lsp`, `pyright-lsp`, `typescript-lsp` @ `claude-plugins-official`

Os marketplaces `compound-engineering-plugin` e `superpowers-marketplace` continuam registrados em `~/.claude/plugins/marketplaces/` (só o plugin foi removido). Cópias importadas no Hermes (ex.: `systematic-debugging`) não foram apagadas.

Ana issue: `tjdsneto-setup` [.ana/issues/0010-consider-skill-packs.md](/Users/tjdsneto/projects/tjdsneto-setup/.ana/issues/0010-consider-skill-packs.md).
