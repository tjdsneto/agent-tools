"""Explicit skill identity registry (read-only).

Logical id is stable across content revisions. Origin is repo/package + subdir.
Destinations are explicit harness/path links — basename alone never merges
two origins or marks an occurrence as managed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_REGISTRY = ROOT / "data" / "identity-registry.json"
AGENT_TOOLS_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Origin:
    kind: str
    package: str
    subdir: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "package": self.package, "subdir": self.subdir}


@dataclass(frozen=True)
class DestinationSpec:
    harness: str
    path: str
    profile: str | None = None
    project: str | None = None

    def resolved_path(self) -> Path:
        return Path(self.path).expanduser().resolve()

    def as_dict(self) -> dict:
        d: dict = {"harness": self.harness, "path": self.path}
        if self.profile is not None:
            d["profile"] = self.profile
        if self.project is not None:
            d["project"] = self.project
        return d


@dataclass
class IdentityEntry:
    id: str
    origin: Origin
    destinations: list[DestinationSpec] = field(default_factory=list)
    display_name: str | None = None

    def origin_dir(self, agent_tools_root: Path | None = None) -> Path | None:
        """Resolve origin directory when it is an agent-tools repo path."""
        base = agent_tools_root or AGENT_TOOLS_ROOT
        if self.origin.kind == "repo" and self.origin.package == "agent-tools":
            return (base / self.origin.subdir).resolve()
        if self.origin.kind == "path":
            return Path(self.origin.subdir).expanduser().resolve()
        return None

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "origin": self.origin.as_dict(),
            "destinations": [d.as_dict() for d in self.destinations],
        }


@dataclass
class IdentityRegistry:
    version: int
    entries: list[IdentityEntry]
    by_id: dict[str, IdentityEntry] = field(default_factory=dict)
    by_destination: dict[str, IdentityEntry] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_id = {e.id: e for e in self.entries}
        dest: dict[str, IdentityEntry] = {}
        for e in self.entries:
            for d in e.destinations:
                try:
                    key = str(d.resolved_path())
                except OSError:
                    continue
                dest[key] = e
        self.by_destination = dest

    def get(self, identity_id: str) -> IdentityEntry | None:
        return self.by_id.get(identity_id)

    def match_path(self, path: Path | str) -> IdentityEntry | None:
        """Return the managed identity for an install directory, if linked."""
        try:
            key = str(Path(path).expanduser().resolve())
        except OSError:
            return None
        return self.by_destination.get(key)

    def match_skill_md(self, skill_md_path: Path | str) -> IdentityEntry | None:
        p = Path(skill_md_path)
        return self.match_path(p.parent if p.name == "SKILL.md" else p)


def load_registry(path: Path | None = None) -> IdentityRegistry:
    reg_path = path or DEFAULT_REGISTRY
    data = json.loads(reg_path.read_text(encoding="utf-8"))
    entries: list[IdentityEntry] = []
    for raw in data.get("entries") or []:
        origin_raw = raw["origin"]
        origin = Origin(
            kind=str(origin_raw["kind"]),
            package=str(origin_raw["package"]),
            subdir=str(origin_raw["subdir"]),
        )
        dests = [
            DestinationSpec(
                harness=str(d["harness"]),
                path=str(d["path"]),
                profile=d.get("profile"),
                project=d.get("project"),
            )
            for d in (raw.get("destinations") or [])
        ]
        entries.append(
            IdentityEntry(
                id=str(raw["id"]),
                origin=origin,
                destinations=dests,
                display_name=raw.get("display_name"),
            )
        )
    return IdentityRegistry(version=int(data.get("version") or 1), entries=entries)


def registry_from_dict(data: dict) -> IdentityRegistry:
    """Build a registry from an in-memory dict (tests / fixtures)."""
    entries: list[IdentityEntry] = []
    for raw in data.get("entries") or []:
        origin_raw = raw["origin"]
        origin = Origin(
            kind=str(origin_raw["kind"]),
            package=str(origin_raw["package"]),
            subdir=str(origin_raw["subdir"]),
        )
        dests = [
            DestinationSpec(
                harness=str(d["harness"]),
                path=str(d["path"]),
                profile=d.get("profile"),
                project=d.get("project"),
            )
            for d in (raw.get("destinations") or [])
        ]
        entries.append(
            IdentityEntry(
                id=str(raw["id"]),
                origin=origin,
                destinations=dests,
                display_name=raw.get("display_name"),
            )
        )
    return IdentityRegistry(version=int(data.get("version") or 1), entries=entries)
