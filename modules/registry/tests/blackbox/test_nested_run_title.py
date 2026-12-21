"""E-2: a nested session inside an Ana run does not take the run's board title."""
import json
import stat
import subprocess
import sys
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "registry-hook"


def _write_run_meta(
    run_dir: Path,
    *,
    engine: str,
    agent: str = "worker",
    items=None,
    session_id: str = "S",
    pid: int | None = None,
):
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "engine": engine,
        "agent": agent,
        "items": items if items is not None else ["0001"],
        "sessionId": session_id,
    }
    if pid is not None:
        meta["pid"] = pid
    (run_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def _title(box, session_id: str) -> str | None:
    active = box.agt_json("registry", "list", "--json")["active"]
    row = next(s for s in active if s["session_id"] == session_id)
    return row.get("title")


def test_nested_session_does_not_take_run_board_title(box):
    """E-2 (covers R-1, R-2, R-3, R-4)."""
    ws = str(box.root)
    run_title = "worker · 0001"
    cursor_run = box.root / "run-cursor"
    claude_run = box.root / "run-claude"
    _write_run_meta(cursor_run, engine="cursor")
    _write_run_meta(claude_run, engine="claude")

    base = {
        **box.env,
        "AGENT_REGISTRY_TITLE": run_title,
        "ANA_SESSION_ID": "S",
    }

    # (a) nested Claude inside a Cursor run: not the run's board title
    nested_id = "nested-claude-a"
    r_a = box.hook(
        "claude", "ensure",
        {"session_id": nested_id, "cwd": ws, "session_title": "Nested payload title"},
        env={**base, "ANA_RUN_DIR": str(cursor_run)},
    )
    assert r_a.returncode == 0, r_a.stderr
    assert _title(box, nested_id) != run_title
    assert _title(box, nested_id) == "Nested payload title"

    # (b) Cursor run's own chat keeps the board title
    cursor_id = "cursor-own-chat"
    r_b = box.hook(
        "cursor", "ensure",
        {
            "conversation_id": cursor_id,
            "workspace_roots": [ws],
            "hook_event_name": "sessionStart",
        },
        env={**base, "ANA_RUN_DIR": str(cursor_run)},
    )
    assert r_b.returncode == 0, r_b.stderr
    assert _title(box, cursor_id) == run_title

    # (c) Claude run's own session id S keeps the board title
    r_c = box.hook(
        "claude", "ensure",
        {"session_id": "S", "cwd": ws, "session_title": "Generated claude title"},
        env={**base, "ANA_RUN_DIR": str(claude_run)},
    )
    assert r_c.returncode == 0, r_c.stderr
    assert _title(box, "S") == run_title

    # (d) helper-set title inside a run still wins
    helper_id = "nested-claude-helper"
    r_d = box.hook(
        "claude", "ensure",
        {"session_id": helper_id, "cwd": ws, "session_title": "Should not win"},
        env={
            **base,
            "ANA_RUN_DIR": str(cursor_run),
            "AGENT_REGISTRY_TITLE": "Extracting learnings",
        },
    )
    assert r_d.returncode == 0, r_d.stderr
    assert _title(box, helper_id) == "Extracting learnings"

    # (e) case (a) with no ANA_RUN_DIR: env title still wins, as now
    no_run_id = "nested-claude-e"
    r_e = box.hook(
        "claude", "ensure",
        {"session_id": no_run_id, "cwd": ws, "session_title": "Nested payload title"},
        env={**base},
    )
    assert r_e.returncode == 0, r_e.stderr
    assert _title(box, no_run_id) == run_title


def _write_exec(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _payload_for(host: str, session_id: str, cwd: str, title: str) -> dict:
    if host == "cursor":
        return {
            "conversation_id": session_id,
            "workspace_roots": [cwd],
            "hook_event_name": "sessionStart",
            "title": title,
        }
    if host == "agy":
        return {
            "conversationId": session_id,
            "workspacePaths": [cwd],
            "title": title,
        }
    return {"session_id": session_id, "cwd": cwd, "session_title": title, "title": title}


def _run_hook_in_engine_tree(
    box,
    *,
    host: str,
    engine_name: str,
    session_id: str,
    title: str,
    env: dict,
    run_dir: Path,
    engine: str,
    nested: bool,
    node_dsh: bool = False,
    ana_session_id: str = "S",
):
    """Run the hook under a fake Ana wrapper, optionally with a nested engine child."""
    ws = str(box.root)
    tree = box.root / f"tree-{host}-{session_id}"
    tree.mkdir(parents=True, exist_ok=True)
    payload_path = tree / "payload.json"
    payload_path.write_text(json.dumps(_payload_for(host, session_id, ws, title)), encoding="utf-8")
    pidfile = tree / "wrapper.pid"
    ready = tree / "ready"
    hook_env = {
        **env,
        "HOOK": str(HOOK),
        "HOST": host,
        "PAYLOAD": str(payload_path),
    }

    def engine_body(next_bin: Path | None) -> str:
        if next_bin is None:
            return '"$HOOK" "$HOST" ensure < "$PAYLOAD"\n'
        if node_dsh:
            return f'node "{next_bin}"\n'
        return f'"{next_bin}"\n'

    hook_js = (
        "const {spawnSync} = require('child_process');\n"
        "const fs = require('fs');\n"
        "const payload = fs.readFileSync(process.env.PAYLOAD);\n"
        "const r = spawnSync(process.env.HOOK, [process.env.HOST, 'ensure'], {\n"
        "  input: payload, env: process.env, stdio: ['pipe', 'inherit', 'inherit'],\n"
        "});\n"
        "process.exit(r.status === null ? 1 : r.status);\n"
    )
    if node_dsh:
        own_bin = tree / "own" / "dsh"
        own_bin.parent.mkdir(parents=True, exist_ok=True)
        if nested:
            nested_bin = tree / "nested" / "dsh"
            nested_bin.parent.mkdir(parents=True, exist_ok=True)
            nested_bin.write_text(hook_js, encoding="utf-8")
            own_bin.write_text(
                "const {spawnSync} = require('child_process');\n"
                f"const r = spawnSync('node', [{json.dumps(str(nested_bin))}], {{\n"
                "  env: process.env, stdio: 'inherit',\n"
                "});\n"
                "process.exit(r.status === null ? 1 : r.status);\n",
                encoding="utf-8",
            )
        else:
            own_bin.write_text(hook_js, encoding="utf-8")
        launch = f'node "{own_bin}"\n'
    else:
        if nested:
            nested_bin = _write_exec(tree / "nested" / engine_name, engine_body(None))
            own_bin = _write_exec(tree / "own" / engine_name, engine_body(nested_bin))
        else:
            own_bin = _write_exec(tree / "own" / engine_name, engine_body(None))
        launch = f'"{own_bin}"\n'

    wrapper = subprocess.Popen(
        [
            "/bin/sh",
            "-c",
            f'echo $$ > "{pidfile}"; while [ ! -f "{ready}" ]; do sleep 0.02; done; {launch}',
        ],
        env=hook_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5
    while not pidfile.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert pidfile.exists(), "wrapper did not write its pid"
    run_pid = int(pidfile.read_text(encoding="utf-8").strip())
    _write_run_meta(run_dir, engine=engine, session_id=ana_session_id, pid=run_pid)
    ready.write_text("go", encoding="utf-8")
    try:
        stdout, stderr = wrapper.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        wrapper.kill()
        stdout, stderr = wrapper.communicate()
        raise AssertionError(f"hook tree timed out: {stderr}")
    assert wrapper.returncode == 0, stderr or stdout
    return run_pid


def _active_row(box, session_id: str) -> dict:
    active = box.agt_json("registry", "list", "--json")["active"]
    return next(s for s in active if s["session_id"] == session_id)


def test_same_engine_nested_session_does_not_take_run_board_title(box):
    """R-1 / R-2: nested Codex, dsh, and agy of the same engine keep their own title."""
    run_title = "worker · 0001"
    base = {
        **box.env,
        "AGENT_REGISTRY_TITLE": run_title,
        "ANA_SESSION_ID": "S",
    }

    cases = (
        ("codex", "codex", "codex", False),
        ("dsh", "dsh", "dsh", True),
        ("agy", "agy", "agy", False),
        ("cursor", "agent", "cursor", False),
    )
    for host, engine_name, engine, node_dsh in cases:
        own_id = f"own-{host}"
        nested_id = f"nested-{host}"
        own_run = box.root / f"run-own-{host}"
        nested_run = box.root / f"run-nested-{host}"
        own_env = {**base, "ANA_RUN_DIR": str(own_run)}
        nested_env = {**base, "ANA_RUN_DIR": str(nested_run)}

        _run_hook_in_engine_tree(
            box,
            host=host,
            engine_name=engine_name,
            session_id=own_id,
            title=f"Own {host} payload",
            env=own_env,
            run_dir=own_run,
            engine=engine,
            nested=False,
            node_dsh=node_dsh,
        )
        if host == "agy":
            own_row = _active_row(box, "S")
            assert own_row["title"] == run_title
            assert own_row.get("conversation_id") == own_id
        else:
            assert _title(box, own_id) == run_title

        _run_hook_in_engine_tree(
            box,
            host=host,
            engine_name=engine_name,
            session_id=nested_id,
            title=f"Nested {host} payload",
            env=nested_env,
            run_dir=nested_run,
            engine=engine,
            nested=True,
            node_dsh=node_dsh,
        )
        if host == "agy":
            nested_row = _active_row(box, nested_id)
            assert nested_row["title"] != run_title
            assert nested_row["title"] == f"Nested {host} payload"
            assert nested_row.get("conversation_id") in (None, nested_id)
        else:
            nested_title = _title(box, nested_id)
            assert nested_title != run_title
            assert nested_title == f"Nested {host} payload"

        helper_id = f"helper-{host}"
        helper_run = box.root / f"run-helper-{host}"
        _run_hook_in_engine_tree(
            box,
            host=host,
            engine_name=engine_name,
            session_id=helper_id,
            title="Should not win",
            env={**base, "ANA_RUN_DIR": str(helper_run), "AGENT_REGISTRY_TITLE": "Extracting learnings"},
            run_dir=helper_run,
            engine=engine,
            nested=True,
            node_dsh=node_dsh,
        )
        helper_sid = helper_id
        if host == "agy":
            helper_sid = helper_id
        assert _title(box, helper_sid) == "Extracting learnings"


def _hook_without_engine_ancestor(box, host, event, payload, env, timeout=30):
    """Run the hook reparented to launchd, so it has no cursor-agent ancestor."""
    tree = box.root / f"detach-{payload.get('conversation_id') or payload.get('session_id')}"
    tree.mkdir(parents=True, exist_ok=True)
    payload_path = tree / "payload.json"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    out_path = tree / "stdout"
    err_path = tree / "stderr"
    code_path = tree / "code"
    pid_path = tree / "pid"
    ancestors_path = tree / "ancestors"
    launcher = r"""
import os, subprocess, sys
from pathlib import Path
hook, host, event, payload, out, err, code, pidfile, ancestors = sys.argv[1:]
if os.fork() > 0:
    sys.exit(0)
os.setsid()
if os.fork() > 0:
    os._exit(0)
Path(pidfile).write_text(str(os.getpid()), encoding="utf-8")
lines = []
pid = os.getpid()
seen = set()
while pid and pid not in seen:
    seen.add(pid)
    try:
        line = subprocess.check_output(
            ["ps", "-ww", "-p", str(pid), "-o", "ppid=,command="],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        break
    if not line:
        break
    parts = line.split(None, 1)
    lines.append(parts[1] if len(parts) > 1 else "")
    try:
        pid = int(parts[0])
    except ValueError:
        break
Path(ancestors).write_text("\n".join(lines), encoding="utf-8")
with open(payload, encoding="utf-8") as inf, open(out, "w", encoding="utf-8") as outf, open(err, "w", encoding="utf-8") as errf:
    result = subprocess.run([hook, host, event], stdin=inf, stdout=outf, stderr=errf, env=os.environ)
Path(code).write_text(str(result.returncode), encoding="utf-8")
"""
    subprocess.run(
        [
            sys.executable, "-c", launcher,
            str(HOOK), host, event, str(payload_path),
            str(out_path), str(err_path), str(code_path), str(pid_path), str(ancestors_path),
        ],
        env=env,
        check=True,
        timeout=timeout,
    )
    deadline = time.monotonic() + timeout
    while not code_path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert code_path.exists(), "detached hook did not finish"
    ancestors = ancestors_path.read_text(encoding="utf-8") if ancestors_path.exists() else ""
    names = {Path(line.split()[0]).name for line in ancestors.splitlines() if line.split()}
    assert "agent" not in names and "cursor-agent" not in names, ancestors
    return subprocess.CompletedProcess(
        [str(HOOK), host, event],
        int(code_path.read_text(encoding="utf-8").strip()),
        stdout=out_path.read_text(encoding="utf-8") if out_path.exists() else "",
        stderr=err_path.read_text(encoding="utf-8") if err_path.exists() else "",
    )


def test_cursor_ide_hook_with_run_pid_does_not_take_run_board_title(box):
    """E-3 (0171): a Cursor IDE hook with a live run pid keeps its own title."""
    ws = str(box.root)
    run_title = "worker · 0001"
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        cursor_run = box.root / "run-cursor-ide"
        _write_run_meta(cursor_run, engine="cursor", pid=sleeper.pid)
        ide_id = "cursor-ide-fork"
        result = _hook_without_engine_ancestor(
            box,
            "cursor",
            "ensure",
            {
                "conversation_id": ide_id,
                "workspace_roots": [ws],
                "hook_event_name": "sessionStart",
                "title": "New chat",
            },
            env={
                **box.env,
                "AGENT_REGISTRY_TITLE": run_title,
                "ANA_SESSION_ID": "S",
                "ANA_RUN_DIR": str(cursor_run),
                "ANA_RUN_PID": str(sleeper.pid),
            },
        )
        assert result.returncode == 0, result.stderr
        title = _title(box, ide_id)
        assert title != run_title

        helper_id = "cursor-ide-helper"
        helper = _hook_without_engine_ancestor(
            box,
            "cursor",
            "ensure",
            {
                "conversation_id": helper_id,
                "workspace_roots": [ws],
                "hook_event_name": "sessionStart",
                "title": "Should not win",
            },
            env={
                **box.env,
                "AGENT_REGISTRY_TITLE": "Extracting learnings",
                "ANA_SESSION_ID": "S",
                "ANA_RUN_DIR": str(cursor_run),
                "ANA_RUN_PID": str(sleeper.pid),
            },
        )
        assert helper.returncode == 0, helper.stderr
        assert _title(box, helper_id) == "Extracting learnings"
    finally:
        sleeper.kill()
        sleeper.wait()


def test_nested_claude_in_claude_run_still_splits_by_session_id(box):
    """Claude nested inside a Claude run keeps the payload title."""
    ws = str(box.root)
    run_title = "worker · 0001"
    claude_run = box.root / "run-claude-nested"
    _write_run_meta(claude_run, engine="claude")
    nested_id = "nested-claude-same-engine"
    result = box.hook(
        "claude",
        "ensure",
        {"session_id": nested_id, "cwd": ws, "session_title": "Nested claude payload"},
        env={
            **box.env,
            "AGENT_REGISTRY_TITLE": run_title,
            "ANA_SESSION_ID": "S",
            "ANA_RUN_DIR": str(claude_run),
        },
    )
    assert result.returncode == 0, result.stderr
    assert _title(box, nested_id) == "Nested claude payload"
