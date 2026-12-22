"""Read per-user harness, skill source and instruction settings."""

import json
import os
import re
import shutil
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

# A skill source's prefix (agt skills installs its skills as <prefix>:<name>).
PREFIX_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def valid_prefix(value) -> bool:
    return isinstance(value, str) and PREFIX_RE.match(value) is not None


class ConfigError(Exception):
    """The user config could not be read."""


class Source(NamedTuple):
    path: Path
    engines: list[str] | None
    prefix: str | None = None  # as written; agt skills skips a source whose prefix is not valid


def config_path(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    config_home = env.get("XDG_CONFIG_HOME")
    root = Path(config_home) if config_home else (home or Path.home()) / ".config"
    return root / "agent-tools/config.toml"


def load(path: Path) -> dict | None:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError as exc:
        if path.is_symlink():
            raise ConfigError(f"{path}: missing symlink target {path.resolve()}") from exc
        return None
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def _expand_home(value: str, home: Path) -> Path:
    if value == "~":
        return home
    if value.startswith("~/"):
        return home / value[2:]
    return Path(value).expanduser()


def detect_harnesses(
    manifest: dict, home: Path, which: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    detected = []
    for harness, spec in manifest.get("harness", {}).items():
        root = skill_root(manifest, None, harness, home)
        binaries = (engine["binary"] for engine in spec.get("engines", {}).values() if engine.get("binary"))
        if (root is not None and root.parent.is_dir()) or any(which(binary) for binary in binaries):
            detected.append(harness)
    return detected


def enabled_harnesses(manifest: dict, cfg: dict | None, home: Path) -> list[str]:
    if cfg is None:
        return detect_harnesses(manifest, home)
    names = cfg.get("harnesses", [])
    if not _is_name_list(names):
        raise ConfigError("harnesses: expected an array of harness names")
    defined = manifest.get("harness", {})
    return [harness for harness in names if harness in defined]


def _skill_root_override(harness: str, override) -> str | None:
    label = f"[harness.{harness}]"
    if not isinstance(override, dict):
        raise ConfigError(f"{label}: expected a table")
    if "skill_root" not in override:
        return None
    value = override["skill_root"]
    if not _nonempty_path(value):
        raise ConfigError(f"{label}.skill_root: expected a nonempty path string")
    return value


def _override_root(harness: str, override, home: Path) -> Path | None:
    """The user's skill root for one harness, resolved, or None when it sets none.

    skill_root() and validate() both go through here, so `config check` rejects exactly
    the overrides that would stop the manifest commands."""
    value = _skill_root_override(harness, override)
    if value is None:
        return None
    label = f"[harness.{harness}].skill_root"
    try:
        root = _expand_home(value, home)
    except RuntimeError as exc:
        raise ConfigError(f"{label}: cannot expand ~ in {value}") from exc
    if not root.is_absolute():
        raise ConfigError(f"{label}: expected an absolute path or one starting with ~")
    return root


def skill_root(manifest: dict, cfg: dict | None, harness: str, home: Path) -> Path | None:
    overrides = (cfg or {}).get("harness", {})
    if not isinstance(overrides, dict):
        raise ConfigError("[harness]: expected a table")
    override = _override_root(harness, overrides.get(harness, {}), home)
    if override is not None:
        return override
    value = manifest.get("harness", {}).get(harness, {}).get("skill_root")
    return _expand_home(value, home) if value else None


def _config_relative_path(value: str, directory: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (directory / path).resolve()


def sources(cfg: dict | None, config_file: Path) -> list[Source]:
    directory = config_file.resolve().parent
    return [
        Source(_config_relative_path(source["path"], directory), source.get("engines"), source.get("prefix"))
        for source in (cfg or {}).get("skills", {}).get("source", [])
    ]


def instruction_files(cfg: dict | None, config_file: Path) -> dict[str, Path]:
    directory = config_file.resolve().parent
    return {
        harness: _config_relative_path(value, directory)
        for harness, value in (cfg or {}).get("instructions", {}).items()
    }


def missing_harnesses(cfg: dict | None) -> str | None:
    """The warning for a config with no harnesses key, which enables no harness at all."""
    if cfg is None or "harnesses" in cfg:
        return None
    return ('harnesses: missing, so no harness is enabled and agt skills install removes the links '
            'it made; list the ones this machine uses, e.g. harnesses = ["claude"]')


def _is_name_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _check_names(value, label: str, defined: dict, errors: list[str]) -> None:
    if not _is_name_list(value):
        errors.append(f"{label}: expected an array of harness names")
        return
    errors.extend(f"{label}: unknown harness {name}" for name in value if name not in defined)


def validate(
    manifest: dict, cfg: dict, config_file: Path, home: Path | None = None,
) -> tuple[list[str], list[str]]:
    home = home or Path.home()
    errors, warnings = [], []
    defined = manifest.get("harness", {})
    directory = config_file.resolve().parent
    _check_names(cfg.get("harnesses", []), "harnesses", defined, errors)
    if missing := missing_harnesses(cfg):
        warnings.append(missing)

    overrides = cfg.get("harness", {})
    instructions = cfg.get("instructions", {})
    for section, table in (("harness", overrides), ("instructions", instructions)):
        if not isinstance(table, dict):
            errors.append(f"[{section}]: expected a table")
            continue
        for harness, value in table.items():
            if harness not in defined:
                errors.append(f"[{section}]: unknown harness {harness}")
            if section == "harness":
                try:
                    _override_root(harness, value, home)
                except ConfigError as exc:
                    errors.append(str(exc))
            elif not _nonempty_path(value):
                errors.append(f"[instructions].{harness}: expected a nonempty path string")
            else:
                try:
                    _config_relative_path(value, directory)
                except (OSError, RuntimeError, ValueError) as exc:
                    errors.append(f"[instructions].{harness}: {exc}")

    skills = cfg.get("skills", {})
    entries = skills.get("source", []) if isinstance(skills, dict) else None
    if not isinstance(entries, list):
        errors.append("skills.source: expected an array of tables")
        return errors, warnings
    for index, entry in enumerate(entries, start=1):
        label = f"skills.source #{index}"
        if not isinstance(entry, dict):
            errors.append(f"{label}: expected a table")
            continue
        if "engines" in entry:
            _check_names(entry["engines"], f"{label}.engines", defined, errors)
        if "prefix" in entry and not valid_prefix(entry["prefix"]):
            warnings.append(
                f"{label}.prefix: {entry['prefix']!r} is not lowercase letters, digits and hyphens; "
                "agt skills skips this source"
            )
        value = entry.get("path")
        if not _nonempty_path(value):
            errors.append(f"{label}.path: expected a nonempty path string")
            continue
        try:
            path = _config_relative_path(value, directory)
            if not path.exists():
                warnings.append(f"{label}: missing source path {path}")
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(f"{label}.path: {exc}")
    return errors, warnings


def _nonempty_path(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def write_starter(path: Path, harnesses: list[str]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(f"harnesses = {json.dumps(harnesses, ensure_ascii=False)}\n")
    except FileExistsError:
        return False
    return True
