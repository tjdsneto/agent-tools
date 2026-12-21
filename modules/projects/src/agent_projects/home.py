"""Where the project registry lives on this machine."""

from __future__ import annotations

import os
from pathlib import Path

STORE_NAME = "registry.json"
HOME_ENV = "AGT_PROJECTS_HOME"
STORE_ENV = "AGT_PROJECTS_STORE"


def projects_home(env: dict[str, str] | None = None) -> Path:
	"""$AGT_PROJECTS_HOME, else ${XDG_CONFIG_HOME:-~/.config}/agent-tools/projects."""
	environ = env if env is not None else os.environ
	home = environ.get(HOME_ENV)
	if home:
		return Path(home).expanduser()
	base = environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
	return Path(base).expanduser() / "agent-tools" / "projects"


def store_path(env: dict[str, str] | None = None) -> Path:
	"""Full path of the registry JSON. $AGT_PROJECTS_STORE overrides the home folder."""
	environ = env if env is not None else os.environ
	override = environ.get(STORE_ENV)
	if override:
		return Path(override).expanduser()
	return projects_home(environ) / STORE_NAME
