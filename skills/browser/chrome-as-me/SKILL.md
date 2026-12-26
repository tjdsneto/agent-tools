---
name: chrome-as-me
description: Drive Tiago's own already-running Chrome — with his logged-in sessions, cookies, and extensions — as if he were at the keyboard. Use when a task needs the real browser signed in as Tiago (open Gmail/GitHub/any site he's already logged into, click/type/navigate, screenshot a logged-in page, read a page behind an SSO/login wall). Attaches to the live Chrome over CDP via `browser-harness`; it does NOT launch a throwaway or headless browser and does NOT re-login. For an autonomous natural-language goal use `jev-browse`; for a headless/throwaway browser with no real identity use `browser-use`; for the bookmark-journal daemon use `chrome-bridge`.
user-invocable: true
---

# chrome-as-me — use my real logged-in Chrome

Attach to the Chrome **already running on this machine** and drive it as Tiago:
his profile, his cookies, his logged-in sessions, his extensions. Nothing is
re-logged-in, nothing is copied, nothing goes to the cloud. Under the hood this
is the upstream `browser-harness` package talking to Chrome over CDP (the
DevTools remote-debugging protocol) — this skill is the discoverable front door
for the "use my Chrome as me" case.

The command is `browser-harness` on `PATH` (`~/.local/bin`, linked by
agent-tools' `install.sh`; `agt browser` is the same command). It runs the
package from agent-tools' `modules/browser/.venv`. Helpers are pre-imported;
you pipe Python via a heredoc.

If `browser-harness` is not found, or it says there is no virtualenv, run
`./install.sh` from `~/projects/agent-tools` (or ask Tiago to).

## When to use this (vs the neighbours)

- **chrome-as-me (this skill)** — you need the page as *Tiago*: a site he's
  already signed into, a login/SSO-walled page, his real cart/account, a
  screenshot of a logged-in view. Manual, step-by-step control.
- **`jev-browse`** — one natural-language *goal* on a URL, driven autonomously
  (also runs on the real Chrome). Reach for it when the task is "achieve X",
  not "do these clicks".
- **`browser-use`** — headless / throwaway browsing with **no** real identity.
  Its `--profile` flag does not reliably carry live cookies; don't use it when
  you need to be logged in as Tiago.
- **`chrome-bridge`** — unrelated: a daemon + extension for the bookmark change
  journal. Not browsing.

## Quick start

```bash
# 1. Confirm the daemon can see the running Chrome
browser-harness --doctor

# 2. Open a tab in the real Chrome and read where you landed
browser-harness <<'PY'
new_tab("https://mail.google.com/mail/u/0/")
wait(4)
print(page_info())      # {'url':..., 'title': 'Inbox (N) - tiago@... - Gmail', ...}
PY
```

The daemon keeps the attached tab alive across separate CLI invocations, so a
follow-up call does **not** call `new_tab()` again — use `current_tab()` /
`list_tabs()` / `switch_tab()` to reuse the tab.

## Core helpers

| Helper | Purpose |
|---|---|
| `new_tab(url)` | First navigation of a task (opens + attaches a tab) |
| `goto_url(url)` | Navigate the already-attached tab |
| `page_info()` | `url`, `title`, viewport, scroll — fastest "am I logged in?" check |
| `capture_screenshot(path)` | Save a PNG (note: it is **not** `screenshot(...)`) |
| `js(code)` | Run JavaScript in the page, return the result |
| `click_at_xy(x, y)` / `fill_input(...)` / `type_text(...)` / `press_key(...)` | Input |
| `wait(seconds)` / `wait_for_element(...)` / `wait_for_load()` | Settling |
| `list_tabs()` / `current_tab()` / `switch_tab()` / `close_tab()` | Tab management |

Full, current helper list for the pinned version: `browser-harness skill`
(prints the upstream reference) or `browser-harness --help`.

## First-ever use on macOS

The first attach may trigger Chrome's **"Allow remote debugging?"** sheet. It
often proceeds on its own; if a call hangs waiting on it, run in another shell:

```bash
browser-harness mac-approve
```

If that reports `accessibility-required`, grant the launching app (Terminal /
iTerm / the editor) access under System Settings → Privacy & Security →
Accessibility, then re-run `mac-approve`. Subsequent runs don't re-prompt.

## Gotchas

- **Screenshot helper is `capture_screenshot(path)`**, not `screenshot(...)`
  (which raises `NameError`).
- **Background by default** — `new_tab()` / `switch_tab()` attach without
  changing Chrome's visible tab. Screenshots and input still work. Only call
  `activate_tab(current_tab())` when a page demonstrably needs to be foreground
  (e.g. a `scroll(...)` times out on a hidden tab), or when Tiago asks.
- **Don't churn Tiago's tabs** — reuse a matching tab instead of piling up
  duplicates; don't close tabs you didn't open. Close a tab *you* created when
  the task is done if asked.
- **Secrets never land in tool output** — reading a logged-in account's *email
  or name* to confirm identity is fine, but never print passwords, tokens, or
  cookie values. Same rule as every other secret.
- **Don't run `browser-harness --update`** — the version is pinned in
  agent-tools' `modules/browser/requirements.txt`; bump it there instead.
- Doctor's `Browser Use cloud auth — FAIL` is **optional** — only needed for
  cloud/parallel browsers, not for driving local Chrome.

## Log the problems you hit

When a step with this skill fails, or works only after a workaround, append an entry to `~/projects/agent-tools/skills/browser/chrome-as-me/problems.md` (create it if missing; use this exact path, not a folder next to a linked copy of this file). Do not edit this SKILL.md to record it. Tiago reviews the log later and decides which problems the skill should solve.

```markdown
## YYYY-MM-DD — <the problem, in one line>
- **Intent:** what the task was trying to do when it failed
- **Tried:** the helper or `cdp(...)` call, with any secret left out
- **Error:** the shortest decisive line, verbatim
- **Worked:** what got past it, or "unresolved"
- **Session:** engine and session id
```

Never write a secret into the log: no cookie values, tokens, passwords, typed field text, or URL query strings (host and path only).

## Related

- `jev-browse` — autonomous natural-language goal on the real Chrome
- `browser-use` — headless / throwaway automation (no real identity)
- `chrome-bridge` — bookmark change-journal daemon (not browsing)
- Global `~/.claude/CLAUDE.md` → "Authenticated pages / SSO walls" — the
  fallback chain (real Chrome first, then 1Password, then stop for MFA)
- agent-tools `modules/browser/README.md` — the pinned version and how to bump it
