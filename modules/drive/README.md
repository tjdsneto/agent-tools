# drive — inventory of locally mounted Google Drive accounts

Inventories Google Drive accounts mounted on the Mac by Google Drive for Desktop, under a strict propose → decide → execute model. **v1 is read-only inventory**: it never writes to the mount.

**Skill:** [`skills/google/drive`](../../skills/google/drive/SKILL.md) — how an agent should use it.

`drive`, `agt drive` and `modules/drive/bin/drive` are the same command. Standard library only: it runs on system `python3` (3.11 or later, for `tomllib`); only `drive test` needs `pytest`.

## Home folder

Config and data live outside this repo, in `$AGT_DRIVE_HOME`, default `${XDG_CONFIG_HOME:-~/.config}/agent-tools/drive`:

| Path in the home | What |
|---|---|
| `config.toml` | optional: account name → mount |
| `data/<account>/inventory-<ts>.json` | every file walked; can be huge (tens of thousands of entries) |
| `data/<account>/inventory-<ts>.md` | the report |
| `data/<account>/taxonomy.md` | the draft organization logic, written once and never overwritten |

`data/` is created on the first run. If the home is versioned, gitignore `data/*/inventory-*.json` and keep the reports and the taxonomy.

### config.toml

```toml
[accounts.personal]
mount = "~/Library/CloudStorage/GoogleDrive-you@example.com/My Drive"

[accounts.work]
mount = "~/Library/CloudStorage/GoogleDrive-you@work.example/My Drive"
```

Google Drive for Desktop mounts each account under `~/Library/CloudStorage/GoogleDrive-<address>/`. With a mount configured, `drive inventory --account personal` needs no path. Without `config.toml`, pass the mount; leaving it out then fails with one line naming the config path and `AGT_DRIVE_HOME`.

## Usage (no changes to Drive)

```sh
drive inventory --account personal              # the configured mount
drive inventory "<mount>" --account personal     # any folder
drive inventory --account work --hash            # content-verify duplicates
```

Writes `data/<account>/inventory-<ts>.{json,md}` and, the first time, `taxonomy.md`. The report has totals by category (native doc, media, document, archive, code-or-junk, other), the biggest top-level folders and files, duplicate clusters, same-name clusters (`Report.pdf` next to `Report (1).pdf`), and the native Google docs with their ids for a later export.

**Duplicates are candidates by default.** Without `--hash` they are files of identical size, found with no file reads, because reading a streamed Drive file forces it to download. `--hash` content-hashes the same-size files to confirm them (full SHA-1 up to 200 MB, a size plus first/last 64 KB sample above that); it is slow on a large drive.

## Later passes (not built yet)

Dedupe, reorganize (disk `mv`/`rm`), remove code junk, and extract-to-preserve (native-doc export through the Drive API, then copy the keepers somewhere you own). Each is approval-gated and gets its own design.

## Tests

```bash
cd modules/drive && python3 -m pytest tests -q
```

The tests walk `tests/fixtures/mount`, never a live Drive, and check the mount is untouched afterwards.
