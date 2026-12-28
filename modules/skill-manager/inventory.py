#!/usr/bin/env python3
"""Read-only multi-harness skill inventory. Writes only under out/."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import identity as identity_mod
import skill_fs
from yaml_lite import load_skill_frontmatter, safe_load

HOME = Path.home()
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
OUT.mkdir(parents=True, exist_ok=True)
AGENT_TOOLS_SKILLS = skill_fs.AGENT_TOOLS_SKILLS
AGENT_TOOLS_ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "references",
    "assets",
    "scripts",
    "tests",
    "docs",
    "examples",
    # Claude Code moves a removed skill to <skills>/.trash/<id>/<name>/ and stops loading it.
    ".trash",
}

GLOBAL_SKILL_ROOTS = {
    "Claude Code": ".claude/skills",
    "Cursor": ".cursor/skills",
    "Codex": ".codex/skills",
    "Hermes": ".hermes/skills",
    "Compartilhadas (.agents)": ".agents/skills",
    "Gemini / Antigravity": ".gemini/config/skills",
    "Antigravity CLI": ".gemini/antigravity-cli/skills",
    "DeepSeek Harness": ".dsh/skills",
}


def add_root(roots: list, path, surface: str, origin: str, status: str = "disponível; uso não verificado"):
    p = Path(path).expanduser()
    if p.is_dir():
        roots.append((p, surface, origin, status))


def directory_plugin_source(plugin: str, home: Path = HOME) -> Path | None:
    """Folder Claude Code loads a plugin from when its marketplace is a local directory.

    installed_plugins.json records a cache copy (`installPath`) taken at install time,
    but for a `directory` marketplace Claude Code reads the plugin from the marketplace
    folder itself, so that cache goes stale as the source repo changes. Returns
    <marketplace path>/<entry source> when it exists, else None.
    """
    name, _, market = plugin.partition("@")
    try:
        known = json.loads((home / ".claude" / "plugins" / "known_marketplaces.json").read_text())
    except (OSError, ValueError):
        return None
    source = ((known.get(market) or {}).get("source")) or {}
    if source.get("source") != "directory" or not source.get("path"):
        return None
    root = Path(source["path"]).expanduser()
    try:
        manifest = json.loads((root / ".claude-plugin" / "marketplace.json").read_text())
    except (OSError, ValueError):
        return None
    for entry in manifest.get("plugins") or []:
        if entry.get("name") != name:
            continue
        rel = entry.get("source")
        if not isinstance(rel, str):  # an object source (github, url) is not inside the folder
            return None
        folder = (root / rel).resolve()
        return folder if folder.is_dir() else None
    return None


def collect_roots() -> tuple[list, list]:
    roots: list = []
    warnings: list[str] = []

    for surface, root in GLOBAL_SKILL_ROOTS.items():
        add_root(roots, HOME / root, surface, root)

    hermes_cfg = HOME / ".hermes" / "config.yaml"
    if hermes_cfg.is_file():
        try:
            text = hermes_cfg.read_text()
            try:
                config = safe_load(text) or {}
                dirs = (config.get("skills") or {}).get("external_dirs", []) or []
            except Exception:
                dirs = re.findall(r"^\s*-\s+(\S+)\s*$", text, re.M)
                # Only keep path-like entries under an external_dirs section when possible.
                if "external_dirs" in text:
                    section = text.split("external_dirs", 1)[1]
                    dirs = re.findall(r"^\s*-\s+(\S+)\s*$", section.split("\n\n")[0], re.M)
            for p in dirs:
                add_root(roots, p, "Hermes", "external_dirs")
        except Exception as e:  # noqa: BLE001
            warnings.append(f"hermes config: {e}")

    plugins_path = HOME / ".claude" / "plugins" / "installed_plugins.json"
    settings_path = HOME / ".claude" / "settings.json"
    plugin_summary: list[dict] = []
    if plugins_path.is_file() and settings_path.is_file():
        try:
            settings = json.loads(settings_path.read_text())
            plugins = json.loads(plugins_path.read_text()).get("plugins", {})
            for plugin, installs in plugins.items():
                for install in installs:
                    if install.get("scope") != "user":
                        continue
                    enabled = (settings.get("enabledPlugins") or {}).get(plugin) is True
                    status = (
                        "habilitado na configuração global"
                        if enabled
                        else "não habilitado na configuração global"
                    )
                    p = Path(
                        install.get("readFromFolder")
                        or directory_plugin_source(plugin)
                        or install["installPath"]
                    )
                    add_root(roots, p, "Claude Code", plugin, status)
                    plugin_summary.append(
                        {
                            "name": plugin,
                            "version": install.get("version"),
                            "enabled": enabled,
                            "path": str(p),
                        }
                    )
        except Exception as e:  # noqa: BLE001
            warnings.append(f"claude plugins: {e}")
    else:
        warnings.append("claude plugins/settings missing; plugin roots skipped")

    return roots, plugin_summary, warnings


# agt skills (modules/skills/generated.py) writes this marker in a folder it generates for a
# harness that reads a skill's name from SKILL.md. Read here directly, so the skill-manager
# service does not load the linker's code.
GENERATED_MARKER = ".agt-source"


def generated_source(folder: Path) -> dict | None:
    """The source skill a generated folder was built from, or None for any other folder.

    ``built_sha256`` is the source SKILL.md hash the folder was built from. ``current`` is
    whether the folder still matches the source: same SKILL.md hash and same entry list.
    """
    try:
        data = json.loads((folder / GENERATED_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("source"), str):
        return None
    source = Path(data["source"])
    try:
        current_sha = hashlib.sha256((source / "SKILL.md").read_bytes()).hexdigest()
        names = sorted(
            e.name for e in source.iterdir() if e.name != "SKILL.md" and not e.name.startswith(".")
        )
    except OSError:
        return None
    built = data.get("skill_md_sha256")
    built = built if isinstance(built, str) else None
    return {
        "source": source,
        "built_sha256": built,
        "current": built == current_sha and data.get("entries") == names,
    }


def walk_skills(roots: list) -> tuple[list[dict], list[dict]]:
    occurrences: list[dict] = []
    errors: list[dict] = []
    for base, surface, origin, status in roots:
        visited: set[str] = set()
        for current, dirs, files in os.walk(base, followlinks=True):
            p = Path(current)
            try:
                identity = str(p.resolve())
                if identity in visited:
                    dirs[:] = []
                    continue
                visited.add(identity)
                depth = len(p.relative_to(base).parts)
                if depth > 12:
                    dirs[:] = []
                    continue
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                if "SKILL.md" not in files:
                    continue
                f = p / "SKILL.md"
                # A generated folder is listed as its source skill: name, text, hash.
                gen = generated_source(p)
                skill_dir = gen["source"] if gen else p
                read = skill_dir / "SKILL.md"
                text = read.read_text(errors="replace")
                metadata: dict = {}
                if text.startswith("---"):
                    parts = text.split("---", 2)
                    if len(parts) == 3:
                        metadata, warn = load_skill_frontmatter(parts[1])
                        if warn:
                            errors.append({"path": str(read), "error": "frontmatter: " + warn[:150]})
                # A prefixed link (agt:x -> x) keeps the source folder's name.
                name = str(metadata.get("name") or skill_dir.resolve().name)
                description = re.sub(r"\s+", " ", str(metadata.get("description") or "")).strip()
                user_invocable = metadata.get("user-invocable")
                model_disabled = bool(metadata.get("disable-model-invocation"))
                means: list[str] = []
                if status.startswith("não habilitado"):
                    means.append("plugin-desabilitado")
                if user_invocable is False:
                    means.append("só-modelo")
                elif model_disabled:
                    means.append("só-usuário")
                else:
                    means.append("usuário-e-modelo")
                adapted = bool(
                    re.search(r"adapted from", text[:4000], re.I)
                    or re.search(r"adaptad[oa] (de|from)", text[:4000], re.I)
                )
                occurrences.append(
                    {
                        "name": name,
                        "description": description,
                        "surface": surface,
                        "origin": origin,
                        "status": status,
                        "path": str(f),
                        "canonical": str(read.resolve()),
                        "hash": (gen and gen["built_sha256"]) or hashlib.sha256(text.encode()).hexdigest(),
                        "excerpt": text[:2200],
                        "excerpt_truncated": len(text) > 2200,
                        "user_invocable": None if user_invocable is None else bool(user_invocable),
                        "disable_model_invocation": model_disabled,
                        "invocation_means": means,
                        "adapted_fork": adapted,
                        "is_symlink": any(path.is_symlink() for path in (f, p, *p.parents[:depth])),
                        "generated_from": str(gen["source"]) if gen else None,
                        "generated_current": bool(gen and gen["current"]),
                    }
                )
            except Exception as e:  # noqa: BLE001
                errors.append({"path": str(p), "error": str(e)[:150]})
    return occurrences, errors


def group_by_name(occurrences: list[dict]) -> list[dict]:
    by_name: dict[str, dict] = {}
    for o in occurrences:
        g = by_name.setdefault(o["name"], {"name": o["name"], "description": o["description"], "occurrences": []})
        key = (o["canonical"], o["surface"], o["origin"])
        if not any((v["canonical"], v["surface"], v["origin"]) == key for v in g["occurrences"]):
            g["occurrences"].append(o)
        if len(o["description"]) > len(g["description"]):
            g["description"] = o["description"]

    skills: list[dict] = []
    for name, g in sorted(by_name.items(), key=lambda x: x[0].casefold()):
        g["id"] = hashlib.sha256(name.encode()).hexdigest()[:16]
        g["surfaces"] = sorted({o["surface"] for o in g["occurrences"]})
        g["origins"] = sorted({o["origin"] for o in g["occurrences"]})
        g["statuses"] = sorted({o["status"] for o in g["occurrences"]})
        g["invocation_means"] = sorted({m for o in g["occurrences"] for m in o.get("invocation_means", [])})
        g["variants"] = len({o["hash"] for o in g["occurrences"]})
        g["adapted_fork"] = any(o.get("adapted_fork") for o in g["occurrences"])
        seen: set[str] = set()
        for o in g["occurrences"]:
            if o["hash"] in seen:
                o.pop("excerpt", None)
            seen.add(o["hash"])
        skills.append(g)
    return skills


def _find_source_dir(name: str, skills_dir: Path) -> Path | None:
    """Return the source skill folder under skills_dir (flat or <family>/<name>), or None."""
    if (skills_dir / name / "SKILL.md").is_file():
        return skills_dir / name
    if not skills_dir.is_dir():
        return None
    for entry in sorted(skills_dir.iterdir()):
        if entry.name.startswith(".") or not entry.is_dir() or (entry / "SKILL.md").is_file():
            continue
        candidate = entry / name
        if (candidate / "SKILL.md").is_file():
            return candidate
    return None


def source_name(name: str, skills_dir: Path) -> str:
    """name, or name without a leading <prefix>: or <prefix>- when only that is a source skill."""
    if _find_source_dir(name, skills_dir) is not None:
        return name
    for i, ch in enumerate(name):
        if ch in ":-" and i and _find_source_dir(name[i + 1 :], skills_dir) is not None:
            return name[i + 1 :]
        if ch == ":":
            break
    return name


def enrich_provenance(
    skills: list[dict],
    *,
    registry: identity_mod.IdentityRegistry | None = None,
    agent_tools_root: Path | None = None,
    enforce_allowlist: bool = True,
) -> None:
    """Attach proposed canonical source + per-destination revision status (read-only).

    When ``registry`` is provided (default: on-disk identity-registry.json),
    occurrences are linked only by explicit destination paths. Basename guesses
    remain in ``proposed_canonical`` for UI compatibility and are not authority.
    """
    reg = registry if registry is not None else identity_mod.load_registry()
    tools_root = agent_tools_root or AGENT_TOOLS_ROOT
    fp_cache: dict[str, dict | None] = {}

    def fingerprint(path: Path) -> dict | None:
        try:
            key = str(path.resolve()) if path.exists() else str(path)
        except OSError:
            key = str(path)
        if key not in fp_cache:
            if path.is_dir():
                fp_cache[key] = skill_fs.tree_fingerprint(
                    path, enforce_allowlist=enforce_allowlist
                )
            else:
                fp_cache[key] = None
        return fp_cache[key]

    skills_dir = (tools_root / "skills") if tools_root else AGENT_TOOLS_SKILLS
    for s in skills:
        name = source_name(s["name"], skills_dir)
        proposed_dir = _find_source_dir(name, skills_dir) or (skills_dir / name)
        proposed = None
        proposed_fp = None
        if (proposed_dir / "SKILL.md").is_file():
            proposed_fp = fingerprint(proposed_dir)
            proposed = {
                "kind": "agent-tools",
                "path": str(proposed_dir.resolve()),
                "skill_sha256": skill_fs.skill_md_sha(proposed_dir),
                "tree_digest16": proposed_fp["digest16"] if proposed_fp else None,
                "file_count": proposed_fp["file_count"] if proposed_fp else None,
            }

        # Unique install directories (parent of SKILL.md).
        dest_map: dict[str, dict] = {}
        identity_ids_seen: set[str] = set()
        for o in s["occurrences"]:
            skill_dir = str(Path(o["path"]).parent)
            entry = reg.match_skill_md(o["path"])
            row = dest_map.setdefault(
                skill_dir,
                {
                    "path": skill_dir,
                    "surfaces": set(),
                    "origins": set(),
                    "skill_sha256": o.get("hash"),
                    "identity_id": None,
                    "managed": False,
                    "harness": None,
                    "profile": None,
                    "project": None,
                    "fingerprint_dir": None,
                },
            )
            if o.get("generated_from") and o.get("generated_current"):
                # Its links point into the source; its SKILL.md differs only in name:.
                row["fingerprint_dir"] = o["generated_from"]
            row["surfaces"].add(o["surface"])
            row["origins"].add(o["origin"])
            if o.get("hash"):
                row["skill_sha256"] = o["hash"]
            if entry is not None:
                row["identity_id"] = entry.id
                row["managed"] = True
                identity_ids_seen.add(entry.id)
                # Fill harness/profile/project from the matching destination spec.
                try:
                    resolved = str(Path(skill_dir).resolve())
                except OSError:
                    resolved = skill_dir
                for dest in entry.destinations:
                    try:
                        if str(dest.resolved_path()) == resolved:
                            row["harness"] = dest.harness
                            row["profile"] = dest.profile
                            row["project"] = dest.project
                            break
                    except OSError:
                        continue

        # Prefer explicit identity origin over basename guess when present.
        identity_block = None
        canonical_fp = proposed_fp
        canonical_skill_sha = proposed.get("skill_sha256") if proposed else None
        if len(identity_ids_seen) == 1:
            only_id = next(iter(identity_ids_seen))
            entry = reg.get(only_id)
            assert entry is not None
            origin_dir = entry.origin_dir(tools_root)
            origin_fp = fingerprint(origin_dir) if origin_dir and origin_dir.is_dir() else None
            if origin_fp is not None:
                canonical_fp = origin_fp
                canonical_skill_sha = skill_fs.skill_md_sha(origin_dir) if origin_dir else None
            identity_block = {
                "id": entry.id,
                "origin": entry.origin.as_dict(),
                "display_name": entry.display_name,
                "origin_path": str(origin_dir) if origin_dir else None,
                "origin_skill_sha256": canonical_skill_sha,
                "origin_tree_digest16": origin_fp["digest16"] if origin_fp else None,
                "origin_file_count": origin_fp["file_count"] if origin_fp else None,
            }
        elif len(identity_ids_seen) > 1:
            identity_block = {
                "id": None,
                "conflict": sorted(identity_ids_seen),
                "note": "occurrences link to more than one explicit identity; no single origin",
            }

        destinations: list[dict] = []
        statuses: list[str] = []
        for skill_dir, row in sorted(dest_map.items()):
            p = Path(skill_dir)
            fp_dir = Path(row["fingerprint_dir"]) if row.get("fingerprint_dir") else p
            fp = fingerprint(fp_dir) if fp_dir.is_dir() else None
            skill_sha = row.get("skill_sha256") or skill_fs.skill_md_sha(p)
            tree_diff = skill_fs.compare_trees(canonical_fp, fp) if canonical_fp or fp else None
            if not (proposed or identity_block and identity_block.get("id")):
                status = "no_canonical"
            elif skill_sha and canonical_skill_sha and skill_sha == canonical_skill_sha:
                if (
                    tree_diff
                    and tree_diff.get("evidence") == "sufficient"
                    and tree_diff.get("equivalent")
                ):
                    status = "current"
                else:
                    status = "partial"  # same SKILL.md, different/missing tree
            elif skill_sha and canonical_skill_sha:
                status = "stale"
            else:
                status = "unknown"
            statuses.append(status)
            dest_row = {
                "path": skill_dir,
                "surfaces": sorted(row["surfaces"]),
                "origins": sorted(row["origins"]),
                "skill_sha256": skill_sha,
                "tree_digest16": fp["digest16"] if fp else None,
                "file_count": fp["file_count"] if fp else None,
                "vs_canonical": status,
                "identity_id": row.get("identity_id"),
                "managed": bool(row.get("managed")),
                "harness": row.get("harness"),
                "profile": row.get("profile"),
                "project": row.get("project"),
            }
            if tree_diff is not None:
                dest_row["tree_diff"] = {
                    "evidence": tree_diff["evidence"],
                    "evidence_reason": tree_diff.get("evidence_reason"),
                    "missing": tree_diff["missing"],
                    "extra": tree_diff["extra"],
                    "diverging": tree_diff["diverging"],
                    "equivalent": tree_diff["equivalent"],
                }
            destinations.append(dest_row)

        if not (proposed or (identity_block and identity_block.get("id"))):
            overall = "no_canonical"
        elif statuses and all(x == "current" for x in statuses):
            overall = "current"
        elif statuses and all(x in {"current", "partial"} for x in statuses) and any(
            x == "partial" for x in statuses
        ):
            overall = "partial"
        elif "stale" in statuses and any(x in {"current", "partial"} for x in statuses):
            overall = "mixed"
        elif statuses and all(x == "stale" for x in statuses):
            overall = "stale"
        else:
            overall = "unknown"

        # Content variants by SKILL.md hash (harness list).
        by_hash: dict[str, list[str]] = {}
        for o in s["occurrences"]:
            h = o.get("hash") or "unknown"
            by_hash.setdefault(h, []).append(f"{o['surface']} · {o['origin']}")

        unmanaged = sum(1 for d in destinations if not d.get("managed"))
        s["provenance"] = {
            "proposed_canonical": proposed,
            "identity": identity_block,
            "vs_canonical": overall,
            "content_variants": [
                {"skill_sha256": h, "installations": sorted(set(labs))}
                for h, labs in sorted(by_hash.items(), key=lambda x: (-len(x[1]), x[0]))
            ],
            "destinations": destinations,
            "unmanaged_destination_count": unmanaged,
            "note": (
                "identity (when present) is the explicit registry link; "
                "proposed_canonical remains a basename guess from agent-tools/skills/<name> "
                "and is not authority to overwrite installs. vs_canonical compares SKILL.md "
                "and tree fingerprint when readable; incomplete trees are insufficient evidence."
            ),
        }


def main() -> int:
    roots, plugin_summary, warnings = collect_roots()
    occurrences, errors = walk_skills(roots)
    skills = group_by_name(occurrences)
    enrich_provenance(skills)
    report = {
        "created_at": datetime.now().astimezone().isoformat(),
        "skills": skills,
        "plugins": plugin_summary,
        "supported_surfaces": list(GLOBAL_SKILL_ROOTS),
        "roots": [
            {"path": str(p), "surface": s, "origin": o, "status": st} for p, s, o, st in roots
        ],
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "skills": len(skills),
            "occurrences": sum(len(s["occurrences"]) for s in skills),
            "canonical_files": len({o["canonical"] for o in occurrences}),
            "roots": len(roots),
        },
        "scope": (
            "Skills encontradas em Claude Code, Cursor, Codex, Hermes (default + external_dirs), "
            ".agents, Gemini/Antigravity, Antigravity CLI, DeepSeek Harness e plugins Claude de escopo user. "
            "Não inclui skills locais de projetos, perfis de personas, plugins só de projeto, "
            "regras/commands que não são SKILL.md, nem pacotes remotos não instalados. "
            "Agrupamento por nome declarado; variantes de conteúdo ficam explícitas. "
            "Disponibilidade não comprova uso ou ativação."
        ),
    }
    out_path = OUT / "inventory.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    summary = {
        "counts": report["counts"],
        "errors": len(errors),
        "warnings": warnings,
        "bytes": out_path.stat().st_size,
        "out": str(out_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if warnings:
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
    if errors:
        print(f"warning: {len(errors)} read errors (see inventory.json)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
