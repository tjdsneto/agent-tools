"""agent-tools project registry: short codes, roots, icons."""

from agent_projects.lookup import project_for_cwd, project_for_path
from agent_projects.store import RegistryError, load, save

__all__ = [
	"RegistryError",
	"load",
	"save",
	"project_for_cwd",
	"project_for_path",
]
