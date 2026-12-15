#!/usr/bin/env python3
"""Render current.json -> readable markdown tree. Deterministic; no Chrome I/O."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _bookmarks as b
import _home

def render(node, depth, lines):
    for c in node.get("children", []):
        indent = "  " * depth
        if c.get("type") == "url":
            lines.append(f"{indent}- [{c['name']}]({c['url']})")
        elif c.get("type") == "folder":
            lines.append(f"{indent}- **{c['name']}/**")
            render(c, depth + 1, lines)

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else str(_home.data_dir() / "current.json")
    dst = sys.argv[2] if len(sys.argv) > 2 else str(_home.data_dir() / "current.md")
    data = b.load(src)
    lines = []
    for root in b.ROOTS:
        r = data.get("roots", {}).get(root)
        if not r or not r.get("children"):
            continue
        lines.append(f"## {r.get('name', root)}")
        render(r, 0, lines)
        lines.append("")
    pathlib.Path(dst).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"view: wrote {dst}")

if __name__ == "__main__":
    main()
