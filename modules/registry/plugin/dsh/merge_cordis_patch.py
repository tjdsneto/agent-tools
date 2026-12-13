"""Merge a managed Cordis insert into a profile cordis.patch.yml body.

Preserves every non-managed sequence entry. Only the managed insert (agent-registry
by default; other modules pass their own plugin id and marker) is removed and
re-appended. A leading comment header alone must not wipe patches.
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

PLUGIN_ID = "agent-registry"
MANAGED_BY = "modules/registry/plugin/install"


def _managed_re(marker: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?:^|\n)# {re.escape(marker)}[^\n]*\n- insert:\n(?:[ \t]+[^\n]*\n)+",
        re.M,
    )


def _bare_insert_re(plugin_id: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?:^|\n)- insert:\n(?:[ \t]+[^\n]*\n)*?[ \t]+- id: {re.escape(plugin_id)}\n(?:[ \t]+[^\n]*\n)*",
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


def insert_block(
    plugin_path: str | Path,
    *,
    plugin_id: str = PLUGIN_ID,
    marker: str = MARKER,
    managed_by: str = MANAGED_BY,
) -> str:
    path = entry_point(plugin_path)
    return (
        f"# {marker} (managed by {managed_by})\n"
        "- insert:\n"
        f"    - id: {plugin_id}\n"
        f"      name: '{path}'\n"
    )


def merge_cordis_patch(
    existing: str,
    plugin_path: str | Path,
    *,
    header: str = STOCK_HEADER,
    plugin_id: str = PLUGIN_ID,
    marker: str = MARKER,
    managed_by: str = MANAGED_BY,
) -> str:
    """Return a cordis.patch.yml body with our insert merged in.

    Non-managed entries are kept, including other modules' managed inserts. Empty /
    comments-only bodies get the stock header plus the insert. Bodies that start with
    '#' but still hold sequence entries keep those entries.
    """
    insert_yaml = insert_block(
        plugin_path, plugin_id=plugin_id, marker=marker, managed_by=managed_by
    )
    body = _managed_re(marker).sub("\n", existing or "")
    body = _bare_insert_re(plugin_id).sub("\n", body)
    # Drop an empty-sequence stub so the file is a single sequence of patches.
    body = re.sub(r"(?m)^\s*\[\s*\]\s*$", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    if not body or not _has_sequence_entries(body):
        return header + "\n" + insert_yaml

    return body.rstrip() + "\n\n" + insert_yaml
