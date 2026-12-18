from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_projects.store import (
	RegistryError,
	add_project,
	change_project,
	load,
	roots_overlap,
	save,
	validate_code,
)


def test_validate_code_rules():
	assert validate_code("AT") == "at"
	assert validate_code("av") == "av"
	with pytest.raises(RegistryError, match="reserved"):
		validate_code("x")
	with pytest.raises(RegistryError, match="2 or 3"):
		validate_code("a")
	with pytest.raises(RegistryError, match="2 or 3"):
		validate_code("tool")


def test_roots_overlap_parent_child_and_equal(tmp_path: Path):
	parent = str(tmp_path / "umbrella")
	child = str(tmp_path / "umbrella" / "repo")
	other = str(tmp_path / "elsewhere")
	assert roots_overlap(parent, parent)
	assert roots_overlap(parent, child)
	assert roots_overlap(child, parent)
	assert not roots_overlap(parent, other)


def test_add_refuses_code_and_root_clash(tmp_path: Path):
	data = {"version": 1, "projects": []}
	add_project(data, name="agent-tools", code="at", roots=[str(tmp_path / "agent-tools")])
	with pytest.raises(RegistryError, match="already used by project 'agent-tools'"):
		add_project(data, name="atlas", code="AT", roots=[str(tmp_path / "atlas")])
	with pytest.raises(RegistryError, match="overlaps"):
		add_project(
			data, name="nested", code="ne",
			roots=[str(tmp_path / "agent-tools" / "modules")],
		)


def test_change_and_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
	store = tmp_path / "registry.json"
	monkeypatch.setenv("AGT_PROJECTS_STORE", str(store))
	data = load()
	add_project(
		data, name="agent-tools", code="at", roots=[str(tmp_path / "agent-tools")],
		icon="🧰", colour="#336699",
	)
	save(data)
	loaded = load()
	assert loaded["projects"][0]["code"] == "at"
	assert loaded["projects"][0]["icon"] == "🧰"
	change_project(loaded, "at", name="Agent Tools", add_roots=[str(tmp_path / "agent-tools-wt")])
	save(loaded)
	again = json.loads(store.read_text())
	assert again["projects"][0]["name"] == "Agent Tools"
	assert len(again["projects"][0]["roots"]) == 2
