# chrome-bridge extension — changelog

The version in `manifest.json` is what a *loaded* extension reports on every poll, and
`chrome-bridge status` compares it against this folder. That is the only reliable way to know
whether the browser is running the code on disk: **MV3 service workers do not hot-reload**,
so editing files here changes nothing until the extension is reloaded.

**Bump the version in `manifest.json` and add an entry here in the same commit** whenever
anything under `modules/chrome-bridge/extension/` changes. A test asserts the two agree, so a
bump without an entry (or the reverse) fails the suite.

Reload after any change: `chrome://extensions/?id=<contents of the home's data/extension-id>`,
then confirm with `chrome-bridge cmd bridge.commands`.

## 1.1.1 — 2026-12-13

Moved into agent-tools (`modules/chrome-bridge/extension`). No behaviour change.

- The manifest description no longer names the repo it used to live in.
- An unpacked extension's id comes from its folder's path, so loading it from the new folder
  gives a new id: put that id in the home's `data/extension-id` and restart the daemon.

## 1.1.0 — 2026-08-11

Writes, and the plumbing to tell whether the browser is up to date.

- **`bookmarks.create`** — additive write, applied live, with a readback.
- **`bookmarks.remove`** — requires `expectUrl` and refuses unless the id really points at
  that url; refuses folders. Ids are small integers Chrome reuses, so a stale one must not
  delete something real.
- **`bookmarks.update`** — same guard. Returns the **previous** title and url as well as the
  new ones, because `chrome.bookmarks.onChanged` reports only the new values; the reply is
  the only record of what was overwritten.
- **`bridge.commands`** — what the extension has actually loaded, so a missing command is
  diagnosed directly instead of via an "unknown command" error.
- The poll now declares the extension's version, which `/health` surfaces as
  `extension_version` so `chrome-bridge status` can flag a stale extension.
- Deliberately **not** added: `bridge.reload`. `chrome.runtime.reload()` leaves the service
  worker dormant indefinitely (alarms are cleared by the reload), so it would silently
  disable the bridge. See `features/bridge.js`.

## 1.0.0 — 2026-08-09

Initial extension: the spine plus read-only bookmarks.

- `registry.js` — one `COMMANDS` map; CLI, keyboard shortcut and popup are all callers.
- `transport.js` — long-poll transport. 25s park (under the measured 30.0s MV3 idle kill)
  and a 30s alarm as the real keepalive; 30s backoff on 401/403.
- `bookmarks.tree`, `bookmarks.count`, and change events forwarded to the journal.
- Popup and `Ctrl+Shift+B` health notification.
- No `host_permissions`, on purpose: they make Chrome bypass CORS, and a non-CORS request
  carries no `Origin` — the header the daemon authenticates by.
