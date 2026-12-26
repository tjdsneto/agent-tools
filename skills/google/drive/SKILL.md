---
name: drive
description: Inventory and organize the person's Google Drive accounts (for example personal and work) from their local Google Drive for Desktop mounts, under a propose → decide → execute model, via the `drive` CLI. Use when they say "inventory my drive", "organize my google drive", "what's in my drive", "find duplicate or junk files in drive", or want to clean up or preserve Drive content. v1 = read-only inventory + report.
user-invocable: true
argument-hint: "[inventory <account>]"
---

# drive

Manages Google Drive through the `drive` command (same as `agt drive`) under **propose → decide → execute**. v1 only inventories, read-only; acting passes (dedupe, reorganize, extract) are future work and stay approval-gated. Full docs: `modules/drive/README.md` in agent-tools.

The home folder is `$AGT_DRIVE_HOME`, default `~/.config/agent-tools/drive/`. Its `config.toml` maps account names to mounts (`[accounts.<name>].mount`); reports land in its `data/<account>/`.

## Workflow (v1)

1. **Inventory** an account (read-only, safe): `drive inventory --account <name>`. If no mount is configured for that account, find it under `~/Library/CloudStorage/GoogleDrive-*/My Drive` and pass it: `drive inventory "<mount>" --account <name>`. Add `--hash` only when the person wants duplicates confirmed: it reads every same-size file, which forces streamed Drive files to download.
2. **Review** `data/<account>/inventory-<ts>.md` in the home: totals, biggest folders and files, duplicate clusters, same-name clusters, code-or-junk candidates, the native-doc list, preservation candidates.
3. **Draft or evolve** `data/<account>/taxonomy.md`: the organization logic later passes will apply.

## Rules

- v1 makes **no changes** to Drive. Never move or delete a mounted file without explicit approval; that is a future acting pass with its own design.
- A work Drive is corporate and shared: inventory is safe, and any future action must respect files shared with or owned by others.
- Preserve out of work: historical-value items in a work Drive should be extracted somewhere the person owns before the account can be lost (future pass).
