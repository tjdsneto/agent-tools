from __future__ import annotations

import json
from pathlib import Path

from agent_projects.cli import main


def test_cli_add_list_show_change_clash(tmp_path: Path, monkeypatch, capsys):
	store = tmp_path / "registry.json"
	monkeypatch.setenv("AGT_PROJECTS_STORE", str(store))
	root = tmp_path / "agent-tools"
	root.mkdir()
	assert main([
		"add", "--name", "agent-tools", "--code", "at", "--root", str(root), "--icon", "🧰",
	]) == 0
	capsys.readouterr()
	assert main(["list", "--json"]) == 0
	listed = json.loads(capsys.readouterr().out)
	assert listed[0]["code"] == "at"
	assert main(["show", "at", "--json"]) == 0
	shown = json.loads(capsys.readouterr().out)
	assert shown["icon"] == "🧰"
	assert main(["change", "at", "--name", "Agent Tools"]) == 0
	capsys.readouterr()
	assert main([
		"add", "--name", "atlas", "--code", "at", "--root", str(tmp_path / "atlas"),
	]) == 1
	err = capsys.readouterr().err
	assert "already used" in err
