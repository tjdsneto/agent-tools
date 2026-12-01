---
name: add-harness
description: >-
  Checklist for adding support for a new agent harness, billing provider, or
  model family in agent-tools (and what may still need a project-local follow-up).
  Use when Tiago or a session introduces a new runtime (dsh, Antigravity, …),
  a new API/account to budget against, or a model that needs availability gating —
  or when asking "what do we update to support X?".
---

# Add a harness, provider, or model

Three different things. Do not collapse them into one name.

| Term | Means | Examples |
|---|---|---|
| **Harness** | The agent runtime: hooks, session id, tools, wake/resume, transcripts | Claude Code, Cursor Agent, Codex CLI, DeepSeek Harness (`dsh`), Google Antigravity (`agy`) |
| **Provider** | The billing / rate-limit account `agt budget` and inbox hold read | anthropic, deepseek, openai, cursor-plan, google |
| **Model** | The concrete model id the session runs | `claude-fable-…`, `deepseek-flash[1m]`, Gemini Carbon |

A launch recipe (Ana’s `engines.deepseek` → `claude-deepseek`) sets **both** a harness and a provider. The registry row must record them separately: `agent_type` stays the **harness**; `provider` is the budget key (see issue 0050).

Decide which of the three you are adding. Most work touches only one column; a brand-new product (Antigravity) often needs harness + provider together.

## When this skill applies

- A new CLI/IDE agent appears on the machine (or in a project).
- A new API key / prepaid account should show in `agt budget` or Herdr usage.
- Hold/wake/inbox mis-attributes a session (Claude harness on DeepSeek credit).
- Someone asks what to update to “support” a new stack.

## Checklist — harness (new runtime)

Work top to bottom. Skip rows that do not apply (e.g. no interactive wake).

1. **Identity** — Stable harness id (lowercase slug). Session env var that holds the session id (`SESSION_ENV` in the registry). How hooks learn cwd, model, title, parent.
2. **Registry plugin / hooks** — `ensure` / heartbeat / end on the harness’s hook events. Register as `agent_type=<harness>`. Pass `provider` when known; never overload harness with the billing name.
3. **Presence & board** — Live/dead detection, optional process title tricks, dashboard/Herdr engine mark (icon).
4. **Wake / transport** — How `agt registry wake` reaches a stopped or idle session (CLI resume flags, headless, peer socket). Document “unsupported” if none.
5. **Tokens / usage attach** — Per-session token snapshot if transcripts expose it (`usage.py` pattern). Separate from account windows.
6. **Inbox asker** — `agt inbox ask --engine <harness> --session-id …` mapping. Reachability rules that key off harness (alive, peer, headless).
7. **Ana / autopilot (if launched unattended)** — `config.json` engines argv, allow-lists, boundaries. Recipe may point at a wrapper binary.
8. **Skills / manifest** — Which `manifest.toml` `[skill.*] engines` lists include the new harness. `install.sh` / skill linking.
9. **Conversation / session-context** — Whether SessionStart injects the conversation core the same way.
10. **Tests** — Hook/lifecycle fixture; wake if claimed; board mark.

## Checklist — provider (new billing account)

1. **Reader** — Add a bounded reader to `modules/waker/budget-usage.py` (isolated process, never print secrets). Prefer env override for tests + 1Password/`op` or OS keychain for live.
2. **Shape** — Prefer the provider’s native shape (rate windows **or** prepaid balance). Do not invent fake percentages.
3. **`agt budget available`** — Gate when a model on this provider is runnable (`available` / `unavailable` / `unknown`).
4. **Fixtures + tests** — `tests/fixtures/budget/`, failure isolation (`no key`, `http N`, unread).
5. **Herdr Cockpit usage** — Column or meter in `cockpit/herdr/mods/cockpit-usage` (and agents mark if needed). Reload Herdr after.
6. **Inbox hold** — Reachability uses **provider**, not harness. Map provider → reader (DeepSeek balance, Claude windows, Codex session limits, …).
7. **Docs** — README budget section; fixture README if the response shape is non-obvious.

## Checklist — model (new family or id)

1. **Availability** — `agt budget available --engine/--provider … --model …` family matching (Claude family windows) or provider-level flag (DeepSeek `is_available`).
2. **Defaults in wrappers** — Shim env (`ANTHROPIC_MODEL`, Antigravity model picker, `dsh` Models page). Document personal-vs-work data boundaries when the API leaves the region/vendor you expect.
3. **Ana agent configs** — Per-agent `model` / fallbacks strings.
4. **Board display** — Model string on the row; no new harness required if only the id changes.

## Project-local follow-up

agent-tools owns the shared CLI, registry, budget, and skills. A **project** may still need:

- `.ana/settings.json` autopilot `engines` allow-list
- Project hooks or `.agents/hooks.json` (Antigravity) / Claude plugin enablement
- Cockpit persona or Hermes profile model routes

Say so at the end of the work: what is waiting on a project install or Herdr reload.

## Anti-patterns

- Naming a harness after a model vendor (`deepseek` as `agent_type` when the binary is still Claude Code).
- Gating hold on Anthropic windows for a session whose provider is DeepSeek (or Google).
- Shipping a budget reader that prints API keys or upstream error bodies.
- Adding only a Herdr icon and skipping registry hooks / wake / inbox.

## Related

- Registry split: `.ana/issues/0050-registry-harness-provider.md`
- Budget surface: `agt budget usage` / `modules/waker/budget-usage.py`
- Existing harness hooks: `modules/registry/plugin/scripts/registry-hook`
