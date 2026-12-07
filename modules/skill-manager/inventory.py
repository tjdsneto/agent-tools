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

import skill_fs
from yaml_lite import load_skill_frontmatter, safe_load

HOME = Path.home()
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
OUT.mkdir(parents=True, exist_ok=True)
AGENT_TOOLS_SKILLS = skill_fs.AGENT_TOOLS_SKILLS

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
}


def add_root(roots: list, path, surface: str, origin: str, status: str = "disponível; uso não verificado"):
    p = Path(path).expanduser()
    if p.is_dir():
        roots.append((p, surface, origin, status))


def collect_roots() -> tuple[list, list]:
    roots: list = []
    warnings: list[str] = []

    for folder, surface in [
        (".claude", "Claude Code"),
        (".cursor", "Cursor"),
        (".codex", "Codex"),
        (".hermes", "Hermes"),
    ]:
        add_root(roots, HOME / folder / "skills", surface, f"{folder}/skills")

    add_root(roots, HOME / ".agents" / "skills", "Compartilhadas (.agents)", ".agents/skills")
    add_root(roots, HOME / ".gemini" / "config" / "skills", "Gemini / Antigravity", ".gemini/config/skills")
    add_root(
        roots,
        HOME / ".gemini" / "antigravity-cli" / "skills",
        "Antigravity CLI",
        ".gemini/antigravity-cli/skills",
    )
    add_root(roots, HOME / ".dsh" / "skills", "DeepSeek Harness", ".dsh/skills")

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
                    p = Path(install.get("readFromFolder") or install["installPath"])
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
                if len(p.relative_to(base).parts) > 12:
                    dirs[:] = []
                    continue
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                if "SKILL.md" not in files:
                    continue
                f = p / "SKILL.md"
                text = f.read_text(errors="replace")
                metadata: dict = {}
                if text.startswith("---"):
                    parts = text.split("---", 2)
                    if len(parts) == 3:
                        metadata, warn = load_skill_frontmatter(parts[1])
                        if warn:
                            errors.append({"path": str(f), "error": "frontmatter: " + warn[:150]})
                name = str(metadata.get("name") or p.name)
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
                        "canonical": str(f.resolve()),
                        "hash": hashlib.sha256(text.encode()).hexdigest(),
                        "excerpt": text[:2200],
                        "excerpt_truncated": len(text) > 2200,
                        "user_invocable": None if user_invocable is None else bool(user_invocable),
                        "disable_model_invocation": model_disabled,
                        "invocation_means": means,
                        "adapted_fork": adapted,
                        "is_symlink": f.is_symlink() or p.is_symlink(),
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


def enrich_provenance(skills: list[dict]) -> None:
    """Attach proposed canonical source + per-destination revision status (read-only)."""
    fp_cache: dict[str, dict | None] = {}

    def fingerprint(path: Path) -> dict | None:
        key = str(path.resolve()) if path.exists() else str(path)
        if key not in fp_cache:
            fp_cache[key] = skill_fs.tree_fingerprint(path) if path.is_dir() else None
        return fp_cache[key]

    for s in skills:
        name = s["name"]
        proposed_dir = AGENT_TOOLS_SKILLS / name
        proposed = None
        if (proposed_dir / "SKILL.md").is_file():
            fp = fingerprint(proposed_dir)
            proposed = {
                "kind": "agent-tools",
                "path": str(proposed_dir.resolve()),
                "skill_sha256": skill_fs.skill_md_sha(proposed_dir),
                "tree_digest16": fp["digest16"] if fp else None,
                "file_count": fp["file_count"] if fp else None,
            }

        # Unique install directories (parent of SKILL.md).
        dest_map: dict[str, dict] = {}
        for o in s["occurrences"]:
            skill_dir = str(Path(o["path"]).parent)
            row = dest_map.setdefault(
                skill_dir,
                {
                    "path": skill_dir,
                    "surfaces": set(),
                    "origins": set(),
                    "skill_sha256": o.get("hash"),
                },
            )
            row["surfaces"].add(o["surface"])
            row["origins"].add(o["origin"])
            if o.get("hash"):
                row["skill_sha256"] = o["hash"]

        destinations: list[dict] = []
        statuses: list[str] = []
        for skill_dir, row in sorted(dest_map.items()):
            p = Path(skill_dir)
            fp = fingerprint(p) if p.is_dir() else None
            skill_sha = row.get("skill_sha256") or skill_fs.skill_md_sha(p)
            if not proposed:
                status = "no_canonical"
            elif skill_sha and proposed.get("skill_sha256") and skill_sha == proposed["skill_sha256"]:
                if (
                    fp
                    and proposed.get("tree_digest16")
                    and fp["digest16"] == proposed["tree_digest16"]
                ):
                    status = "current"
                else:
                    status = "partial"  # same SKILL.md, different/missing tree
            elif skill_sha and proposed.get("skill_sha256"):
                status = "stale"
            else:
                status = "unknown"
            statuses.append(status)
            destinations.append(
                {
                    "path": skill_dir,
                    "surfaces": sorted(row["surfaces"]),
                    "origins": sorted(row["origins"]),
                    "skill_sha256": skill_sha,
                    "tree_digest16": fp["digest16"] if fp else None,
                    "file_count": fp["file_count"] if fp else None,
                    "vs_canonical": status,
                }
            )

        if not proposed:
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

        s["provenance"] = {
            "proposed_canonical": proposed,
            "vs_canonical": overall,
            "content_variants": [
                {"skill_sha256": h, "installations": sorted(set(labs))}
                for h, labs in sorted(by_hash.items(), key=lambda x: (-len(x[1]), x[0]))
            ],
            "destinations": destinations,
            "note": (
                "proposed_canonical is a guess from agent-tools/skills/<name>; "
                "not authority to overwrite installs. vs_canonical compares SKILL.md "
                "and tree fingerprint when readable."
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
            ".agents, Gemini/Antigravity, DeepSeek Harness e plugins Claude de escopo user. "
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
