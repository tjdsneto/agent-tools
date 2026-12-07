"""Read-only helpers: list/read files under allowed skill directories."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

HOME = Path.home()
AGENT_TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "skills"

SKIP_DIR_NAMES = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".DS_Store",
}
SKIP_SUFFIXES = {".pyc", ".pyo", ".so", ".dylib"}
MAX_FILE_BYTES = 200_000
MAX_FILES = 400


def allowed_prefixes() -> list[Path]:
    prefixes = [
        AGENT_TOOLS_SKILLS.resolve(),
        (HOME / ".claude" / "skills").resolve(),
        (HOME / ".claude" / "plugins").resolve(),
        (HOME / ".cursor" / "skills").resolve(),
        (HOME / ".codex" / "skills").resolve(),
        (HOME / ".agents" / "skills").resolve(),
        (HOME / ".hermes" / "skills").resolve(),
        (HOME / ".gemini" / "config" / "skills").resolve(),
        (HOME / ".gemini" / "antigravity-cli" / "skills").resolve(),
        (HOME / ".dsh" / "skills").resolve(),
    ]
    return [p for p in prefixes if p.exists()]


def is_allowed_dir(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    if not resolved.is_dir():
        return False
    for prefix in allowed_prefixes():
        try:
            resolved.relative_to(prefix)
            return True
        except ValueError:
            continue
    return False


def list_tree(root: Path) -> dict:
    if not is_allowed_dir(root):
        return {"ok": False, "error": "path not allowed", "root": str(root)}
    root = root.resolve()
    files: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith("."))
        rel_dir = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            if name.startswith(".") or Path(name).suffix in SKIP_SUFFIXES:
                continue
            full = Path(dirpath) / name
            if not full.is_file():
                continue
            rel = str(rel_dir / name) if str(rel_dir) != "." else name
            try:
                size = full.stat().st_size
            except OSError:
                continue
            files.append(
                {
                    "path": rel.replace("\\", "/"),
                    "size": size,
                    "textish": Path(name).suffix.lower()
                    in {
                        "",
                        ".md",
                        ".txt",
                        ".json",
                        ".toml",
                        ".yml",
                        ".yaml",
                        ".ts",
                        ".tsx",
                        ".js",
                        ".jsx",
                        ".py",
                        ".sh",
                        ".css",
                        ".html",
                        ".svg",
                    }
                    or name in {"SKILL.md", "CORE.md"},
                }
            )
            if len(files) >= MAX_FILES:
                return {
                    "ok": True,
                    "root": str(root),
                    "files": files,
                    "truncated": True,
                }
    return {"ok": True, "root": str(root), "files": files, "truncated": False}


def read_file(root: Path, rel: str) -> dict:
    if not is_allowed_dir(root):
        return {"ok": False, "error": "path not allowed"}
    root = root.resolve()
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return {"ok": False, "error": "invalid relative path"}
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return {"ok": False, "error": "path escapes root"}
    if not target.is_file():
        return {"ok": False, "error": "not a file"}
    try:
        size = target.stat().st_size
    except OSError as e:
        return {"ok": False, "error": str(e)}
    if size > MAX_FILE_BYTES:
        return {
            "ok": False,
            "error": f"file too large ({size} bytes; max {MAX_FILE_BYTES})",
            "path": rel,
            "size": size,
        }
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "path": rel, "root": str(root), "size": size, "content": text}


def tree_fingerprint(root: Path) -> dict | None:
    """Content fingerprint of an allowed skill directory (path + sha256 per file)."""
    listed = list_tree(root)
    if not listed.get("ok"):
        return None
    root = Path(listed["root"])
    h = hashlib.sha256()
    files_out: list[dict] = []
    for entry in listed["files"]:
        rel = entry["path"]
        target = root / rel
        try:
            data = target.read_bytes()
        except OSError:
            continue
        digest = hashlib.sha256(data).hexdigest()
        h.update(rel.encode())
        h.update(digest.encode())
        files_out.append({"path": rel, "sha256": digest, "size": entry["size"]})
    return {
        "root": str(root),
        "digest": h.hexdigest(),
        "digest16": h.hexdigest()[:16],
        "file_count": len(files_out),
        "truncated": bool(listed.get("truncated")),
        "files": files_out,
    }


def skill_md_sha(root: Path) -> str | None:
    p = root / "SKILL.md"
    if not p.is_file():
        return None
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) < 3:
        print("usage: skill_fs.py tree <dir> | file <dir> <rel> | fingerprint <dir>", file=sys.stderr)
        raise SystemExit(2)
    cmd = sys.argv[1]
    if cmd == "tree":
        print(json.dumps(list_tree(Path(sys.argv[2])), ensure_ascii=False))
    elif cmd == "file":
        print(json.dumps(read_file(Path(sys.argv[2]), sys.argv[3]), ensure_ascii=False))
    elif cmd == "fingerprint":
        print(json.dumps(tree_fingerprint(Path(sys.argv[2])), ensure_ascii=False))
    else:
        raise SystemExit(2)
