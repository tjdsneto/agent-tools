"""Propose project-registry entries from ana's registry and the inbox store."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable

from agent_projects.store import (
	RESERVED_CODES,
	add_project,
	load,
	normalize_code,
	normalize_root,
	save,
	validate_code,
)

DEFAULT_ANA_REGISTRY = Path.home() / "projects" / "ana" / "agent-layer" / "registry.json"
CODE_BODY = re.compile(r"[a-z0-9]+")


def _tokens(name: str) -> list[str]:
	parts = re.split(r"[^A-Za-z0-9]+", name)
	return [p for p in parts if p]


def propose_code(name: str, taken: set[str]) -> str:
	"""Build a 2–3 letter code from initials; never collide with taken or reserved codes."""
	tokens = _tokens(name)
	letters = "".join(t[0] for t in tokens if t).casefold()
	letters = "".join(ch for ch in letters if ch.isalpha())
	candidates: list[str] = []
	if len(letters) >= 2:
		candidates.append(letters[:2])
	if len(letters) >= 3:
		candidates.append(letters[:3])
	# Fallbacks from the compact name body.
	body = "".join(CODE_BODY.findall(name.casefold()))
	if len(body) >= 2:
		candidates.append(body[:2])
	if len(body) >= 3:
		candidates.append(body[:3])
	# Last resort: walk alphabet suffixes on the first two letters.
	base = (candidates[0] if candidates else "p")[:2]
	if len(base) < 2:
		base = (base + "p")[:2]
	for ch in "abcdefghijklmnopqrstuvwxyz":
		candidates.append((base[:1] + ch) if len(base) >= 1 else f"p{ch}")
		candidates.append(base[:2] + ch)
	seen: set[str] = set()
	for raw in candidates:
		try:
			code = validate_code(raw)
		except ValueError:
			continue
		if code in seen:
			continue
		seen.add(code)
		if code not in taken and code not in RESERVED_CODES:
			return code
	raise RuntimeError(f"could not allocate a short code for {name!r}")


def _is_git_root(path: Path) -> bool:
	try:
		out = subprocess.run(
			["git", "-C", str(path), "rev-parse", "--path-format=absolute", "--show-toplevel"],
			capture_output=True, text=True, timeout=5,
		)
	except (OSError, subprocess.TimeoutExpired):
		return False
	if out.returncode != 0:
		return False
	top = out.stdout.strip()
	try:
		return Path(top).resolve() == path.resolve()
	except OSError:
		return False


def _holds_ana(path: Path) -> bool:
	return (path / ".ana").is_dir()


def _qualifies_inbox_project(path: str) -> bool:
	p = Path(path)
	if not p.is_absolute() or not p.exists():
		return False
	return _is_git_root(p) or _holds_ana(p)


def load_ana_projects(ana_registry: Path) -> list[dict[str, str]]:
	if not ana_registry.exists():
		return []
	try:
		data = json.loads(ana_registry.read_text())
	except (json.JSONDecodeError, OSError):
		return []
	out: list[dict[str, str]] = []
	for row in data.get("projects") or []:
		path = row.get("path")
		name = row.get("name") or (Path(path).name if path else None)
		if not path or not name:
			continue
		out.append({"name": str(name), "root": normalize_root(path), "source": "ana"})
	return out


def load_inbox_projects(dsn: str | None = None) -> list[dict[str, str]]:
	"""Distinct project paths stored by the inbox that are git roots or hold .ana/."""
	try:
		import psycopg
	except ImportError:
		return []
	conninfo = dsn or os.environ.get("AGENT_INBOX_DSN") or "host=localhost port=5433 dbname=agent_inbox"
	try:
		conn = psycopg.connect(conninfo, autocommit=True)
	except Exception:
		return []
	try:
		rows = conn.execute(
			"SELECT DISTINCT project FROM entries WHERE project IS NOT NULL ORDER BY project"
		).fetchall()
	except Exception:
		return []
	finally:
		conn.close()
	out: list[dict[str, str]] = []
	for row in rows:
		project = row["project"] if isinstance(row, dict) else row[0]
		if not project or not _qualifies_inbox_project(str(project)):
			continue
		path = Path(str(project))
		out.append({
			"name": path.name or str(path),
			"root": normalize_root(path),
			"source": "inbox",
		})
	return out


def merge_candidates(rows: Iterable[dict[str, str]]) -> list[dict[str, Any]]:
	"""Collapse by normalized root; prefer ana name when both sources name the same root."""
	by_root: dict[str, dict[str, Any]] = {}
	for row in rows:
		root = normalize_root(row["root"])
		existing = by_root.get(root)
		if existing is None:
			by_root[root] = {
				"name": row["name"],
				"root": root,
				"sources": [row["source"]],
			}
			continue
		if row["source"] not in existing["sources"]:
			existing["sources"].append(row["source"])
		if row["source"] == "ana":
			existing["name"] = row["name"]
	return sorted(by_root.values(), key=lambda r: r["name"].casefold())


def propose(
	*,
	ana_registry: Path | None = None,
	inbox_dsn: str | None = None,
	existing: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
	"""Return proposed entries not already present (by overlapping root or equal code)."""
	registry = existing if existing is not None else load()
	taken_codes = {
		normalize_code(str(p.get("code") or ""))
		for p in registry.get("projects") or []
		if p.get("code")
	}
	taken_roots = [
		normalize_root(r)
		for p in registry.get("projects") or []
		for r in (p.get("roots") or [])
	]
	ana_path = ana_registry if ana_registry is not None else DEFAULT_ANA_REGISTRY
	candidates = merge_candidates(
		[*load_ana_projects(ana_path), *load_inbox_projects(inbox_dsn)]
	)
	proposals: list[dict[str, Any]] = []
	for row in candidates:
		root = row["root"]
		if any(
			root == existing_root
			or Path(root).is_relative_to(existing_root)
			or Path(existing_root).is_relative_to(root)
			for existing_root in taken_roots
		):
			continue
		code = propose_code(row["name"], taken_codes)
		taken_codes.add(code)
		taken_roots.append(root)
		proposals.append({
			"name": row["name"],
			"code": code,
			"roots": [root],
			"sources": row["sources"],
		})
	return proposals


def apply_proposals(
	proposals: list[dict[str, Any]],
	*,
	existing: dict[str, Any] | None = None,
	path=None,
) -> dict[str, Any]:
	data = existing if existing is not None else load()
	for row in proposals:
		add_project(
			data,
			name=row["name"],
			code=row["code"],
			roots=list(row["roots"]),
		)
	save(data, path)
	return data
