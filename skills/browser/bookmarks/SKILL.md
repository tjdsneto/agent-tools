---
name: bookmarks
description: Snapshot and organize the person's Chrome bookmarks, and (only with their approval) write cleaned-up bookmarks back to Chrome. Use when the user says "organize my bookmarks", "dedupe/clean my bookmarks", "back up my bookmarks", "check for dead bookmarks", or wants to reorganize Chrome bookmark folders.
user-invocable: true
argument-hint: "[status | pull | organize | links | dupes | push]"
---

# bookmarks

Manages Chrome bookmarks via the **`bookmarks`** command (also `agt bookmarks`) under a strict **propose -> decide -> push** model. Never change Chrome without the person's explicit approval.

Config and data live in the bookmarks home: `$AGT_BOOKMARKS_HOME`, default `~/.config/agent-tools/bookmarks`. Below, `data/` means that home's `data/` folder. If a command says there is no home folder, `bookmarks pull` creates it; `config.toml` there is optional (`chrome_user_data_dir`, `chrome_profile`; see `modules/bookmarks/README.md`).

## Sync model — always start with `bookmarks status`

Three-way compare (last-pull snapshot = common ancestor) so drift is never guessed: `in-sync` / `pull` (Chrome moved ahead) / `push` (the home has local edits) / `conflict` (both). On `conflict`, stop and tell the person what each direction would lose — never resolve it silently.

## Workflow

1. **Pull** (safe anytime, read-only w.r.t. Chrome): `bookmarks pull` — snapshots Chrome and refreshes `data/current.json` + `data/current.md`, then prints status.
2. **Analyze**: read `data/current.json` / `data/current.md`; `bookmarks links` for dead links, `bookmarks dupes` for duplicate URLs. For each requested operation (dedupe, dead-links, re-categorization, folder cleanup) write an itemized **recommendation report** to `data/reports/<date>-<op>.md` — what you'd change and why. **Do not edit `current.json` yet.**
3. **Decide**: present the report; let the person approve / edit / reject (per-item or wholesale).
4. **Push**: edit `data/current.json` to reflect only approved decisions; `bookmarks view`; preview with `bookmarks push --dry-run`; then, **after the person has quit Chrome**, `bookmarks push`. Finish with `bookmarks pull` to snapshot the result.

## Rules

- **NEVER run `osascript … make new bookmark item` against Chrome — it CRASHES Chrome.** Measured on Chrome 151: the AppleScript create handler hits a SIGTRAP inside `NSCreateCommand performDefaultImplementation` and takes the whole browser down, losing the person's tabs. Reading (`get title/URL of bookmark item…`) and editing an existing item's `title`/`URL` are safe and apply live; **creating and deleting are not available at all.** So AppleScript can never add or remove a bookmark — file-based push (or chrome-bridge's single-node commands) is the only way.
- Never run `bookmarks push` (non-dry) without explicit approval AND Chrome quit.
- Chrome overwrites its Bookmarks file from memory when it exits or saves, so a push made while Chrome runs is silently erased. Use `bookmarks push --deferred` (waits for Chrome to exit, then writes) instead of `--allow-chrome-running`, which only demonstrates the loss.
- Dead links and duplicates are **reported**, never auto-deleted.
- Every push is preceded by an automatic backup snapshot (`data/snapshots/pre-apply-*.json`); snapshots are your undo.
- Default profile only, unless `config.toml` sets `chrome_profile` or `CHROME_PROFILE` is set.
- Write-back is **verified** on Chrome 151: the throwaway-profile probe confirmed Chrome accepts a checksum-less file and rebuilds the checksum. Re-run `python3 modules/bookmarks/scripts/checksum_probe.py` (from the agent-tools checkout) after a Chrome major upgrade.
- A push dropping >30% of bookmarks is refused as suspected corruption; `--force` overrides. Never pass `--force` on the person's behalf — a mass deletion is their call, every time.

See `modules/bookmarks/README.md` in agent-tools for script details and write-back mechanics.
