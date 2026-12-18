from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agent_projects.lookup import project_for_cwd
from agent_projects.store import add_project


def _git_init(path: Path) -> None:
	path.mkdir(parents=True, exist_ok=True)
	subprocess.run(["git", "init", "-q"], cwd=path, check=True)
	(path / "README").write_text("x\n")
	subprocess.run(["git", "add", "README"], cwd=path, check=True)
	subprocess.run(
		["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
		 "commit", "-qm", "init"],
		cwd=path, check=True,
	)


def test_lookup_main_worktree_umbrella_nested_and_none(tmp_path: Path):
	umbrella = tmp_path / "obra-manager"
	nested = umbrella / "obra-saas"
	main = tmp_path / "agent-tools"
	_git_init(main)
	umbrella.mkdir()
	(umbrella / ".ana").mkdir()
	_git_init(nested)

	# Linked worktree of main
	worktree = tmp_path / "agent-tools-wt" / "0166"
	subprocess.run(
		["git", "-C", str(main), "worktree", "add", "-q", str(worktree), "-b", "tn/test"],
		check=True,
	)

	data = {"version": 1, "projects": []}
	add_project(data, name="agent-tools", code="at", roots=[str(main)])
	add_project(data, name="obra-manager", code="om", roots=[str(umbrella)])

	assert project_for_cwd(main, data)["code"] == "at"
	assert project_for_cwd(worktree, data)["code"] == "at"
	assert project_for_cwd(umbrella / ".ana" / "tmp" / "scratch", data)["code"] == "om"
	assert project_for_cwd(nested, data)["code"] == "om"
	assert project_for_cwd(tmp_path / "nowhere", data) is None


def test_longest_root_wins_within_one_project(tmp_path: Path):
	"""Cross-project root overlap is refused; longest match still picks among one project's roots."""
	outer = tmp_path / "outer"
	inner = outer / "inner"
	outer.mkdir()
	inner.mkdir()
	data = {"version": 1, "projects": []}
	add_project(data, name="umbrella", code="um", roots=[str(outer), str(inner)])
	matched = project_for_cwd(inner / "file.txt", data)
	assert matched["code"] == "um"
	assert project_for_cwd(outer / "other", data)["code"] == "um"
