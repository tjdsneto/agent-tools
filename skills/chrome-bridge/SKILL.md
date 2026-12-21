---
name: chrome-bridge
description: Operate the chrome-bridge daemon + unpacked Chrome extension — a live command channel into a running Chrome (bookmark change journal, bookmarks.tree/count, single-bookmark create/remove/update). Use when the user mentions chrome-bridge, wants to send a command to their browser, asks why the bridge or its daemon is down, asks about the bookmark change journal, or is adding a browser capability. NOT for the file-based bookmarks capability (pull/push/dupes/links) — that is the `bookmarks` skill.
---

# chrome-bridge

Live channel between local agents and a running Chrome: a stdlib-Python daemon under launchd (`com.tjdsneto.chrome-bridge`) plus an unpacked MV3 extension. Code and extension live in agent-tools' `modules/chrome-bridge/`; the token, extension id, port, journal and log live in the home folder `$AGT_CHROME_BRIDGE_HOME/data/` (default `~/.config/agent-tools/chrome-bridge/data/`). Full internals in `modules/chrome-bridge/README.md`.

## Diagnose first — three failures, not two

```sh
chrome-bridge status
```

| Verdict | Fix |
|---|---|
| `DAEMON DOWN` | `chrome-bridge start`, or `launchctl kickstart gui/$(id -u)/com.tjdsneto.chrome-bridge` |
| `DAEMON UP, CHROME NOT TALKING` | Chrome running? extension enabled in `chrome://extensions`? does the home's `data/extension-id` match the card? |
| `NOT THE BRIDGE` | something else holds the port: `lsof -nP -iTCP:8787 -sTCP:LISTEN` |

**A moved extension folder produces the second one.** Chrome derives an unpacked extension's id from its folder's absolute path (the manifest has no `key`), so loading it from a new path changes the id, and the daemon 403s every poll until the home's `data/extension-id` holds the new id and the daemon is restarted (`launchctl kickstart -k gui/$(id -u)/com.tjdsneto.chrome-bridge`). That file is the only place the id is pinned: no native-messaging manifest, no other allowlist.

Never diagnose by reading Chrome's profile `Preferences` — it is buffered in memory while Chrome runs, exactly like the `Bookmarks` file.

## Send a command

```sh
chrome-bridge cmd bookmarks.count
chrome-bridge cmd bookmarks.tree
```

A command issued while Chrome is closed is **queued** and applies when Chrome returns. Do not wrap this in a retry loop — the daemon already queues (100 max, 90s ceiling per command), and a retry would double-send.

## Change journal

Bookmark changes land in the home's `data/journal/YYYY-MM.jsonl`, one raw Chrome event per line. `bookmarks status` summarises it.

The journal is **observation, not truth**. `bookmarks pull` is still the only thing that refreshes `current.json`. Never reconstruct bookmark state from the journal.

## Hard rules

- **Never run AppleScript `make new bookmark item`.** It crashes Chrome 151 (SIGTRAP in `NSCreateCommand`) and took down a real browser. This capability exists because of that.
- **Writes are `bookmarks.create`, `bookmarks.remove` and `bookmarks.update` only — one node at a time.** `remove` and `update` require `expectUrl` and refuse unless the id really points at that url (ids are small reused integers, so a stale one must not touch something real); both refuse folders. `update` returns the previous title/url because `onChanged` records only the new ones — the journal cannot tell you what a bookmark used to be. **Do not add `move`, or any declarative `apply`/`sync`**, without plan 2's reconciler and >30% loss guard — those compute deletions from `current.json`, where a malformed file deletes hundreds. `bookmarks push` still uses the file path with Chrome closed. Recovery for a bad single-node write: the bookmarks home's `data/snapshots/` (and its git history, if the home is under git).
- **Neither half hot-reloads. Check versions before believing a symptom.** `chrome-bridge status` prints `STALE EXTENSION` when the version the extension declares on its poll differs from `modules/chrome-bridge/extension/manifest.json` — that is the reliable signal a reload is needed, instead of guessing from an "unknown command" error. **Bump `manifest.json` and add a `CHANGELOG.md` entry in the same commit** for any change under `extension/` (a test asserts the two agree). After editing anything under `daemon/`, restart the daemon yourself: `launchctl kickstart -k gui/$(id -u)/com.tjdsneto.chrome-bridge` — a running daemon keeps serving the old code, and no version check catches that one.
- **Editing extension files does not reload the extension.** MV3 service workers do not hot-reload: after changing anything under `modules/chrome-bridge/extension/`, the person must click the reload icon, or the old code keeps running and a new command returns "unknown command". **When asking for that reload, link them straight to the card** — `chrome://extensions/?id=<contents of the home's data/extension-id>` — rather than saying "go to chrome://extensions and find it". If `status` still says stale after a reload, the loaded copy is from another folder: remove that card and Load unpacked from `modules/chrome-bridge/extension`. Confirm what is live with `chrome-bridge cmd bridge.commands`.
- **Do not add a `bridge.reload` command.** `chrome.runtime.reload()` fires but leaves the service worker dormant indefinitely (alarms are cleared by the reload, so nothing revives it), so it silently disables the bridge — worse than the click it replaces. Measured; see `modules/chrome-bridge/extension/features/bridge.js`.
- **Never add `host_permissions` to the extension manifest.** They make Chrome bypass CORS, and a non-CORS request carries no `Origin` — the header the daemon authenticates by. Auth breaks silently with every request 403ing.
- **Never widen the CORS echo to `*`.** It is the pinned extension origin on purpose; a wildcard opens the daemon to every page in the browser.
- **Do not raise the poll park above 30s.** An MV3 worker dies at exactly 30.0s of no dispatched events; outstanding I/O does not count.
- **Never print or copy the home's `data/token`.** `chrome-bridge cmd` reads it for you.
- A new capability is one file under `extension/features/` calling `register()`. If a change needs edits to `sw.js`, `transport.js`, `registry.js` or the daemon, stop and reconsider — the spine is meant to be feature-agnostic.

## Tests

```sh
chrome-bridge test                                    # daemon + CLI suite
CHROME_BRIDGE_E2E=1 chrome-bridge test -k integration # real throwaway Chrome, opt-in
```

The extension JavaScript has no unit tests by design (no JS runner). The integration test is its only coverage — if you change extension JS, run it.
