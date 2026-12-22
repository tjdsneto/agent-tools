# Skill name prefixes in `agt skills` — design

Date: 2026-12-22. Status: draft, awaiting Tiago's approval. Registry topic: tp-nws5.

## Intent

Tiago wants to tell at a glance where an installed skill came from. A skill installed through the AM Skills wrapper should read `amskills:occams-razor`; one of agent-tools' own should read `agt:agent-inbox`. `agt skills` stays the one tool every install delegates to: a config names folders of skills and the harnesses each one reaches, and now, optionally, a prefix for each folder.

This is part 1 of 2. Part 2, a separate design, moves agent-tools' hooks (registry presence, secret-guard, skill-sauce) into one `agt` plugin per harness. It also covers the `agent-registry` skill, which `modules/registry/plugin/install` installs today rather than `agt skills`.

## Goals

- A prefix is set per skill source in config. A source without one installs exactly as today.
- agent-tools' own skills (`skills/`) get the prefix `agt`.
- The prefixed name shows in every enabled harness: Claude Code, Cursor, Codex, Antigravity, DeepSeek Harness (dsh), Hermes.
- In Claude Code and Cursor, an installed skill stays a live link: an edit in the source is seen at once.

## Non-goals

- The hooks plugin and the `agent-registry` skill (part 2).
- Renaming skill folders in their sources, or editing a source's `SKILL.md`.
- Prefixes for skills that reach a harness some other way (Claude plugins such as `tn:*`, Cursor's own skills).

## Anti-goals

- A copy that goes stale without anyone noticing. Codex's `agent-registry` plugin copy is from 2026-11-17, still points at the old `~/projects/agent-registry` path, and Codex lists that skill twice. This design must not add another one of those.
- A skill that silently disappears from a harness. dsh drops a skill whose name contains `:`.
- Touching anything at a destination that `agt skills` does not own (the ledger rule stays).

## What the harnesses do (tested 2026-12-22)

A probe skill was linked into each skill root as folder `zz-probe-folder` with `name: zz-probe-front` in its `SKILL.md`, next to a second probe named `zzprobe:colon` (folder and `name:`). A fresh session of each harness was asked which names it saw. Claude's result is this session's own skill list; the other harnesses' results are what their agent reported.

| Harness | Name comes from | `:` in a name |
|---|---|---|
| Claude Code | folder | accepted (listed as `zz-probe-folder (zz-probe-front)` and `zzprobe:colon`) |
| Cursor | folder | accepted |
| Codex | `SKILL.md` `name:` | accepted |
| Antigravity | `SKILL.md` `name:` | accepted |
| dsh | `SKILL.md` `name:` | the skill was not listed |
| Hermes | not tested | not tested |

A second probe had the generated-folder layout below: a real folder holding a `SKILL.md` with the prefixed `name:`, and a `references/` symlink to a folder elsewhere. Codex, Antigravity and dsh each read a file through that symlink and printed its contents. Antigravity in headless mode first refused the read for lack of a `read_file` permission, as it does for any file outside the workspace; with permissions auto-approved in plan mode, it read the file.

Plugin skills, checked the same day: Claude and Codex show `<plugin>:<skill>`; Cursor and Antigravity reported plugin skills with no prefix; dsh plugins are Cordis code and carry no skills.

## Approaches

1. **A plugin per harness, as the registry does.** Only Claude and Codex show the plugin prefix. Codex, Cursor and Antigravity install a plugin as a copy, which is how the Codex registry copy went stale; dsh plugins carry no skills at all. Rejected.
2. **The prefixed name written into the source `SKILL.md`.** One link per harness, all live. But the prefix stops being config: the AM Skills wrapper would rewrite every fetched file and agent-tools would rename its skills in the repo. And dsh would lose every `:` name unless every harness used `-`. Rejected.
3. **The prefixed name generated at install (chosen by Tiago).** The source is untouched; the prefix comes from config. Where a harness takes the name from the folder, the link itself carries it. Where it takes it from `SKILL.md`, `agt skills` builds a small generated folder with the name rewritten.

## Design

### Config

User config (`~/.config/agent-tools/config.toml`), on a source:

```toml
[[skills.source]]
path = "../skills/amskills"
prefix = "amskills"            # optional; leave it out and the source installs as today
```

Manifest (`manifest.toml`), agent-tools' own prefix and two per-harness keys:

```toml
[skills]
prefix = "agt"                 # applied to every skill in agent-tools' skills/

[harness.claude]
skill_name = "folder"          # this harness names a skill after its folder

[harness.dsh]
prefix_separator = "-"         # this harness drops names that contain ":"
```

- `skill_name` is `"folder"` for Claude and Cursor. Every other harness defaults to `"frontmatter"`, Hermes included until it is tested.
- `prefix_separator` defaults to `":"`. Only dsh sets `"-"`.
- A prefix must match `^[a-z0-9][a-z0-9-]*$`. A bad one is a config error and the source is skipped with a warning.
- The installed name is `<prefix><separator><name>`: `agt:agent-inbox`, and in dsh `agt-agent-inbox`.

These key names are my call; the builder may rename them if they read better next to the existing keys.

### Install, per harness kind

**Folder-name harness (Claude, Cursor).** The destination is `<skill_root>/<installed name>`, a directory symlink to the source skill folder, exactly as today except for the name. It stays live.

**Frontmatter-name harness (Codex, Antigravity, dsh, Hermes).** `agt skills` builds a generated folder and links the destination to it:

- Location: `$XDG_STATE_HOME/agent-tools/generated-skills/<harness>/<installed name>/` (default `~/.local/state/agent-tools/...`). One folder per harness, because the separator can differ.
- `SKILL.md`: the source `SKILL.md` with only the `name:` value in its leading `---` frontmatter block replaced by the installed name. Every other byte stays the same. A `SKILL.md` with no frontmatter, or none with a `name:` key, is not installed in that harness; the run warns and goes on.
- Every other top-level entry of the source skill folder (`scripts/`, `references/`, files): a symlink to that entry in the source.
- Destination: `<skill_root>/<installed name>`, a directory symlink to the generated folder.
- The ledger entry records the generated folder as its target, plus the source skill folder and the sha256 of the source `SKILL.md` it was built from.

Each run rebuilds a generated folder when the source `SKILL.md` hash or its list of top-level entries has changed (a new action kind, `regenerate`), and leaves it alone otherwise (`noop`). `agt skills status` shows a generated folder as `stale` when its source `SKILL.md` changed since the last install. That is how the copy cannot go stale silently. `./install.sh` in tjdsneto-setup already runs `agt skills install`, so the usual install refreshes them.

A generated folder that is no longer wanted is removed together with its ledger entry, the same way an unwanted link is removed today. Nothing outside `generated-skills/` and the ledger's own destinations is written.

Each output line for a generated entry names the source skill folder as well as the generated target. The AM Skills wrapper filters `agt skills install` output by its folder's path (`tjdsneto-setup/bin/am-skills`, `link()`), and it must still find its lines.

### Migration

On the first run with prefixes, each existing unprefixed link from the ledger is no longer wanted. It is removed, and the prefixed destination is created in the same run, using the existing `remove` and `create` mechanics. Collisions are checked on the installed name, so a prefixed skill no longer collides with an unprefixed one of the same base name.

The `agt:` namespace belongs to `skills/` alone. Part 2's `agt` plugin carries hooks only, and it moves the `agent-registry` skill into `skills/`, where this design installs it as `agt:agent-registry` (my call). A Claude or Codex plugin named `agt` that shipped skills would otherwise show the same `agt:<skill>` names as this design.

### What breaks when names change (fixed in the same change)

- `skills/transcribe-video/SKILL.md` reads `${CLAUDE_SKILL_DIR}/../download-video/...`, a path to a sibling folder by its old name. It also falls back to `$HOME/.claude/skills/transcribe-video`.
- `skills/download-video/SKILL.md` and `skills/chatgpt-handoff/SKILL.md` fall back to `$HOME/.claude/skills/<name>`.
- `modules/skill-manager` is in scope (my call: shipping without it would break its scheduled refresh job, `com.tjdsneto.skill-manager-refresh`). Found by the builder check:
  - `inventory.py` names a skill by its frontmatter `name:`, so one skill would split into `conversation` (Claude and Cursor read the unchanged source), `agt:conversation` and `agt-conversation`. It must group an installed skill under its source skill, using the ledger's source folder.
  - It finds a skill's canonical path with `resolve()`, which would land in `generated-skills/`. It must use the source folder instead.
  - It guesses a skill's home as `agent-tools/skills/<name>` from the installed name. It must strip the prefix, or read the ledger.
  - `build.py` stops with an error when the taxonomy names and the inventory names differ; the fixes above keep them equal.
  - `data/identity-registry.json` lists `~/.claude/skills/conversation` and the Cursor and Codex equivalents.
  - The shipper restarts `com.tjdsneto.skill-manager` on merge, as `.ana/boundaries.md` already says for changes under `modules/skill-manager/`.
- tjdsneto-setup `ai/instructions/codex/AGENTS.md` and `ai/codex/phone-trays-snippet.md` name `~/.codex/skills/chatgpt-pickup`.
- Instructions and hooks that mention a skill by its bare name ("load the `conversation` skill") stay as they are. Instructions already call the plugin skill `ana-learnings:ana-project` just `ana-project`. Whether agents always make that match has not been tested, so this is a risk to watch, not a change.

The builder greps agent-tools, tjdsneto-setup, cockpit and ana for `skills/<name>` paths again before shipping, since this list was made on 2026-12-22.

### tjdsneto-setup

After agent-tools ships, `ai/agent-tools/config.toml` adds `prefix = "amskills"` to the amskills source. The tn and shared sources keep no prefix. That is a separate commit in tjdsneto-setup.

## Tests

In `tests/test_skills_linker.py`:

- a user source with a prefix, and one without (unchanged behaviour);
- agent-tools' skills with the manifest prefix;
- a folder-name harness gets a link to the source; a frontmatter-name harness gets a generated folder;
- dsh gets `-` as the separator;
- the frontmatter rewrite changes only the `name:` value, byte for byte, including a `name:` that is quoted or missing;
- a `SKILL.md` change makes `status` report `stale` and the next `install` `regenerate`;
- a skill without frontmatter is skipped with a warning in frontmatter-name harnesses only;
- migration from a ledger of unprefixed links;
- a generated folder that is no longer wanted is removed;
- collisions are checked on installed names.

Live check after install: a fresh session in each harness lists `agt:conversation` and `amskills:occams-razor` (in dsh, `agt-conversation` and `amskills-occams-razor`), and can read a file under a symlinked `scripts/` or `references/` of a generated folder (the probe above passed in Codex, Antigravity and dsh). The skill-manager inventory lists each skill once, under its source name.

## Open question for Tiago

**What refreshes a generated folder after its source `SKILL.md` changes?** In Claude and Cursor an edit is live. In Codex, Antigravity and dsh it waits for the next `agt skills install`. `am-skills install`, `sync` and `remove` already run that install. But edits to agent-tools' skills reach `main` through the shipper, whose restart step never runs it, and Tiago also edits skills in the main checkout directly. Options:

- **Session start (recommended).** The agent-tools session-start hook rebuilds any stale generated folder. It touches only folders under `generated-skills/` and never creates or removes a link. It catches both a shipper merge and a direct edit, and it costs a hash check of about 45 `SKILL.md` files.
- **Shipper step.** The shipper runs `agt skills install` after a merge that changes `skills/`. This changes `.ana/boundaries.md`, which only Tiago can amend, and it misses direct edits.
- **Status only.** `agt skills status` reports `stale`, and nothing refreshes by itself. A generated folder stays stale until someone runs install.

## Left to the builder

- Exact key names, action names and the generated folder path, within the shape above.
- How `status` prints `stale`.
- Whether Hermes is tested live now or left on the frontmatter default.
