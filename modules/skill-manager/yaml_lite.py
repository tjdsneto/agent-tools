"""Minimal YAML helpers for skill frontmatter and Hermes config.

Prefer PyYAML or hermes_yaml when available; fall back to a tiny subset
parser good enough for SKILL.md frontmatter and `skills.external_dirs`.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any


def _try_import_yaml():
    try:
        import yaml  # type: ignore

        return yaml
    except ImportError:
        pass
    hermes = Path.home() / ".hermes" / "hermes-agent"
    if hermes.is_dir():
        sys.path.insert(0, str(hermes))
        try:
            import hermes_yaml as yaml  # type: ignore

            return yaml
        except ImportError:
            pass
    return None


_YAML = _try_import_yaml()


def safe_load(text: str) -> Any:
    if _YAML is not None:
        return _YAML.safe_load(text)
    return _lite_load(text)


def _lite_load(text: str) -> Any:
    """Parse a very small YAML subset: mappings, nested mappings, string lists."""
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return None
    root: dict[str, Any] = {}
    stack: list[tuple[int, Any]] = [(-1, root)]
    i = 0
    while i < len(lines):
        raw = lines[i]
        indent = len(raw) - len(raw.lstrip(" "))
        content = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if content.startswith("- "):
            value = _scalar(content[2:].strip())
            if not isinstance(parent, list):
                raise ValueError(f"list item without list parent: {content}")
            parent.append(value)
            i += 1
            continue
        if ":" not in content:
            raise ValueError(f"unsupported yaml line: {content}")
        key, _, rest = content.partition(":")
        key = key.strip()
        rest = rest.strip()
        if rest == "":
            # Peek: list or mapping?
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            nxt_indent = len(nxt) - len(nxt.lstrip(" ")) if nxt else indent
            if nxt.strip().startswith("- ") and nxt_indent > indent:
                node: Any = []
            else:
                node = {}
            if isinstance(parent, dict):
                parent[key] = node
            else:
                raise ValueError(f"mapping under non-dict: {key}")
            stack.append((indent, node))
        else:
            if isinstance(parent, dict):
                parent[key] = _scalar(rest)
            else:
                raise ValueError(f"key under non-dict: {key}")
        i += 1
    return root


def _scalar(value: str) -> Any:
    if value in ("true", "True", "yes", "Yes"):
        return True
    if value in ("false", "False", "no", "No"):
        return False
    if value in ("null", "Null", "~", ""):
        return None
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def frontmatter_fallback(block: str) -> dict[str, Any]:
    """Parse SKILL.md frontmatter without a full YAML engine.

    Handles single-line values and indented / folded multiline descriptions.
    """
    metadata: dict[str, Any] = {}
    lines = block.splitlines()
    i = 0
    wanted = {
        "name",
        "description",
        "user-invocable",
        "disable-model-invocation",
    }
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if ":" not in line or line.startswith(" ") or line.startswith("\t"):
            i += 1
            continue
        key, _, rest = line.partition(":")
        key = key.strip()
        rest = rest.strip()
        if key not in wanted:
            i += 1
            continue
        if rest in ("", "|", ">", ">-", "|-"):
            chunks: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and not (nxt.startswith(" ") or nxt.startswith("\t")):
                    break
                chunks.append(nxt.strip())
                i += 1
            raw = " ".join(c for c in chunks if c)
        else:
            raw = rest.strip().strip("\"'")
            i += 1
            # Continuation lines indented under a long single-line value.
            while i < len(lines):
                nxt = lines[i]
                if not (nxt.startswith(" ") or nxt.startswith("\t")):
                    break
                if not nxt.strip():
                    i += 1
                    continue
                # Stop if this looks like another key.
                if re.match(r"\s+[A-Za-z0-9_-]+:\s*", nxt) and not nxt.strip().startswith("-"):
                    # Indented key (nested) — stop consuming for our flat keys.
                    break
                raw = (raw + " " + nxt.strip()).strip()
                i += 1
        if key in ("user-invocable", "disable-model-invocation"):
            metadata[key] = raw.lower() in ("true", "yes", "1")
        else:
            metadata[key] = raw
    return metadata


def load_skill_frontmatter(block: str) -> tuple[dict[str, Any], str | None]:
    """Return metadata and an optional parse warning."""
    if _YAML is not None:
        try:
            data = _YAML.safe_load(block) or {}
            if isinstance(data, dict) and (data.get("name") or data.get("description")):
                return data, None
        except Exception as e:  # noqa: BLE001
            return frontmatter_fallback(block), f"yaml: {e}"
    # Prefer the skill-oriented parser over the tiny generic subset.
    return frontmatter_fallback(block), None
