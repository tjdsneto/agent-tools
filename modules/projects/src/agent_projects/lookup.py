"""Map a cwd to a registered project."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from agent_projects.store import load, normalize_root, roots_overlap


def git_main_checkout(cwd: str | Path) -> str | None:
	"""Absolute path of the main checkout for a cwd inside a git worktree, else None.

	Mirrors the inbox 0103 fix: linked worktrees resolve through git-common-dir to the
	repository that owns them. Plain folders and non-git paths return None.
	"""
	try:
		out = subprocess.run(
			[
				"git", "-C", str(cwd), "rev-parse", "--path-format=absolute",
				"--show-toplevel", "--git-dir", "--git-common-dir",
			],
			capture_output=True, text=True, timeout=5,
		)
	except (OSError, subprocess.TimeoutExpired):
		return None
	paths = out.stdout.splitlines()
	if out.returncode != 0 or len(paths) != 3:
		return None
	_root, git_dir, common_dir = paths
	if git_dir == common_dir:
		return _root
	return str(Path(common_dir).parent)


def resolve_cwd(cwd: str | Path) -> str:
	"""Canonical path used for registry matching: main checkout when linked, else resolved cwd."""
	path = Path(cwd).expanduser()
	try:
		resolved = path.resolve()
	except OSError:
		resolved = path
	main = git_main_checkout(resolved)
	return normalize_root(main or resolved)


def project_for_cwd(
	cwd: str | Path | None,
	data: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
	"""Return the registered project whose root best matches cwd, or None.

	Linked worktrees resolve to their main checkout first. Among roots that contain
	the resolved path, the longest root wins. A cwd under no root returns None.
	"""
	if cwd is None or str(cwd).strip() == "":
		return None
	registry = data if data is not None else load()
	resolved = resolve_cwd(cwd)
	best: tuple[int, dict[str, Any]] | None = None
	for project in registry.get("projects") or []:
		for root in project.get("roots") or []:
			root_norm = normalize_root(root)
			if resolved == root_norm or roots_overlap(resolved, root_norm):
				# Only count when resolved is under root (or equal), not when root is under cwd.
				try:
					Path(resolved).relative_to(root_norm)
				except ValueError:
					continue
				length = len(Path(root_norm).parts)
				if best is None or length > best[0]:
					best = (length, project)
	return best[1] if best else None


def project_for_path(
	path: str | Path | None,
	data: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
	"""Lookup by a stored project path (may be a root or any path under one)."""
	if path is None or str(path).strip() == "":
		return None
	# Absolute project paths from the inbox are matched like a cwd.
	if os.path.isabs(str(path)):
		return project_for_cwd(path, data)
	# Bare folder names: match by registered project name.
	registry = data if data is not None else load()
	needle = Path(str(path)).name.casefold()
	for project in registry.get("projects") or []:
		if str(project.get("name") or "").casefold() == needle:
			return project
	return None
