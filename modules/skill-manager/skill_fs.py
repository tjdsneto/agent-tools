"""Read-only helpers: list/read files under allowed skill directories.

Tree coverage for fingerprints and equivalence
----------------------------------------------
Included: regular files and symlinks that resolve to files (content of the
target is hashed; the link path itself is not). Relative paths use `/`.

Skipped (never part of the digest):
- directory names in SKIP_DIR_NAMES (`.git`, `node_modules`, `__pycache__`,
  `.venv`, `venv`, `.DS_Store`)
- any directory whose name starts with `.`
- any file whose name starts with `.`
- suffixes in SKIP_SUFFIXES (`.pyc`, `.pyo`, `.so`, `.dylib`)

Not followed as directory trees: symlink directories are not descended
(`os.walk` default). A symlink-to-file that cannot be read (dangling or
permission) is recorded as unreadable and makes the fingerprint insufficient
for equivalence.

Caps: at most MAX_FILES files; truncated trees are insufficient for
equivalence. Incomplete or unreadable trees are evidence against claiming
two skills are equal — never proof that they match.
"""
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

# Documented for callers / tests: what the digest covers.
TREE_COVERAGE = {
    "includes": [
        "regular files",
        "symlinks that resolve to files (hashed by target content)",
    ],
    "skips_dirs": sorted(SKIP_DIR_NAMES) + ["any dir name starting with '.'"],
    "skips_files": ["any file name starting with '.'"]
    + [f"*{s}" for s in sorted(SKIP_SUFFIXES)],
    "symlink_dirs": "not descended",
    "max_files": MAX_FILES,
    "equivalence_requires": "complete readable tree (not truncated, no unreadable files)",
}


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


def _list_tree_contents(root: Path) -> dict:
    """Walk ``root`` without the allowlist. Root must already be a directory."""
    root = root.resolve()
    files: list[dict] = []
    unreadable: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith(".")
        )
        rel_dir = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            if name.startswith(".") or Path(name).suffix in SKIP_SUFFIXES:
                continue
            full = Path(dirpath) / name
            rel = str(rel_dir / name) if str(rel_dir) != "." else name
            rel = rel.replace("\\", "/")
            try:
                if full.is_symlink():
                    if not full.exists():
                        unreadable.append(rel)
                        continue
                    if not full.is_file():
                        # Symlink to a non-file (e.g. dir): not included.
                        continue
                elif not full.is_file():
                    continue
                size = full.stat().st_size
            except OSError:
                unreadable.append(rel)
                continue
            files.append(
                {
                    "path": rel,
                    "size": size,
                    "symlink": full.is_symlink(),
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
                    "unreadable": unreadable,
                }
    return {
        "ok": True,
        "root": str(root),
        "files": files,
        "truncated": False,
        "unreadable": unreadable,
    }


def list_tree(root: Path, *, enforce_allowlist: bool = True) -> dict:
    if enforce_allowlist and not is_allowed_dir(root):
        return {"ok": False, "error": "path not allowed", "root": str(root)}
    try:
        if not root.is_dir():
            return {"ok": False, "error": "not a directory", "root": str(root)}
    except OSError as e:
        return {"ok": False, "error": str(e), "root": str(root)}
    return _list_tree_contents(root)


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


def tree_fingerprint(root: Path, *, enforce_allowlist: bool = True) -> dict | None:
    """Content fingerprint of a skill directory (path + sha256 per file).

    Set ``enforce_allowlist=False`` for fixture trees outside harness roots.
    When the tree is truncated or has unreadable files, ``sufficient`` is
    False — callers must not treat digests as proof of equivalence.
    """
    listed = list_tree(root, enforce_allowlist=enforce_allowlist)
    if not listed.get("ok"):
        return None
    root_p = Path(listed["root"])
    h = hashlib.sha256()
    files_out: list[dict] = []
    unreadable = list(listed.get("unreadable") or [])
    for entry in listed["files"]:
        rel = entry["path"]
        target = root_p / rel
        try:
            data = target.read_bytes()
        except OSError:
            unreadable.append(rel)
            continue
        digest = hashlib.sha256(data).hexdigest()
        h.update(rel.encode())
        h.update(digest.encode())
        files_out.append(
            {
                "path": rel,
                "sha256": digest,
                "size": entry["size"],
                "symlink": bool(entry.get("symlink")),
            }
        )
    truncated = bool(listed.get("truncated"))
    sufficient = not truncated and not unreadable
    reason = None
    if truncated:
        reason = f"truncated at {MAX_FILES} files"
    elif unreadable:
        reason = "unreadable files: " + ", ".join(unreadable[:8])
    return {
        "root": str(root_p),
        "digest": h.hexdigest(),
        "digest16": h.hexdigest()[:16],
        "file_count": len(files_out),
        "truncated": truncated,
        "unreadable": unreadable,
        "sufficient": sufficient,
        "insufficient_reason": reason,
        "files": files_out,
        "coverage": TREE_COVERAGE,
    }


def compare_trees(canonical: dict | None, other: dict | None) -> dict:
    """Diff two fingerprints. Equivalence only when both are sufficient and digests match."""
    if canonical is None or other is None:
        return {
            "equivalent": False,
            "evidence": "insufficient",
            "evidence_reason": "missing fingerprint",
            "missing": [],
            "extra": [],
            "diverging": [],
            "same_digest": False,
        }
    if not canonical.get("sufficient") or not other.get("sufficient"):
        reasons = []
        if not canonical.get("sufficient"):
            reasons.append("canonical: " + (canonical.get("insufficient_reason") or "insufficient"))
        if not other.get("sufficient"):
            reasons.append("other: " + (other.get("insufficient_reason") or "insufficient"))
        # Still report path diffs from whatever files were readable.
        left = {f["path"]: f["sha256"] for f in canonical.get("files") or []}
        right = {f["path"]: f["sha256"] for f in other.get("files") or []}
        missing = sorted(p for p in left if p not in right)
        extra = sorted(p for p in right if p not in left)
        diverging = sorted(p for p in left if p in right and left[p] != right[p])
        return {
            "equivalent": False,
            "evidence": "insufficient",
            "evidence_reason": "; ".join(reasons),
            "missing": missing,
            "extra": extra,
            "diverging": diverging,
            "same_digest": canonical.get("digest") == other.get("digest"),
        }

    left = {f["path"]: f["sha256"] for f in canonical["files"]}
    right = {f["path"]: f["sha256"] for f in other["files"]}
    missing = sorted(p for p in left if p not in right)
    extra = sorted(p for p in right if p not in left)
    diverging = sorted(p for p in left if p in right and left[p] != right[p])
    same = canonical["digest"] == other["digest"]
    return {
        "equivalent": same and not missing and not extra and not diverging,
        "evidence": "sufficient",
        "evidence_reason": None,
        "missing": missing,
        "extra": extra,
        "diverging": diverging,
        "same_digest": same,
    }


def unified_diff(left_root: Path, right_root: Path, rel: str = "SKILL.md") -> dict:
    """Unified diff of the same relative file under two allowed skill dirs."""
    left = read_file(left_root, rel)
    right = read_file(right_root, rel)
    if not left.get("ok"):
        return {"ok": False, "error": f"left: {left.get('error')}"}
    if not right.get("ok"):
        return {"ok": False, "error": f"right: {right.get('error')}"}
    import difflib

    left_lines = (left.get("content") or "").splitlines(keepends=True)
    right_lines = (right.get("content") or "").splitlines(keepends=True)
    diff = "".join(
        difflib.unified_diff(
            left_lines,
            right_lines,
            fromfile=f"{left_root.name}/{rel} (canonical)",
            tofile=f"{right_root.name}/{rel} (destination)",
            n=3,
        )
    )
    return {
        "ok": True,
        "path": rel,
        "left_root": str(Path(left["root"])),
        "right_root": str(Path(right["root"])),
        "identical": not diff,
        "diff": diff or "(sem diferenças neste arquivo)\n",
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
        print(
            "usage: skill_fs.py tree <dir> | file <dir> <rel> | fingerprint <dir> "
            "| diff <left_dir> <right_dir> [rel]",
            file=sys.stderr,
        )
        raise SystemExit(2)
    cmd = sys.argv[1]
    if cmd == "tree":
        print(json.dumps(list_tree(Path(sys.argv[2])), ensure_ascii=False))
    elif cmd == "file":
        print(json.dumps(read_file(Path(sys.argv[2]), sys.argv[3]), ensure_ascii=False))
    elif cmd == "fingerprint":
        print(json.dumps(tree_fingerprint(Path(sys.argv[2])), ensure_ascii=False))
    elif cmd == "diff":
        rel = sys.argv[4] if len(sys.argv) > 4 else "SKILL.md"
        print(json.dumps(unified_diff(Path(sys.argv[2]), Path(sys.argv[3]), rel), ensure_ascii=False))
    else:
        raise SystemExit(2)
