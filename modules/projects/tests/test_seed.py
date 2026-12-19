from __future__ import annotations

import json
from pathlib import Path

from agent_projects.seed import apply_proposals, propose, propose_code
from agent_projects.store import load


def test_propose_code_avoids_taken_and_reserved():
	assert propose_code("agent-tools", set()) == "at"
	assert propose_code("am-videos", set()) == "av"
	assert propose_code("agent-tools", {"at"}) != "at"
	code = propose_code("x", set())
	assert code != "x"
	assert len(code) in (2, 3)


def test_propose_and_apply_from_ana_fixture(tmp_path: Path, monkeypatch):
	ana = tmp_path / "ana-registry.json"
	proj_a = tmp_path / "agent-tools"
	proj_b = tmp_path / "am-videos"
	proj_a.mkdir()
	proj_b.mkdir()
	ana.write_text(json.dumps({
		"protocolVersion": 1,
		"projects": [
			{"path": str(proj_a), "name": "agent-tools"},
			{"path": str(proj_b), "name": "am-videos"},
		],
	}))
	store = tmp_path / "registry.json"
	monkeypatch.setenv("AGT_PROJECTS_STORE", str(store))
	# No inbox connection in unit test: pass a dead DSN so load_inbox_projects returns [].
	proposals = propose(ana_registry=ana, inbox_dsn="host=127.0.0.1 port=1 dbname=nope connect_timeout=1")
	codes = {p["code"] for p in proposals}
	names = {p["name"] for p in proposals}
	assert names == {"agent-tools", "am-videos"}
	assert "at" in codes
	assert "av" in codes
	assert len(codes) == 2
	apply_proposals(proposals)
	loaded = load()
	assert {p["code"] for p in loaded["projects"]} == codes
	# Second seed proposes nothing new
	assert propose(ana_registry=ana, inbox_dsn="host=127.0.0.1 port=1 dbname=nope connect_timeout=1") == []
