# browser

Drives Tiago's already-running Chrome over CDP (the DevTools remote-debugging protocol) with the upstream [browser-harness](https://github.com/browser-use/browser-harness) package. This module only installs that package into its own `.venv`, pinned in `requirements.txt`; the source is not vendored.

**Skill:** [`skills/browser/chrome-as-me`](../../skills/browser/chrome-as-me/SKILL.md) — when to use the real Chrome and how to drive it.

## Install

```bash
cd ~/projects/agent-tools/modules/browser
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Or `./install.sh` from the repo root, which builds the venv and links the `browser-harness` shim into `~/.local/bin`.

## Run

`browser-harness`, `agt browser` and `bin/browser-harness` are the same command. Python goes in on stdin, with the helpers pre-imported:

```bash
browser-harness --doctor
browser-harness <<'PY'
new_tab("https://example.com")
print(page_info())
PY
```

## Upgrading

Bump the pin in `requirements.txt`, then `.venv/bin/pip install -r requirements.txt`. jev-ultrafast pins its own copy for its agent; the two are independent.
