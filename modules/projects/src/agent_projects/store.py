"""Load, validate and mutate the agent-tools project registry."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from agent_projects.home import store_path

VERSION = 1
RESERVED_CODES = frozenset({"x"})
CODE_RE = re.compile(r"^[a-z]{2,3}$")


class RegistryError(ValueError):
	"""User-facing registry problem (clash, bad code, missing project)."""


def empty_registry() -> dict[str, Any]:
	return {"version": VERSION, "projects": []}


def load(path: Path | None = None, *, missing_ok: bool = True) -> dict[str, Any]:
	target = path or store_path()
	if not target.exists():
		if missing_ok:
			return empty_registry()
		raise RegistryError(f"no project registry at {target}")
	try:
		with target.open() as fh:
			data = json.load(fh)
	except (json.JSONDecodeError, OSError) as exc:
		raise RegistryError(f"project registry at {target} is unreadable: {exc}") from exc
	if not isinstance(data, dict):
		raise RegistryError(f"project registry at {target} is not an object")
	data.setdefault("version", VERSION)
	projects = data.get("projects")
	if projects is None:
		data["projects"] = []
	elif not isinstance(projects, list):
		raise RegistryError(f"project registry at {target} has a non-list projects field")
	return data


def save(data: dict[str, Any], path: Path | None = None) -> Path:
	target = path or store_path()
	if target.is_symlink():
		target = target.resolve()
	target.parent.mkdir(parents=True, exist_ok=True)
	payload = {"version": int(data.get("version") or VERSION), "projects": data.get("projects") or []}
	fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
	try:
		with os.fdopen(fd, "w") as fh:
			json.dump(payload, fh, indent=2, ensure_ascii=False)
			fh.write("\n")
		os.replace(tmp, target)
	except BaseException:
		if os.path.exists(tmp):
			os.unlink(tmp)
		raise
	return target


def normalize_code(code: str) -> str:
	return code.strip().casefold()


def validate_code(code: str) -> str:
	normalized = normalize_code(code)
	if normalized in RESERVED_CODES:
		raise RegistryError(f"code {code!r} is reserved for 'no project'")
	if not CODE_RE.fullmatch(normalized):
		raise RegistryError(
			f"code {code!r} must be 2 or 3 lowercase letters (a-z)"
		)
	return normalized


def normalize_root(root: str | Path) -> str:
	path = Path(root).expanduser()
	try:
		resolved = path.resolve()
	except OSError:
		resolved = path
	return str(resolved)


def roots_overlap(a: str, b: str) -> bool:
	"""True when one absolute root is the other, or a parent/child of it."""
	left = Path(a)
	right = Path(b)
	if left == right:
		return True
	try:
		left.relative_to(right)
		return True
	except ValueError:
		pass
	try:
		right.relative_to(left)
		return True
	except ValueError:
		pass
	return False


def find_by_code(data: dict[str, Any], code: str) -> dict[str, Any] | None:
	needle = normalize_code(code)
	for project in data.get("projects") or []:
		if normalize_code(str(project.get("code") or "")) == needle:
			return project
	return None


def find_by_name(data: dict[str, Any], name: str) -> dict[str, Any] | None:
	needle = name.strip().casefold()
	for project in data.get("projects") or []:
		if str(project.get("name") or "").casefold() == needle:
			return project
	return None


def resolve_project(data: dict[str, Any], key: str) -> dict[str, Any]:
	project = find_by_code(data, key) or find_by_name(data, key)
	if project is None:
		raise RegistryError(f"no project {key!r}")
	return project


def _clash_code(data: dict[str, Any], code: str, *, skip: dict[str, Any] | None = None) -> dict[str, Any] | None:
	needle = normalize_code(code)
	for project in data.get("projects") or []:
		if skip is not None and project is skip:
			continue
		if normalize_code(str(project.get("code") or "")) == needle:
			return project
	return None


def _clash_root(
	data: dict[str, Any], root: str, *, skip: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str] | None:
	for project in data.get("projects") or []:
		if skip is not None and project is skip:
			continue
		for existing in project.get("roots") or []:
			if roots_overlap(root, str(existing)):
				return project, str(existing)
	return None


def project_dict(
	*,
	name: str,
	code: str,
	roots: list[str],
	icon: str | None = None,
	colour: str | None = None,
) -> dict[str, Any]:
	entry: dict[str, Any] = {
		"name": name.strip(),
		"code": validate_code(code),
		"roots": [normalize_root(r) for r in roots],
	}
	if not entry["name"]:
		raise RegistryError("name must not be empty")
	if not entry["roots"]:
		raise RegistryError("at least one root is required")
	if icon is not None and str(icon).strip():
		entry["icon"] = str(icon).strip()
	if colour is not None and str(colour).strip():
		entry["colour"] = str(colour).strip()
	return entry


def add_project(
	data: dict[str, Any],
	*,
	name: str,
	code: str,
	roots: list[str],
	icon: str | None = None,
	colour: str | None = None,
) -> dict[str, Any]:
	entry = project_dict(name=name, code=code, roots=roots, icon=icon, colour=colour)
	clash = _clash_code(data, entry["code"])
	if clash is not None:
		raise RegistryError(
			f"code {entry['code']!r} already used by project {clash['name']!r}"
		)
	for root in entry["roots"]:
		hit = _clash_root(data, root)
		if hit is not None:
			other, other_root = hit
			raise RegistryError(
				f"root {root!r} overlaps {other_root!r} on project {other['name']!r}"
			)
	data.setdefault("projects", []).append(entry)
	return entry


def change_project(
	data: dict[str, Any],
	key: str,
	*,
	name: str | None = None,
	code: str | None = None,
	add_roots: list[str] | None = None,
	remove_roots: list[str] | None = None,
	icon: str | None = None,
	clear_icon: bool = False,
	colour: str | None = None,
	clear_colour: bool = False,
) -> dict[str, Any]:
	project = resolve_project(data, key)
	if name is not None:
		cleaned = name.strip()
		if not cleaned:
			raise RegistryError("name must not be empty")
		project["name"] = cleaned
	if code is not None:
		new_code = validate_code(code)
		clash = _clash_code(data, new_code, skip=project)
		if clash is not None:
			raise RegistryError(
				f"code {new_code!r} already used by project {clash['name']!r}"
			)
		project["code"] = new_code
	roots = list(project.get("roots") or [])
	for raw in remove_roots or []:
		target = normalize_root(raw)
		roots = [r for r in roots if normalize_root(r) != target]
	for raw in add_roots or []:
		root = normalize_root(raw)
		hit = _clash_root(data, root, skip=project)
		if hit is not None:
			other, other_root = hit
			raise RegistryError(
				f"root {root!r} overlaps {other_root!r} on project {other['name']!r}"
			)
		if root not in roots:
			roots.append(root)
	if not roots:
		raise RegistryError("at least one root is required")
	project["roots"] = roots
	if clear_icon:
		project.pop("icon", None)
	elif icon is not None:
		cleaned = icon.strip()
		if cleaned:
			project["icon"] = cleaned
		else:
			project.pop("icon", None)
	if clear_colour:
		project.pop("colour", None)
	elif colour is not None:
		cleaned = colour.strip()
		if cleaned:
			project["colour"] = cleaned
		else:
			project.pop("colour", None)
	return project
