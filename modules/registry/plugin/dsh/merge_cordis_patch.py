"""Merge the agent-registry Cordis insert into a profile cordis.patch.yml body.

Preserves every non-managed sequence entry. Only the agent-registry insert is
removed and re-appended. A leading comment header alone must not wipe patches.
"""

from __future__ import annotations

import re
from pathlib import Path

MARKER = "agent-registry Cordis plugin"

STOCK_HEADER = (
    "# Your patch layer for this dsh profile, applied after every bundle layer:\n"
    "# a top-level YAML array of loader patch entries (id-targeted config\n"
    "# overrides, disables, and insert lists; `!!js` expressions allowed).\n"
)

_MANAGED_RE = re.compile(
    rf"(?:^|\n)# {re.escape(MARKER)}[^\n]*\n- insert:\n(?:[ \t]+[^\n]*\n)+",
    re.M,
)
_BARE_INSERT_RE = re.compile(
    r"(?:^|\n)- insert:\n(?:[ \t]+[^\n]*\n)*?[ \t]+- id: agent-registry\n(?:[ \t]+[^\n]*\n)*",
    re.M,
)


def _has_sequence_entries(body: str) -> bool:
    """True when the body still has a YAML sequence item (a line starting with '-')."""
    return any(line.lstrip().startswith("-") for line in body.splitlines())


def entry_point(plugin_path: str | Path) -> str:
    """Return the module file Cordis can import.

    Cordis turns `name` into an ES module URL. Node rejects a directory import
    (`ERR_UNSUPPORTED_DIR_IMPORT`), so a plugin folder must point at its entry
    file (`index.js`), not the folder.
    """
    path = Path(plugin_path)
    if path.is_dir():
        path = path / "index.js"
    return path.resolve().as_posix()


def insert_block(plugin_path: str | Path) -> str:
    path = entry_point(plugin_path)
    return (
        f"# {MARKER} (managed by modules/registry/plugin/install)\n"
        "- insert:\n"
        "    - id: agent-registry\n"
        f"      name: '{path}'\n"
    )


def merge_cordis_patch(
    existing: str,
    plugin_path: str | Path,
    *,
    header: str = STOCK_HEADER,
) -> str:
    """Return a cordis.patch.yml body with our insert merged in.

    Non-managed entries are kept. Empty / comments-only bodies get the stock
    header plus the insert. Bodies that start with '#' but still hold sequence
    entries keep those entries.
    """
    insert_yaml = insert_block(plugin_path)
    body = _MANAGED_RE.sub("\n", existing or "")
    body = _BARE_INSERT_RE.sub("\n", body)
    # Drop an empty-sequence stub so the file is a single sequence of patches.
    body = re.sub(r"(?m)^\s*\[\s*\]\s*$", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    if not body or not _has_sequence_entries(body):
        return header + "\n" + insert_yaml

    return body.rstrip() + "\n\n" + insert_yaml
