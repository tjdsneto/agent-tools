# Skill Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Each task is also an ana issue (id in its heading; parent epic agent-tools 0119); work it through that issue.

**Goal:** One skill linker in agent-tools that installs its own skills plus any folders a user declares, into the harnesses that user enabled, with a per-user config instead of the owner's choices in `manifest.toml`.

**Architecture:** A stdlib-only Python reader for the user config (`lib/user_config.py`) feeds every place that today reads `manifest.toml [enabled]`. A new module `modules/skills/` plans and applies directory symlinks, recording each link it owns in a JSON ledger so cleanup never touches anything else. `install.sh` (both repos) calls `agt skills install` instead of linking by hand.

**Tech Stack:** Python 3.11+ stdlib (`tomllib`, `json`, `pathlib`, `shutil`), bash for `install.sh` and `agt/agt`. Top-level tests are plain scripts in the style of `tests/test_models.py` (`check()` / `fail()`, exit 1 on failure), run with `/opt/homebrew/bin/python3 tests/<file>.py`.

**Spec:** `docs/superpowers/specs/2026-12-13-skill-sources-design.md`

## Global Constraints

- macOS only. Python 3.11+ (`tomllib`). Stdlib only: no new dependency.
- Config: `$XDG_CONFIG_HOME/agent-tools/config.toml`, default `~/.config/agent-tools/config.toml`. Ledger: `$XDG_STATE_HOME/agent-tools/skill-links.json`, default `~/.local/state/agent-tools/skill-links.json`.
- agent-tools code, manifest and tests never name tjdsneto-setup or any `/Users/<name>` path.
- The linker never deletes, replaces or writes into anything it did not create; a link adopted under the adoption rule counts as created by it.
- Cursor's only skill root is `~/.cursor/skills`. Nothing is created in `~/.cursor/skills-cursor`; only owned links are removed from it.
- Hermes takes user sources only when a source's `engines` names `hermes`.
- Every test runs against a temporary `HOME` (and temporary `XDG_*`); none touches the real home.
- Python in this repo is indented with 4 spaces (follow `scripts/manifest`).

## Review Focus

1. **Relative source paths in a symlinked config.** The setup repo links its config in and wants portable paths like `../skills/shared`. Expected: a relative `path` resolves against the directory of the config file's *resolved* target. Test in Task 1.
2. **Dangling config symlink** (the repo it points into moved). Expected: a clear error naming the missing target; no starter is written over it. Test in Task 1.
3. **Junk entries in a source** (`.git`, `.install-0062-style-skills.txt`, a folder without `SKILL.md`). Expected: ignored silently. Test in Task 3.
4. **Two harnesses sharing one root** (a root override pointing two harnesses at the same folder). Expected: one link, the ledger lists both harnesses, and disabling one keeps the link. Test in Task 3.
5. **Interrupted run** (crash after some links, before the ledger is saved). Expected: the next run adopts a link that already points at the wanted target, so it stays owned; the ledger file is replaced atomically. Test in Task 4.

---

### Task 1: User config reader (agent-tools 0120)

**Files:**
- Create: `lib/user_config.py`
- Modify: `scripts/manifest` (`enabled_harness_names`, `harness_skill_root`, `cmd_skills` callers)
- Test: `tests/test_user_config.py`

**Interfaces:**
- Produces, in `lib/user_config.py`:
  - `class ConfigError(Exception)`
  - `Source = NamedTuple("Source", [("path", Path), ("engines", list[str] | None)])`
  - `config_path(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path`
  - `load(path: Path) -> dict | None` — `None` when absent; `ConfigError` on bad TOML or a dangling symlink (message names the target).
  - `detect_harnesses(manifest: dict, home: Path, which: Callable[[str], str | None] = shutil.which) -> list[str]` — manifest order; a harness counts when any `[harness.X.engines.*].binary` is on `PATH` or the parent of its `skill_root` exists.
  - `enabled_harnesses(manifest: dict, cfg: dict | None, home: Path) -> list[str]` — `cfg["harnesses"]` filtered to defined harnesses, in config order; `cfg is None` → `detect_harnesses`.
  - `skill_root(manifest: dict, cfg: dict | None, harness: str, home: Path) -> Path | None` — `cfg["harness"][X]["skill_root"]` wins over the manifest; `~` expanded.
  - `sources(cfg: dict | None, config_file: Path) -> list[Source]` — relative paths resolved against `config_file.resolve().parent`.
  - `instruction_files(cfg: dict | None, config_file: Path) -> dict[str, Path]`
  - `validate(manifest: dict, cfg: dict, config_file: Path) -> tuple[list[str], list[str]]` — (errors, warnings). Unknown harness in `harnesses`, a source's `engines`, `[harness.X]` or `[instructions]` → error. Missing source path → warning.
  - `write_starter(path: Path, harnesses: list[str]) -> bool` — `False` (no write) when `path` exists or is a symlink, dangling included.

- [ ] **Step 1: Write the failing tests** in `tests/test_user_config.py`:
  - `test_config_path_xdg`: `config_path({"XDG_CONFIG_HOME": "/x"}, Path("/h")) == Path("/x/agent-tools/config.toml")`; without the var → `/h/.config/agent-tools/config.toml`.
  - `test_load_absent_is_none`, `test_load_bad_toml_raises`, `test_load_dangling_symlink_raises` (message contains the target path).
  - `test_detect_by_binary_and_by_dir`: fake `which` returns a path only for `"agent"`; `home/.claude` exists → `["claude", "cursor"]`.
  - `test_enabled_config_order_and_unknown_dropped`: `harnesses = ["cursor", "nope", "claude"]` → `["cursor", "claude"]`.
  - `test_root_override`: `[harness.agy] skill_root = "~/x"` → `home/"x"`.
  - `test_relative_source_resolves_against_real_file`: config is a symlink `home/.config/agent-tools/config.toml -> repo/ai/agent-tools/config.toml` with `path = "../skills/shared"` → `repo/ai/skills/shared`.
  - `test_validate_unknown_engine_is_error_missing_path_is_warning`.
  - `test_write_starter_never_overwrites`: existing file, existing symlink and dangling symlink each → `False`, bytes unchanged; absent → `True` and the file parses with `harnesses` equal to the input.
- [ ] **Step 2: Run** `/opt/homebrew/bin/python3 tests/test_user_config.py` — expect FAIL (`No module named 'lib.user_config'` or similar).
- [ ] **Step 3: Implement `lib/user_config.py`** per the Interfaces block. Load TOML with `tomllib`; resolve `~` with `Path.expanduser` against the given `home` (replace a leading `~` by hand, so tests don't depend on the real home).
- [ ] **Step 4: Point `scripts/manifest` at it.** `enabled_harness_names(m)` returns `user_config.enabled_harnesses(m, cfg, Path.home())` with `cfg = user_config.load(user_config.config_path())`; `harness_skill_root(m, harness)` uses `user_config.skill_root`. Keep the `personal` parameter accepted and ignored for now (Task 5 removes it). Add `scripts/manifest config check` → prints `validate` errors and warnings, exit 1 on errors.
- [ ] **Step 5: Run** the new test, `bash tests/test_manifest.sh`, and `/opt/homebrew/bin/python3 tests/test_models.py` — all PASS.
- [ ] **Step 6: Commit** `feat(config): per-user harness list and skill sources`.

### Task 2: Every enabled-list reader uses the user config (agent-tools 0121)

**Files:**
- Modify: `modules/models/models.py:52-61`, `modules/registry/src/agent_registry/constants.py:38-50`, `modules/inbox/src/agent_inbox/reach.py:14-28`
- Test: `tests/test_models.py` (add a case), `modules/registry/tests/` and `modules/inbox/tests/` (one case each, in their pytest style)

**Interfaces:**
- Consumes: `user_config.load`, `user_config.config_path`, `user_config.enabled_harnesses` (Task 1).
- Produces: nothing new. Each module loads `lib/user_config.py` by file path from the repo root it already computes (`importlib.util.spec_from_file_location`); if that file is missing (a standalone copy), it falls back to today's `[enabled]` read.

- [ ] **Step 1: Write failing tests**: with `XDG_CONFIG_HOME` pointing at a temp config `harnesses = ["cursor"]`, models `_load_routes()` marks only Cursor's engine enabled; registry `_load_registry()` returns a session-env map with only `CURSOR_CONVERSATION_ID`; inbox `_load_providers()` returns only `{"cursor": "cursor-plan"}`.
- [ ] **Step 2: Run** each suite (`tests/test_models.py`; `cd modules/registry && .venv/bin/python -m pytest -q <new test>`; same for inbox) — expect FAIL.
- [ ] **Step 3: Replace** the three `data.get("enabled", ...)` reads as described. Clear any module-level cache the test needs (`_ROUTES` in models is computed at import: re-import in the test).
- [ ] **Step 4: Run** the three suites — PASS. Inbox tests need Postgres on 5433; if it is absent, run only the new test file.
- [ ] **Step 5: Commit** `feat: registry, inbox and models read the user config`.

### Task 3: `agt skills` linker core (agent-tools 0122)

**Files:**
- Create: `modules/skills/skills.py`, `modules/skills/README.md` (one screen: what it does, the config keys, the ledger)
- Modify: `agt/agt` (add `skills)` → `exec "$("$ROOT/scripts/find-python")" "$ROOT/modules/skills/skills.py" "$@"`; until Task 5 adds `find-python`, use `python3`)
- Test: `tests/test_skills_linker.py`

**Interfaces:**
- Consumes: everything in `lib/user_config.py` (Task 1).
- Produces, in `modules/skills/skills.py`:
  - `Want = NamedTuple: name: str, target: Path, dest: Path, harnesses: list[str], source: str` — `source` is `"agent-tools"` or the source path as written in the config.
  - `Action = NamedTuple: kind: str, dest: Path, target: Path | None, harnesses: list[str], source: str | None, reason: str` — `kind` ∈ `create | noop | retarget | skip | remove` (Task 4 adds `migrate | adopt`).
  - `collect(manifest: dict, cfg: dict | None, config_file: Path, root: Path, home: Path) -> tuple[list[Want], list[str]]` — wants plus warnings (collisions name both paths).
  - `plan(wants: list[Want], ledger: dict) -> list[Action]`
  - `apply(actions: list[Action], ledger: dict) -> dict` — performs the filesystem changes, returns the new ledger.
  - `ledger_path(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path`; `load_ledger(path: Path) -> dict`; `save_ledger(path: Path, ledger: dict) -> None` (write to a temp file in the same dir, then `os.replace`).
  - Ledger shape: `{"version": 1, "links": [{"dest": str, "target": str, "source": str, "harnesses": [str]}]}`, one entry per `dest`.
  - `main(argv: list[str]) -> int` — `install [--dry-run]`, `status`. Output: one line per action, `"{kind:<8} {name:<28} {dest} -> {target}  ({reason})"`. `install` without `--dry-run`, when `user_config.load` returns `None`, first calls `user_config.write_starter(config_path, detect_harnesses(...))` and prints `wrote <path> with harnesses: <list>`.
- Rules `collect` implements (spec §1–2): agent-tools `skills/` first, gated by `[skill.*].engines`; then sources in config order, gated by `engines`, where `engines` omitted means every enabled harness whose catalog entry lacks `user_sources = false`; a source path that does not exist → warning, skipped; a skill is `<dir>/<name>/SKILL.md` with `name` not starting with `.`; Hermes only when its root exists; first provider of a name wins.
- Rules `plan` implements (spec §2 safety): absent → create; symlink to same target → noop; symlink elsewhere → retarget if the ledger owns `dest`, else skip; real file or directory → skip; never follow a symlinked directory to write inside it. Then every ledger entry not wanted this run → remove, only if `dest` is still a symlink to the recorded target (otherwise drop it from the ledger with a `skip` noting it changed). Two harnesses with the same `dest` produce one action with both harnesses.

- [ ] **Step 1: Write the failing tests** in `tests/test_skills_linker.py`, each building a temp `HOME`, a temp manifest with two harnesses (`claude`, `cursor`) plus `hermes` (`user_sources = false`), an agent-tools `skills/` with `alpha`, and a source folder with `beta`, `.git/`, `.install-note.txt`, and `nofile/` (no `SKILL.md`):
  - `test_fresh_install_links_dirs`: `~/.claude/skills/alpha` and `beta` are directory symlinks to their sources; nothing for `.git`, `nofile`; ledger has 4 entries (2 skills × 2 harnesses).
  - `test_second_run_is_all_noop`.
  - `test_real_skill_md_survives`: pre-create `~/.claude/skills/beta/SKILL.md` as a real file → action `skip`, bytes unchanged.
  - `test_foreign_symlink_survives`: `~/.claude/skills/beta -> /elsewhere` (not in ledger) → `skip`, link unchanged.
  - `test_removed_skill_is_cleaned_foreign_kept`: delete `beta` from the source → its two links removed, ledger shrinks; a foreign link named `gamma` stays.
  - `test_harness_disabled_and_root_moved`: drop `cursor` from config → its links removed; set `[harness.claude] skill_root = "~/new"` → old links removed, new ones created.
  - `test_hermes_needs_explicit_engines`: Hermes root exists; source without `engines` → no Hermes link; with `engines = ["hermes"]` → Hermes link; agent-tools `alpha` with `[skill.alpha].engines = ["hermes"]` → linked.
  - `test_collision_first_wins`: source also has `alpha` → warning names both paths; link points at agent-tools.
  - `test_no_write_through_symlinked_dir`: `~/.claude/skills/alpha -> <tmp>/other/alpha` (a foreign folder holding a `SKILL.md`), wanted target is agent-tools' `alpha` → not in ledger → `skip`; the files inside `<tmp>/other/alpha` are byte-identical afterwards and none was added.
  - `test_shared_root_two_harnesses` (Review Focus 4): both harnesses' root overridden to `~/shared` → one link per skill, entry lists both; disabling `cursor` keeps the link.
  - `test_dry_run_changes_nothing`: `main(["install", "--dry-run"])` prints `create` lines; the filesystem, ledger and config are untouched (no starter written).
  - `test_install_writes_starter_once`: no config, `home/.claude` exists → config written with `harnesses = ["claude"]`; a second run leaves its bytes unchanged.
  - `test_missing_source_warns`: a source path that does not exist → a warning naming it; other skills still linked.
- [ ] **Step 2: Run** `/opt/homebrew/bin/python3 tests/test_skills_linker.py` — expect FAIL.
- [ ] **Step 3: Implement** `modules/skills/skills.py` per Interfaces and Rules. `main` builds `home` from `Path.home()` and the manifest from `ROOT/manifest.toml`.
- [ ] **Step 4: Add the `skills)` case to `agt/agt`** and a dispatch line to `tests/test_agt_dispatch.sh` if that test enumerates subcommands.
- [ ] **Step 5: Run** the new test and `bash tests/test_manifest.sh` — PASS.
- [ ] **Step 6: Commit** `feat(skills): agt skills install/status with an ownership ledger`.

### Task 4: Migration and adoption (agent-tools 0123)

**Files:**
- Modify: `modules/skills/skills.py` (`plan`), `manifest.toml` (`[harness.cursor] legacy_skill_roots = ["~/.cursor/skills-cursor"]`), `scripts/manifest` (`cmd_check` accepts `legacy_skill_roots` and `user_sources`)
- Test: `tests/test_skills_linker.py` (more cases)

**Interfaces:**
- Consumes: Task 3's `plan`, `Action`, ledger shape.
- Produces: `plan(wants: list[Want], ledger: dict, adopt_roots: list[Path], legacy_roots: dict[str, list[Path]]) -> list[Action]`, adding kinds `adopt` and `migrate`. `adopt_roots` = agent-tools `skills/` plus every declared source path. `legacy_roots` = per enabled harness, its `legacy_skill_roots`. `collect` callers pass both.
- Rules (spec §5): scan each enabled harness's current root and legacy roots. A symlink whose resolved target is inside an `adopt_root` → `adopt` (added to the ledger, then treated as owned: kept, retargeted or removed by the normal rules). A real directory whose every entry is a symlink into one skill folder inside an `adopt_root` → `migrate` when that `dest` is wanted (delete the per-file links, `rmdir`, create the directory link), `remove` when not (delete the links, `rmdir`). A real directory with any non-symlink entry → `skip`. A link pointing exactly at the wanted target with no ledger entry → `adopt` (Review Focus 5).

- [ ] **Step 1: Write the failing tests**:
  - `test_per_file_dir_migrates`: `~/.claude/skills/alpha/` real dir holding `SKILL.md` and `references` as links into agent-tools `alpha` → after install it is a directory link; ledger owns it.
  - `test_mixed_dir_skipped`: same, plus one real file → `skip`, untouched.
  - `test_legacy_cursor_root_moves`: `~/.cursor/skills-cursor/beta -> <source>/beta` → removed from `skills-cursor`, created in `~/.cursor/skills`; `~/.cursor/skills-cursor/create-rule/` (real dir with real files) and `.cursor-managed-skills-manifest.json` untouched.
  - `test_undeclared_bucket_not_adopted`: a link in `skills-cursor` into a folder that is not a declared source → `skip`, untouched.
  - `test_vercel_relative_link_untouched`: `~/.claude/skills/impeccable -> ../../.agents/skills/impeccable` (the Vercel CLI's shape) → `skip`, reported by `status`, never removed.
  - `test_crash_recovery_adopts_matching_link`: link exists to the wanted target, ledger file absent → `adopt`, ledger written.
  - `test_ledger_replace_is_atomic`: after `save_ledger`, no temp file left in the directory, and a pre-existing ledger is replaced in one `os.replace` (assert via monkeypatching `os.replace` call count).
- [ ] **Step 2: Run** — expect FAIL.
- [ ] **Step 3: Implement** the scan and the two kinds in `plan`; extend `apply` for `migrate` and directory `remove`.
- [ ] **Step 4: Run** the whole `tests/test_skills_linker.py` and `bash tests/test_manifest.sh` — PASS.
- [ ] **Step 5: Commit** `feat(skills): adopt and migrate links left by the old linkers`.

### Task 5: Install path switch and manifest cleanup (agent-tools 0124)

Ship with Tiago (`shipMode: human`): the next `./install.sh` on his Mac runs the new linker. Land after the setup repo's Task 6 so its `ai/harness-registry` no longer reads `[enabled]`.

**Files:**
- Create: `scripts/find-python`, `tests/test_find_python.sh`
- Modify: `install.sh` (top: find Python; replace `link_skill` (lines 34-48), the `scripts/manifest skills` loop (50-55) and the retired-skill loop (78-94) with `"$PY" "$ROOT/modules/skills/skills.py" install`; keep the maestro block (56-77) and the Hermes plugin link (96-103) as they are), `agt/agt` (`skills)` and `harnesses)` use `find-python`), `manifest.toml` (drop `[enabled]`, every `instruction_source`, Cursor's `personal_skill_root`; Hermes `personal_skills = false` → `user_sources = false`; add the `[[tool]]` below), `scripts/manifest` (`cmd_check` drops the `[enabled]` checks; `cmd_skills` removed; `harness_skill_root` drops `personal`; `cmd_harnesses` TSV keeps its columns, the personal-root column now repeats the skill root), `README.md` ("How it fits together": the enabled list and sources come from the user config), `tests/test_manifest.sh` (remove `[enabled]` drift cases if any)
- Test: `tests/test_find_python.sh`, `bash tests/test_manifest.sh`

**Interfaces:**
- Produces: `scripts/find-python` prints the path of the first interpreter ≥ 3.11 among `$AGT_PYTHON`, `/opt/homebrew/bin/python3`, `python3.13`, `python3.12`, `python3.11`, `python3` on `PATH`; exit 1 with `agent-tools needs Python 3.11+; install it with: brew install python` on stderr.
- `[[tool]]` entry: `name = "skills"`, `group = "see"`, `summary = "Links agent-tools' skills and the user's own skill folders into every enabled harness, and removes only links it made."`, `cli = ["agt skills"]`, `skills = []`, `works_in = "C Cu Cx Ag Dsh H"`.

- [ ] **Step 1: Write `tests/test_find_python.sh`**: a temp `bin/` with fake `python3` printing `3.9.6` and fake `python3.12` printing `3.12.1` for `-c 'import sys;print(...)'` → prints the `python3.12` path; with only the 3.9 fake → exit 1 and the exact message.
- [ ] **Step 2: Run** `bash tests/test_find_python.sh` — FAIL.
- [ ] **Step 3: Implement** `scripts/find-python`; wire it into `install.sh` (stop before any link when it fails) and `agt/agt`.
- [ ] **Step 4: Edit `manifest.toml`, `scripts/manifest`, `README.md`** as listed; run `scripts/manifest readme`.
- [ ] **Step 5: Run** `bash tests/test_find_python.sh`, `bash tests/test_manifest.sh`, `/opt/homebrew/bin/python3 tests/test_skills_linker.py`, `/opt/homebrew/bin/python3 tests/test_user_config.py` — PASS. Then, in a temp `HOME` with `PATH` holding only the fake 3.12: `HOME=$tmp ./install.sh` reaches the skills step and links agent-tools skills only into the detected harnesses (create `$tmp/.claude` first).
- [ ] **Step 6: Commit** `feat(install): agt skills replaces the hand linker; manifest keeps the catalog only`.

### Task 6 (tjdsneto-setup): The setup declares its config (setup 0013)

**Files (tjdsneto-setup repo):**
- Create: `ai/agent-tools/config.toml`
- Modify: `install.sh` (new step before "4/5 Skills": link the config), `ai/harness-registry` (read `agt harnesses --json`, keep `FALLBACK` for when `agt` is absent)

**Interfaces:**
- Consumes: Task 1's config schema; `agt harnesses --json` (exists today).
- `ai/agent-tools/config.toml` content: `harnesses = ["claude", "cursor", "codex", "agy", "dsh", "hermes"]`; sources with relative paths `../skills/shared` (no `engines`), `../skills/claude` (`engines = ["claude"]`), `../claude/plugins/tn/skills` (`engines = ["cursor", "codex", "agy", "dsh"]`); `[instructions]` `claude = "../instructions/claude/CLAUDE.md"`, `cursor = "../instructions/cursor/user-rules.md"`, `codex = "../instructions/codex/AGENTS.md"`, `agy = "../instructions/antigravity/GEMINI.md"`, `dsh = "../instructions/deepseek/AGENTS.md"`.
- Link rule in `install.sh`: destination absent → symlink; symlink to this file → skip; a real file → move to `config.toml.backup` once, then symlink; a symlink elsewhere → skip and say so.

- [ ] **Step 1:** Write the config file; run `scripts/manifest config check` from agent-tools with `XDG_CONFIG_HOME` pointed at a temp dir holding a symlink to it — no errors, no warnings.
- [ ] **Step 2:** Add the link step; run `./install.sh --dry-run` — it prints the link it would make.
- [ ] **Step 3:** Switch `ai/harness-registry` to `agt harnesses --json`; `ai/harness-registry harnesses` prints the six names; `ai/harness-registry instructions` prints the same five rows as before (compare against the output saved before the change).
- [ ] **Step 4:** Commit to master `feat(agent-tools): version the agent-tools config; read harnesses through agt`.

### Task 7 (tjdsneto-setup, attended): Setup stops linking skills (setup 0014)

Attended: it changes the live skill links on Tiago's Mac. Depends on Task 5 and Task 6.

**Files (tjdsneto-setup repo):**
- Modify: `install.sh` ("4/5 Skills": becomes `agt skills install` when `agt` is on `PATH`, else a skip message; remove `symlink_skill`, `install_skills`, `install_skill_dirs` once nothing calls them; `install_agents` and `install_commands` stay)

- [ ] **Step 1:** Save `find ~/.claude/skills ~/.cursor/skills ~/.cursor/skills-cursor ~/.codex/skills ~/.gemini/config/skills ~/.dsh/skills ~/.hermes/skills -maxdepth 1 | sort` to `tmp/skills-before.txt`.
- [ ] **Step 2:** `agt skills install --dry-run > tmp/skills-dry-run.txt`. Review with Tiago: every `remove` and `skip`, and that no Cursor built-in skill appears.
- [ ] **Step 3:** `agt skills install`. Then check: `readlink ~/.cursor/skills/dotfiles` points into the setup's `ai/skills/shared/dotfiles`; a new Cursor chat lists `dotfiles`; a new Claude Code session lists the setup skills; `agt skills status` shows no unexpected skips.
- [ ] **Step 4:** Edit `install.sh` as listed; `./install.sh --dry-run` shows the call.
- [ ] **Step 5:** Commit to master `refactor(install): skills come from agt skills`.

### Task 8: Instructions (agent-tools 0125; its setup step is setup 0015) — separable, after Task 1

**Files:**
- Create: `modules/skills/instructions.py`
- Modify: `agt/agt` (`instructions)`)
- Test: `tests/test_instructions.py`

**Interfaces:**
- Consumes: `user_config.instruction_files`, the manifest's `[harness.X].instruction` destinations.
- Produces: `main(argv) -> int` with `install [--dry-run]`. Rules: harness without an entry → untouched; destination absent → symlink; symlink to the same file → noop; real file → copy to `<dest>.backup` once (never overwrite an existing backup), then symlink; symlink elsewhere → skip and report.

- [ ] **Step 1: Tests**: one per rule above, in a temp `HOME`, including `test_backup_not_overwritten` (a second run with a new real file keeps the first backup and skips).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(instructions): agt instructions install from the user config`.
- [ ] **Step 6 (tjdsneto-setup 0015):** `ai/instructions/install.sh` becomes `agt instructions install` when `agt` is present; `readlink ~/.claude/CLAUDE.md` unchanged before and after.

## Order

Task 1 → Task 2 and Task 3 (parallel) → Task 4 → Task 6 (setup) → Task 5 (with Tiago) → Task 7 (setup, attended). Task 8 any time after Task 1; its setup step after Task 8.
