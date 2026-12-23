# Skill Name Prefixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `agt skills install` installs each skill under a name that carries its source's prefix (`agt:agent-inbox`, `amskills:occams-razor`; `-` in dsh), linking straight to the source where the harness names skills by folder and building a generated folder where it names them by `SKILL.md`.

**Architecture:** Two small new modules hold the pure parts: `naming.py` (the installed name and the frontmatter rewrite) and `generated.py` (building and checking a generated folder). The linker (`skills.py`) gains a prefix and a naming mode per harness in `collect`, a `regenerate` action in `plan`, and building and removing generated folders in `apply`. The skill-manager inventory learns to read a generated folder's marker so it still sees one skill per source.

**Tech Stack:** Python 3.11+ standard library (`tomllib`, `hashlib`, `json`, `os`, `pathlib`). Tests run with Homebrew's Python as plain scripts.

**Spec:** `docs/superpowers/specs/2026-12-22-skill-name-prefix-design.md`

**Issue:** ana 0178 (`.ana/issues/0178-skill-name-prefixes.md`).

## Global Constraints

- Work on branch `tn/feat/0178-skill-name-prefixes` in the worktree `/Users/tjdsneto/projects/agent-tools-wt/0178-skill-name-prefixes`. Never commit on the main checkout. Only the shipper merges and pushes `main`.
- Run Python with `/opt/homebrew/bin/python3` (the system Python has no `tomllib`).
- Tabs in new files only where the file's language uses them; the existing Python uses 4 spaces. Follow the existing file.
- A prefix matches `^[a-z0-9][a-z0-9-]*$`. A bad prefix is warned about and that source is skipped.
- Installed name: `<prefix><separator><name>`. Separator `":"` by default, `"-"` where the harness sets `prefix_separator = "-"` (dsh only).
- `skill_name = "folder"` for Claude and Cursor; every other harness, Hermes included, is `"frontmatter"`.
- agent-tools' own prefix: `manifest.toml` `[skills] prefix = "agt"`. A manifest without `[skills]` has no prefix (the test manifests rely on this).
- Generated folders live under `$XDG_STATE_HOME/agent-tools/generated-skills/<harness>/<installed name>/` (default `~/.local/state/...`).
- Nothing is refreshed on its own: a changed, removed or added skill needs `agt skills install`. `status` shows a stale generated folder as `stale`.
- `--dry-run` and `status` write nothing, generated folders included.
- Never write outside `generated-skills/` and the ledger's own destinations.

## Review Focus

1. **Second run churns.** Running `install` twice must give all `noop`, generated folders included: the entry list and hash must be stable. Test: `test_generated_second_run_is_noop` (Task 4).
2. **Source skill deleted or renamed.** Its generated folder and the link to it both go, and no dangling link is left. Test: `test_generated_removed_when_skill_gone` (Task 4).
3. **Old ledger.** A ledger written before this change (entries without `skill` or `generated`) loads, and its unprefixed links migrate. Test: `test_migrates_unprefixed_ledger` (Task 5).
4. **CRLF or quoted `name:`.** The rewrite keeps every other byte, line endings included. Tests: `test_rewrite_keeps_crlf`, `test_rewrite_quoted_name` (Task 1).
5. **A user source whose prefix is also `agt`.** Collisions are checked on the installed name, so the first provider wins and the second is warned about. Test: `test_prefix_collision_on_installed_name` (Task 3).

---

### Task 0: Worktree

- [ ] **Step 1: Create the worktree**

```bash
git -C /Users/tjdsneto/projects/agent-tools worktree add -b tn/feat/0178-skill-name-prefixes /Users/tjdsneto/projects/agent-tools-wt/0178-skill-name-prefixes main
```

Expected: `Preparing worktree (new branch 'tn/feat/0178-skill-name-prefixes')`. Every later path is relative to that worktree.

- [ ] **Step 2: Baseline the suites**

Run: `/opt/homebrew/bin/python3 tests/test_skills_linker.py && /opt/homebrew/bin/python3 tests/test_user_config.py && bash tests/test_manifest.sh && /opt/homebrew/bin/python3 modules/skill-manager/test_inventory.py`
Expected: each prints its OK line (`OK test_skills_linker`, …) or `OK` from unittest. Record any failure that is already there before changing code.

### Task 1: Naming

**Files:**
- Create: `modules/skills/naming.py`
- Test: `tests/test_skill_naming.py` (same plain-script runner style as `tests/test_skills_linker.py`)

**Interfaces:**
- Produces: `PREFIX_RE: re.Pattern`; `valid_prefix(value) -> bool`; `installed_name(name: str, prefix: str | None, separator: str = ":") -> str`; `rewrite_name(text: str, new_name: str) -> str | None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_installed_name():
    assert naming.installed_name("agent-inbox", "agt") == "agt:agent-inbox"
    assert naming.installed_name("agent-inbox", "agt", "-") == "agt-agent-inbox"
    assert naming.installed_name("agent-inbox", None) == "agent-inbox"

def test_valid_prefix():
    assert naming.valid_prefix("amskills") and naming.valid_prefix("a-1")
    assert not any(naming.valid_prefix(v) for v in ("", "-a", "A", "a:b", "a b", 3, None))

def test_rewrite_replaces_only_name():
    text = "---\nname: occams-razor\ndescription: x\n---\n\nbody name: occams-razor\n"
    assert naming.rewrite_name(text, "amskills:occams-razor") == text.replace("name: occams-razor\n", "name: amskills:occams-razor\n", 1)

def test_rewrite_quoted_name():
    assert naming.rewrite_name('---\nname: "a"\n---\n', "p:a") == '---\nname: "p:a"\n---\n'

def test_rewrite_keeps_crlf():
    assert naming.rewrite_name("---\r\nname: a\r\nx: 1\r\n---\r\n", "p:a") == "---\r\nname: p:a\r\nx: 1\r\n---\r\n"

def test_rewrite_refuses_without_frontmatter_or_name():
    assert naming.rewrite_name("alpha\n", "p:a") is None
    assert naming.rewrite_name("---\ndescription: x\n---\n", "p:a") is None
    assert naming.rewrite_name("---\nname: a\n", "p:a") is None  # no closing ---
```

- [ ] **Step 2: Run, expect failure**

Run: `/opt/homebrew/bin/python3 tests/test_skill_naming.py`
Expected: FAIL (`ModuleNotFoundError: modules.skills.naming`).

- [ ] **Step 3: Implement `modules/skills/naming.py`**

Only the first top-level `name:` line between the opening `---` line and the next `---` line is touched. The value keeps its quote style: when the old value is wrapped in `"` or `'`, the new one is wrapped the same way. The line ending of that line is kept.

- [ ] **Step 4: Run, expect pass**

Run: `/opt/homebrew/bin/python3 tests/test_skill_naming.py`
Expected: `OK test_skill_naming`.

- [ ] **Step 5: Commit** `feat(skills): installed names and frontmatter name rewrite (0178)`

### Task 2: Generated folders

**Files:**
- Create: `modules/skills/generated.py`
- Test: `tests/test_skill_generated.py`

**Interfaces:**
- Consumes: `naming.rewrite_name`.
- Produces:
  - `MARKER = ".agt-source"` (JSON: `{"source": str, "name": str, "skill_md_sha256": str, "entries": [str]}`);
  - `generated_root(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path` (same `XDG_STATE_HOME` rule as `skills.ledger_path`);
  - `entries(skill: Path) -> list[str]`: sorted top-level names except `SKILL.md` and names starting with `.`;
  - `skill_md_hash(skill: Path) -> str`;
  - `build(skill: Path, folder: Path, name: str) -> None`: raises `ValueError` when `rewrite_name` returns `None`;
  - `read_marker(folder: Path) -> dict | None`;
  - `is_current(folder: Path, skill: Path) -> bool`.

- [ ] **Step 1: Write the failing tests**

Tests build a source skill in a temp dir (`SKILL.md` with frontmatter, a `scripts/run.sh`, a `references/` dir, a `.hidden` file):

- `test_build_layout`: after `build(skill, out / "p:a", "p:a")`, `out/p:a/SKILL.md` is a real file whose text equals `rewrite_name(source text, "p:a")`; `scripts` and `references` are symlinks whose `os.readlink` equals `str(skill / "scripts")` and `str(skill / "references")`; `.hidden` is absent; the marker holds the source path, `"p:a"`, the source hash and `["references", "scripts"]`.
- `test_build_replaces_existing_folder`: building twice with a changed source leaves no leftover entry from the first build and no temp folder beside it.
- `test_build_refuses_without_name`: `ValueError`, and `out/p:a` does not exist.
- `test_is_current`: true right after `build`; false after the source `SKILL.md` changes; false after a new top-level entry appears in the source; false when the marker is missing.
- `test_generated_root_honours_xdg`: `generated_root({"XDG_STATE_HOME": "/s"}) == Path("/s/agent-tools/generated-skills")`, and with no variable it is `home / ".local/state/agent-tools/generated-skills"`.

- [ ] **Step 2: Run, expect failure**

Run: `/opt/homebrew/bin/python3 tests/test_skill_generated.py` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement `modules/skills/generated.py`**

`build` writes into a temp folder beside `folder` (`.<name>.agt-build-<pid>`), then swaps it in with `os.replace` (remove the old folder first with `shutil.rmtree` only when it carries a marker; a folder without a marker raises `OSError("not a generated folder")`).

- [ ] **Step 4: Run, expect pass** — `OK test_skill_generated`.

- [ ] **Step 5: Commit** `feat(skills): build and check generated skill folders (0178)`

### Task 3: Config, manifest and `collect`

**Files:**
- Modify: `lib/user_config.py` (`Source`, `sources`, `validate`)
- Modify: `modules/skills/skills.py` (`Want`, `collect`, new `_naming`)
- Modify: `manifest.toml` (`[skills] prefix = "agt"`; `skill_name = "folder"` on `[harness.claude]` and `[harness.cursor]`; `prefix_separator = "-"` on `[harness.dsh]`; the header comment lists the two keys)
- Test: `tests/test_user_config.py`, `tests/test_skills_linker.py`

**Interfaces:**
- Consumes: `naming.installed_name`, `naming.valid_prefix`, `naming.rewrite_name`, `generated.generated_root`.
- Produces:
  - `Source(path: Path, engines: list[str] | None, prefix: str | None)`;
  - `skills._naming(manifest: dict, harness: str) -> tuple[str, str]` → `(mode, separator)`, mode `"folder"` or `"frontmatter"`;
  - `Want(name, target, dest, harnesses, source, skill: Path, generated: bool)`: `name` is the installed name, `skill` the source skill folder, `target` the source skill folder (folder mode or no prefix) or the generated folder (`generated_root() / harness / name`) when `generated` is true.

A skill is generated only when its source has a prefix and the harness is in frontmatter mode. A source with no prefix behaves exactly as today in every harness.

- [ ] **Step 1: Write the failing tests**

In `tests/test_user_config.py`: `test_source_prefix_read` (`prefix = "amskills"` → `Source.prefix == "amskills"`, missing → `None`); `test_bad_prefix_warns` (`prefix = "A:b"` → a warning naming `skills.source #1.prefix`, no error).

In `tests/test_skills_linker.py`, a helper `prefixed_world(w)` appends `[harness.codex]` and `[harness.dsh]` roots plus `skill_name = "folder"` on claude and cursor and `prefix_separator = "-"` on dsh to the temp manifest, and writes `beta/SKILL.md` as `---\nname: beta\n---\nbeta\n`:

- `test_prefix_folder_harness_links_source`: config `prefix = "amskills"`, harnesses claude and codex → `~/.claude/skills/amskills:beta` links to `source/beta`.
- `test_prefix_frontmatter_harness_gets_generated`: the same run → `~/.codex/skills/amskills:beta` links to `state/agent-tools/generated-skills/codex/amskills:beta`, whose `SKILL.md` says `name: amskills:beta`.
- `test_dsh_uses_hyphen`: harness dsh → `~/.dsh/skills/amskills-beta`, `name: amskills-beta`.
- `test_manifest_prefix_for_agent_tools_skills`: temp manifest gets `[skills]\nprefix = "agt"\n` → `~/.claude/skills/agt:alpha`.
- `test_no_frontmatter_skipped_only_where_generated`: `alpha/SKILL.md` has no frontmatter and the manifest prefix is set → linked as `agt:alpha` in claude; in codex not installed, with a warning naming alpha and codex.
- `test_prefix_collision_on_installed_name`: a second source with `prefix = "agt"` holding `alpha` → the first provider wins at `agt:alpha`, and the warning names both paths.
- `test_unprefixed_source_unchanged`: no prefix → today's names and targets in every harness, codex included (no generated folder).

- [ ] **Step 2: Run, expect failure** — the new cases fail; the old ones still pass.

- [ ] **Step 3: Implement**

`sources` passes the raw `prefix` value through. `collect` skips a source whose `prefix` key is present but fails `valid_prefix`, with the warning `skill source <raw> has an invalid prefix <value>; skipped`. `validate` adds a warning for the same case, for `scripts/manifest config check` (`main` discards `validate`'s warnings, so the run shows only `collect`'s). The generated target uses `generated.generated_root(home=home)` with the `home` `collect` already receives.

- [ ] **Step 4: Run, expect pass** — all of `test_user_config.py`, `test_skills_linker.py` and `bash tests/test_manifest.sh`.

- [ ] **Step 5: Commit** `feat(skills): per-source prefix and per-harness naming in collect (0178)`

### Task 4: `plan`, `apply` and `status` for generated folders

**Files:**
- Modify: `modules/skills/skills.py` (`Action`, `plan`, `_settle`, `apply`, `_entry`, `_line`, `main`, `adopt_roots`)
- Test: `tests/test_skills_linker.py`

**Interfaces:**
- Consumes: `Want.skill`, `Want.generated` (Task 3); `generated.build`, `generated.is_current`, `generated.read_marker`, `generated.generated_root` (Task 2).
- Produces:
  - `Action` gains `skill: Path | None = None` and `generated: bool = False`;
  - new kind `regenerate`;
  - ledger entries for generated links add `"skill": str` and `"generated": true`.

Rules:
- `create`/`retarget` with `generated`: `apply` builds the folder first, then links. With `--dry-run` nothing is built.
- `_settle` counts a generated install as readable when `skill / "SKILL.md"` is a file, since `apply` writes the folder before the link.
- A destination already linked to its generated folder: `noop` when `is_current`, else `regenerate` (reason `SKILL.md or its entries changed since it was built`). `apply` rebuilds in place and keeps the link.
- A generated ledger entry that is no longer wanted: `remove` unlinks the destination, then deletes the generated folder (only if it carries a marker).
- `adopt_roots` includes `generated_root()`, so a link into it with no ledger entry is adopted.
- `_line` appends ` (from <skill>)` when `action.skill` is set and differs from `action.target`, so the AM Skills wrapper still finds its folder's path.
- `status` prints `stale` in place of `regenerate`.
- The source `SKILL.md` hash lives in the generated folder's marker, not in the ledger (plan call: the marker travels with the folder, so `is_current` needs nothing else). The ledger entry records `skill` and `generated`.

- [ ] **Step 1: Write the failing tests**

- `test_generated_second_run_is_noop`: two installs → second run's kinds are all `noop`.
- `test_generated_regenerates_on_change`: change `source/beta/SKILL.md` → `status` prints `stale` for codex and `noop` for claude; `install` prints `regenerate`; the generated `SKILL.md` has the new text with the prefixed name.
- `test_generated_dry_run_builds_nothing`: `install --dry-run` → `generated-skills/` does not exist.
- `test_generated_removed_when_skill_gone`: delete `source/beta` → install removes `~/.codex/skills/amskills:beta` and its generated folder; nothing dangling under `~/.codex/skills`.
- `test_generated_line_names_source`: the `create` line for codex contains `str(w["source"] / "beta")`.
- `test_generated_link_without_ledger_is_adopted`: delete the ledger, run install → `adopt`, not `skip`.

- [ ] **Step 2: Run, expect failure.**

- [ ] **Step 3: Implement the rules above.**

- [ ] **Step 4: Run, expect pass** — the whole `tests/test_skills_linker.py`.

- [ ] **Step 5: Commit** `feat(skills): build, refresh and remove generated folders (0178)`

### Task 5: Migration and the real manifest

**Files:**
- Test: `tests/test_skills_linker.py`
- Modify: `modules/skills/README.md` (the `prefix` key, the two manifest keys, generated folders, `regenerate`/`stale`, and the line "After a skill is changed, removed or added, run `agt skills install`"), `README.md` where it describes `agt skills`, `USAGE` in `skills.py` unchanged.

- [ ] **Step 1: Write the failing test**

`test_migrates_unprefixed_ledger`: install once with no prefix (old-style ledger entries, then strip `skill`/`generated` keys from the ledger file to mimic an old one), add `prefix = "amskills"`, install again → the old `beta` links are `remove`d, `amskills:beta` is `create`d in every harness, exit 0, and the ledger lists only prefixed destinations.

- [ ] **Step 2: Run** — expected to pass already if Tasks 3–4 are right; if it fails, fix in `plan`, not in the test.

- [ ] **Step 3: Dry-run against this machine's real config**

Run: `/opt/homebrew/bin/python3 modules/skills/skills.py install --dry-run` from the worktree.
Expected: `remove` for each old unprefixed agent-tools and amskills link, `create` for `agt:*` and `amskills:*` (`agt-*`/`amskills-*` under `~/.dsh/skills`), no `skip … blocked`. Paste the summary counts into the issue's work log.

- [ ] **Step 4: Commit** `docs(skills): document prefixes and generated folders (0178)`

### Task 6: References broken by the rename

**Files:**
- Modify: `skills/transcribe-video/SKILL.md`, `skills/download-video/SKILL.md`, `skills/chatgpt-handoff/SKILL.md`, `modules/skill-manager/data/identity-registry.json`

- [ ] **Step 1: Re-grep**

Run: `cd /Users/tjdsneto/projects && names=$(ls agent-tools/skills | paste -sd'|' -); grep -rIn -E "(\.claude|\.cursor|\.codex|\.dsh|\.gemini/config|\.hermes)/skills/($names)\b|\.\./($names)/" agent-tools/skills agent-tools/modules tjdsneto-setup/ai cockpit ana --include='*.md' --include='*.json' --include='*.sh' --include='*.py' | grep -v '/docs/superpowers/'`
Expected: the hits named in the spec (plus any new ones). Each is fixed below.

- [ ] **Step 2: Fix them**

- `transcribe-video`: the sibling call becomes `python3 "$(cd "${CLAUDE_SKILL_DIR:-$HOME/.claude/skills/agt:transcribe-video}" && pwd -P)/../download-video/scripts/download_video.py"`. `pwd -P` resolves the link to the source folder, so the sibling is found by its source name. The fallback names in all three skills become `agt:<name>`.
- `identity-registry.json`: `~/.claude/skills/agt:conversation`, `~/.cursor/skills/agt:conversation`, `~/.codex/skills/agt:conversation`.

- [ ] **Step 3: Check the transcribe-video call resolves**

Make a scratch link named like the installed skill and resolve through it:

```bash
T=$(mktemp -d) && ln -s "$PWD/skills/transcribe-video" "$T/agt:transcribe-video" && CLAUDE_SKILL_DIR="$T/agt:transcribe-video" bash -c 'ls "$(cd "$CLAUDE_SKILL_DIR" && pwd -P)/../download-video/scripts/download_video.py"'
```

Expected: the path to `download_video.py` is printed, with no error.

- [ ] **Step 4: Commit** `fix(skills): skill paths survive the agt: prefix (0178)`

### Task 7: skill-manager inventory

**Files:**
- Modify: `modules/skill-manager/inventory.py` (`walk_skills`, the `proposed_canonical` guess near line 452)
- Test: `modules/skill-manager/test_inventory.py`

**Interfaces:**
- Consumes: the marker format from Task 2 (`.agt-source` JSON with `source`).

Rules: when the folder holding a `SKILL.md` (followed through links) has a `.agt-source` marker, the occurrence uses the marker's `source` folder for `name` (its frontmatter `name:` or folder name), `canonical`, `hash` and `excerpt`. The `proposed_canonical` guess strips a leading `<prefix>:` or `<prefix>-` only when the stripped name exists under `agent-tools/skills/`.

- [ ] **Step 1: Write the failing tests**

- `test_generated_folder_reports_its_source`: a root with a generated-style folder (`SKILL.md` saying `name: agt:kept`, marker pointing at a source `kept` folder) → one occurrence named `kept`, `canonical` the source `SKILL.md`.
- `test_prefixed_link_keeps_source_name`: a root with link `agt:kept` → source `kept` → occurrence named `kept`.

- [ ] **Step 2: Run, expect failure** — `/opt/homebrew/bin/python3 modules/skill-manager/test_inventory.py`.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run, expect pass**, then `/opt/homebrew/bin/python3 modules/skill-manager/test_*.py` each.

- [ ] **Step 5: Commit** `fix(skill-manager): list prefixed and generated skills under their source (0178)`

### Task 8: Hand to review

- [ ] **Step 1: Full suites green** — every command from Task 0 Step 2, plus `tests/test_skill_naming.py` and `tests/test_skill_generated.py`.
- [ ] **Step 2: Work log in the issue** — commits, tests run, the dry-run counts from Task 5, what was not verified live.
- [ ] **Step 3: Push the branch and hand over** — `git push -u origin tn/feat/0178-skill-name-prefixes`, then `ana issue hand-over 0178 --to reviewer`.

### After ship (not part of the branch)

These wait for Tiago's go, because they change the installed skills on every harness:

1. `agt skills install` on the main checkout.
2. tjdsneto-setup, one commit each: `ai/agent-tools/config.toml` adds `prefix = "amskills"` to the amskills source; `ai/instructions/codex/AGENTS.md` and `ai/codex/phone-trays-snippet.md` say `~/.codex/skills/agt:chatgpt-pickup`. Then `agt skills install` again.
3. Live check: a fresh session per harness lists `agt:conversation` and `amskills:occams-razor` (dsh: `agt-conversation`, `amskills-occams-razor`), and the skill-manager page lists each skill once.
