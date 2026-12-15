#!/usr/bin/env python3
"""lib/claude_hooks.py: a module's hooks merge into settings.json without touching other hooks."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lib import claude_hooks  # noqa: E402

TEMPLATE = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
    {"type": "command", "command": "__BIN__ claude", "timeout": 5}]}]}}
OWNED = ["modules/demo/bin/demo", "old-demo-hook"]


def check(cond: bool, msg: str) -> None:
    if not cond:
        print(f"FAIL: {msg}")
        sys.exit(1)


def commands(settings: dict, event: str) -> list[str]:
    groups = [g for g in settings["hooks"].get(event, []) if isinstance(g, dict)]
    return [h.get("command") for g in groups for h in g.get("hooks", [])]


settings = {
    "theme": "dark",
    "hooks": {
        "Stop": [{"hooks": [{"type": "command", "command": "/old/old-demo-hook"}]}],
        "PreToolUse": [
            {"matcher": "Bash", "hooks": [
                {"type": "command", "command": "/a/modules/demo/bin/demo claude"},
                {"type": "command", "command": "/x/audit"},
            ]},
            {"matcher": "Skill", "hooks": [{"type": "command", "command": "/x/demo-helper"}]},
            "not-a-group",
        ],
        "Notification": [],
    },
}
bin_path = "/path with space/modules/demo/bin/demo"
once = claude_hooks.merge(settings, TEMPLATE, bin_path, OWNED)
twice = claude_hooks.merge(once, TEMPLATE, bin_path, OWNED)
check(once == twice, "a second merge changed the settings")
check(once["theme"] == "dark", "other key lost")
check("Stop" not in once["hooks"], "an event emptied by the merge was kept")
check(once["hooks"]["Notification"] == [], "an event that was already empty was dropped")
pre = commands(once, "PreToolUse")
check("/x/audit" in pre and "/x/demo-helper" in pre, f"foreign hooks lost: {pre}")
check("not-a-group" in once["hooks"]["PreToolUse"], "a non-group entry was dropped")
check("/a/modules/demo/bin/demo claude" not in pre, "the old owned command survived")
check(pre.count("'/path with space/modules/demo/bin/demo' claude") == 1, f"quoted bin not wired once: {pre}")
check(list(once["hooks"]) == ["PreToolUse", "Notification"], f"event order changed: {list(once['hooks'])}")

# The CLI writes in place and creates a missing settings.json.
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / "t.json").write_text(json.dumps(TEMPLATE))
    target = tmp / "home" / ".claude" / "settings.json"
    run = [sys.executable, str(ROOT / "lib" / "claude_hooks.py"), "merge", str(target), str(tmp / "t.json"),
           "/m/modules/demo/bin/demo", "--owned", OWNED[0]]
    check(subprocess.run(run).returncode == 0, "CLI merge failed on a missing file")
    check(commands(json.loads(target.read_text()), "PreToolUse") == ["/m/modules/demo/bin/demo claude"], "CLI result")
    check(subprocess.run(run[:-2], capture_output=True).returncode == 2, "CLI accepted no --owned")

print("OK test_claude_hooks")
