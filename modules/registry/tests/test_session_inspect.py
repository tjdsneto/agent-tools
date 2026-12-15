import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agent_registry import ops, session_inspect as si
from agent_registry.dashboard import make_server

PRICES = {
    "as_of": "test",
    "models": {
        "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "fast_multiplier": 2.0},
        "claude-haiku-5-5": {
            "input": 0.1,
            "output": 0.5,
            "cache_read": 0.01,
            "long_context": {"above_tokens": 100000, "input": 0.5, "output": 2.5, "cache_read": 0.05},
        },
    },
}
SID = "11111111-2222-3333-4444-555555555555"
CODEX_SID = "01a2aaaa-bbbb-7ccc-8ddd-eeeeeeeeeeee"

FRONTMATTER_SKILL = "<EXTREMELY_IMPORTANT>\n**Below is the full content of your 'superpowers:using-superpowers' skill**\n\n---\nname: using-superpowers\ndescription: x\n---\n"


def _write(path: Path, events: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


def _assistant(mid: str, content: list, usage: dict | None, model: str = "claude-opus-5-5", ts: str = "2026-12-15T10:00:01Z") -> dict:
    message = {"id": mid, "model": model, "role": "assistant", "content": content}
    if usage is not None:
        message["usage"] = usage
    return {"type": "assistant", "timestamp": ts, "message": message}


def _usage(inp=10, out=100, read=1000, write=0, write_1h=0):
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write,
        "cache_creation": {"ephemeral_1h_input_tokens": write_1h, "ephemeral_5m_input_tokens": write - write_1h},
    }


def claude_events() -> list[dict]:
    return [
        {"type": "attachment", "timestamp": "2026-12-15T10:00:00Z", "cwd": "/work/repo", "attachment": {"type": "skill_listing", "names": ["caveman:caveman", "conversation", "tn:code", "superpowers:brainstorming", "karen", "session-review", "unused-skill"]}},
        {"type": "attachment", "timestamp": "2026-12-15T10:00:00Z", "attachment": {"type": "hook_success", "hookName": "SessionStart:startup", "hookEvent": "SessionStart", "content": "CAVEMAN MODE ACTIVE\n\n# caveman\n\nRespond terse."}},
        {"type": "attachment", "timestamp": "2026-12-15T10:00:00Z", "attachment": {"type": "hook_additional_context", "hookName": "SessionStart", "hookEvent": "SessionStart", "content": [FRONTMATTER_SKILL, "# Conversation (core)\n\nHow you talk."]}},
        {"type": "user", "timestamp": "2026-12-15T10:00:01Z", "promptId": "p1", "message": {"role": "user", "content": "inspect the board"}},
        # One message streamed as two lines: the usage must count once.
        _assistant("msg_1", [{"type": "text", "text": "Looking."}], _usage(write=2000, write_1h=2000)),
        _assistant("msg_1", [{"type": "tool_use", "id": "tu_1", "name": "Skill", "input": {"skill": "superpowers:brainstorming"}}], _usage(write=2000, write_1h=2000)),
        {"type": "user", "timestamp": "2026-12-15T10:00:02Z", "isMeta": True, "sourceToolUseID": "tu_1", "invokedSkill": {"name": "superpowers:brainstorming", "path": "plugin:superpowers:brainstorming"}, "message": {"role": "user", "content": [{"type": "text", "text": "Base directory for this skill: x"}]}},
        {"type": "user", "timestamp": "2026-12-15T10:00:02Z", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "Launching skill"}]}},
        _assistant("msg_2", [{"type": "tool_use", "id": "tu_2", "name": "Bash", "input": {"command": "sed -n 1,80p skills/session-review/SKILL.md"}}], _usage()),
        _assistant("msg_2", [{"type": "tool_use", "id": "tu_3", "name": "Bash", "input": {"command": "false"}}], _usage()),
        {"type": "user", "timestamp": "2026-12-15T10:00:03Z", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu_2", "content": "x" * 500},
            {"type": "tool_result", "tool_use_id": "tu_3", "content": "Exit code 1", "is_error": True},
        ]}},
        {"type": "user", "timestamp": "2026-12-15T10:00:04Z", "message": {"role": "user", "content": "[Request interrupted by user]"}},
        {"type": "attachment", "timestamp": "2026-12-15T10:00:05Z", "attachment": {"type": "queued_command", "prompt": "also show cost", "humanTurn": True}},
        _assistant("msg_3", [{"type": "text", "text": "ok"}], _usage(inp=5, out=50, read=0), model="claude-unknown-9"),
        {"type": "user", "timestamp": "2026-12-15T10:00:06Z", "promptId": "p2", "message": {"role": "user", "content": "<command-message>karen</command-message>\n<command-name>/karen</command-name>\n<command-args>plan</command-args>"}},
        {"type": "user", "timestamp": "2026-12-15T10:00:06Z", "isMeta": True, "invokedSkill": {"name": "karen", "path": "userSettings:karen"}, "message": {"role": "user", "content": [{"type": "text", "text": "Base directory for this skill: karen"}]}},
        _assistant("msg_4", [{"type": "tool_use", "id": "tu_4", "name": "Read", "input": {"file_path": "/Users/x/.claude/skills/tn-code/SKILL.md"}}], _usage(out=10, read=0), ts="2026-12-15T10:00:07Z"),
        _assistant("synthetic", [{"type": "text", "text": "No response requested."}], _usage(), model="<synthetic>"),
    ]


@pytest.fixture
def claude_result(tmp_path):
    root = tmp_path / "claude"
    _write(root / "-work-repo" / f"{SID}.jsonl", claude_events())
    return si.inspect_session(SID, "claude", claude_root=root, prices=PRICES)


def test_claude_skill_arrivals(claude_result):
    loads = [(l["name"], l["how"], l["turn"]) for l in claude_result["skills"]["loaded"]]
    assert ("caveman:caveman", "hook", 0) in loads
    assert ("superpowers:using-superpowers", "hook", 0) in loads
    assert ("conversation", "hook", 0) in loads
    assert ("superpowers:brainstorming", "model", 1) in loads
    assert ("session-review", "file_read", 1) in loads
    assert ("karen", "slash", 3) in loads
    assert ("tn-code", "file_read", 3) in loads
    # The Skill call and its expanded text are one load, and the frontmatter name is the same skill.
    assert sum(1 for name, _, _ in loads if name == "superpowers:brainstorming") == 1
    assert not any(name == "using-superpowers" for name, _, _ in loads)


def test_claude_available_not_loaded(claude_result):
    skills = claude_result["skills"]
    assert "unused-skill" in skills["available_not_loaded"]
    assert "tn:code" in skills["available_not_loaded"]
    assert "conversation" not in skills["available_not_loaded"]
    assert len(skills["available"]) == 7


def test_claude_turns_and_tools(claude_result):
    turns = claude_result["turns"]
    assert [(t["turn"], t["kind"]) for t in turns] == [(1, "prompt"), (2, "queued"), (3, "slash")]
    assert turns[0]["prompt"] == "inspect the board"
    assert turns[2]["prompt"] == "/karen plan"
    assert claude_result["tools"]["counts"] == {"Bash": 2, "Read": 1, "Skill": 1}
    assert claude_result["tools"]["errors"] == 1
    calls = {c["detail"]: c for step in turns[0]["steps"] for c in step["tools"]}
    assert calls["false"]["error"] is True
    assert calls["sed -n 1,80p skills/session-review/SKILL.md"]["result_chars"] == 500
    assert claude_result["tools"]["largest_results"][0]["result_chars"] == 500
    assert claude_result["cwd"] == "/work/repo"


def test_claude_usage_counts_each_message_once(claude_result):
    first = claude_result["turns"][0]
    assert len(first["steps"]) == 2
    assert first["tokens"] == {"input": 20, "output": 200, "cache_read": 2000, "cache_write": 2000}
    # msg_1: 10*4 + 100*20 + 1000*0.2 + 2000 one-hour writes at 2x input; msg_2 has no writes.
    msg_1 = (10 * 4 + 100 * 20 + 1000 * 0.2 + 2000 * 4 * 2) / 1e6
    msg_2 = (10 * 4 + 100 * 20 + 1000 * 0.2) / 1e6
    assert first["cost_usd"] == pytest.approx(msg_1 + msg_2)


def test_claude_unpriced_model_keeps_tokens_and_has_no_cost(claude_result):
    queued = claude_result["turns"][1]
    assert queued["steps"][0]["cost_usd"] is None
    assert queued["tokens"]["output"] == 50
    assert queued["cost_complete"] is False
    totals = claude_result["totals"]
    assert totals["cost_complete"] is False
    assert totals["unpriced_models"] == ["claude-unknown-9"]
    assert totals["by_model"]["claude-unknown-9"]["cost_usd"] is None
    assert totals["cost_usd"] is not None
    assert "<synthetic>" not in totals["by_model"]


def test_step_cost_tiers_and_speed():
    tokens = {"input": 150_000, "output": 1000, "cache_read": 0, "cache_write": 0}
    assert si.step_cost("claude-haiku-5-5", tokens, PRICES) == pytest.approx((150_000 * 0.5 + 1000 * 2.5) / 1e6)
    small = {"input": 1000, "output": 1000, "cache_read": 0, "cache_write": 0}
    assert si.step_cost("claude-haiku-5-5", small, PRICES) == pytest.approx((1000 * 0.1 + 1000 * 0.5) / 1e6)
    assert si.step_cost("claude-opus-5-5", small, PRICES, speed="fast") == pytest.approx(2 * (1000 * 4 + 1000 * 20) / 1e6)
    assert si.step_cost("claude-haiku-5-5", small, PRICES, speed="fast") is None
    assert si.step_cost("claude-opus-5-5-20260401", small, PRICES) is not None
    assert si.step_cost("gpt-6", small, PRICES) is None


def test_shipped_prices_parse():
    prices = si.load_prices()
    assert prices["models"]["claude-opus-5-5"]["input"] == 4.0


def codex_events() -> list[dict]:
    skills = (
        "<skills_instructions>\n### Available skills\n"
        "- imagegen: Generate images (file: r2/imagegen/SKILL.md)\n"
        "- agent-registry:agent-registry: Presence (file: r3/agent-registry/0.1.0/skills/agent-registry/SKILL.md)\n"
        "- tn:code: Code (file: r4/tn/skills/code/SKILL.md)\n"
    )
    return [
        {"type": "session_meta", "timestamp": "2026-12-15T11:00:00Z", "payload": {"id": CODEX_SID, "cwd": "/work/app"}},
        {"type": "turn_context", "timestamp": "2026-12-15T11:00:00Z", "payload": {"model": "gpt-6-astra"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:00Z", "payload": {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": skills}]}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:00Z", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "# AGENTS.md instructions\n..."}]}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:01Z", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "# Files mentioned by the user:\n\n## a.md: /a.md\n\n## My request:\nbuild the app\n"}]}},
        {"type": "event_msg", "timestamp": "2026-12-15T11:00:01Z", "payload": {"type": "user_message", "message": "build the app"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:02Z", "payload": {"type": "function_call", "name": "exec_command", "call_id": "c1", "arguments": json.dumps({"cmd": "cat /Users/x/.codex/skills/tn/skills/code/SKILL.md"})}},
        {"type": "token_usage_record", "timestamp": "2026-12-15T11:00:02Z", "payload": {"usage": {"input_tokens": 3000, "cached_input_tokens": 2000, "cache_write_input_tokens": 0, "output_tokens": 40}}},
        {"type": "event_msg", "timestamp": "2026-12-15T11:00:02Z", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 3000, "cached_input_tokens": 2000, "output_tokens": 40}}}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:03Z", "payload": {"type": "function_call_output", "call_id": "c1", "output": "skill text"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:04Z", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c2", "input": "npm test"}},
        {"type": "token_usage_record", "timestamp": "2026-12-15T11:00:04Z", "payload": {"usage": {"input_tokens": 3500, "cached_input_tokens": 3000, "output_tokens": 20}}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:05Z", "payload": {"type": "custom_tool_call_output", "call_id": "c2", "output": [{"type": "input_text", "text": "Process exited with code 1"}]}},
        {"type": "token_usage_record", "timestamp": "2026-12-15T11:00:06Z", "payload": {"usage": {"input_tokens": 3600, "cached_input_tokens": 3500, "output_tokens": 30}}},
        # The exec tool reports a failed command as exit_code inside its JSON output text.
        {"type": "response_item", "timestamp": "2026-12-15T11:00:07Z", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c3", "input": "text(await tools.exec_command({cmd: 'npm run build'}))"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:08Z", "payload": {"type": "custom_tool_call_output", "call_id": "c3", "output": [{"type": "input_text", "text": "Script completed\nOutput:\n"}, {"type": "input_text", "text": '{"chunk_id":"a1","exit_code":2,"output":"tsc failed"}'}]}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:09Z", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c4", "input": "text(await tools.exec_command({cmd: 'ls'}))"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:10Z", "payload": {"type": "custom_tool_call_output", "call_id": "c4", "output": [{"type": "input_text", "text": '{"chunk_id":"a2","exit_code":0,"output":"ok"}'}]}},
    ]


@pytest.fixture
def codex_result(tmp_path):
    root = tmp_path / "codex"
    _write(root / "2026" / "12" / "15" / f"rollout-2026-12-15T11-00-00-{CODEX_SID}.jsonl", codex_events())
    return si.inspect_session(CODEX_SID, "codex", codex_root=root, prices=PRICES)


def test_codex_turns_steps_and_tokens(codex_result):
    assert codex_result["turn_count"] == 1
    turn = codex_result["turns"][0]
    assert turn["prompt"] == "build the app"
    assert len(turn["steps"]) == 4
    assert [len(s["tools"]) for s in turn["steps"]] == [1, 1, 0, 2]
    # Cached input is part of Codex's input_tokens; it is split out, and token_count is not added again.
    assert turn["steps"][0]["tokens"] == {"input": 1000, "output": 40, "cache_read": 2000, "cache_write": 0}
    assert codex_result["totals"]["tokens"]["output"] == 90
    assert codex_result["models"] == ["gpt-6-astra"]
    assert codex_result["cwd"] == "/work/app"


def test_codex_skills_and_errors(codex_result):
    skills = codex_result["skills"]
    assert [(l["name"], l["how"]) for l in skills["loaded"]] == [("tn:code", "file_read")]
    assert skills["available"] == ["imagegen", "agent-registry:agent-registry", "tn:code"]
    assert skills["available_not_loaded"] == ["imagegen", "agent-registry:agent-registry"]
    assert codex_result["tools"]["counts"] == {"exec": 3, "exec_command": 1}
    errors = [c["detail"] for s in codex_result["turns"][0]["steps"] for c in s["tools"] if c["error"]]
    assert errors == ["npm test", "text(await tools.exec_command({cmd: 'npm run build'}))"]


def test_codex_unpriced_model_has_no_cost(codex_result):
    assert codex_result["totals"]["cost_usd"] is None
    assert codex_result["totals"]["unpriced_models"] == ["gpt-6-astra"]


def test_unsupported_harness_and_missing_transcript(tmp_path):
    result = si.inspect_session("abc", "cursor", claude_root=tmp_path, codex_root=tmp_path, prices=PRICES)
    assert result["supported"] is False
    assert "cursor" in result["reason"]
    missing = si.inspect_session("abc", "claude", claude_root=tmp_path, prices=PRICES)
    assert missing["supported"] is False
    assert "No transcript" in missing["reason"]


def test_http_inspect_routes(tmp_registry, tmp_path, monkeypatch):
    ops.register(agent_type="cursor", session_id="cur-1", directory="/Users/x/projects/lindris")
    root = tmp_path / "claude"
    _write(root / "-work-repo" / f"{SID}.jsonl", claude_events())
    real = si.inspect_session
    monkeypatch.setattr(si, "inspect_session", lambda sid, agent=None: real(sid, agent, claude_root=root, codex_root=tmp_path, prices=PRICES))
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        page = urllib.request.urlopen(f"{base}/inspect?session={SID}").read().decode()
        assert "/api/inspect?session=" in page
        body = json.loads(urllib.request.urlopen(f"{base}/api/inspect?session={SID}&agent=claude").read())
        assert body["supported"] is True
        assert body["turn_count"] == 3
        # A registry row supplies the harness when the link does not.
        cursor = json.loads(urllib.request.urlopen(f"{base}/api/inspect?session=cur-1").read())
        assert cursor["supported"] is False
        assert cursor["origin"]["agent_type"] == "cursor"
        try:
            urllib.request.urlopen(f"{base}/api/inspect?session=a/b")
            raise AssertionError("expected 400")
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        httpd.shutdown()


def test_board_rows_link_to_inspect():
    html = (Path(__file__).resolve().parents[1] / "src" / "agent_registry" / "static" / "dashboard.html").read_text(encoding="utf-8")
    assert "function inspectBtn(sess)" in html
    assert "/inspect?session=" in html
    assert "inspectBtn(sess) +" in html


LISTING = (
    "- tn:code: Use when coding.\n"
    "- karen\n"
    "- superpowers:brainstorming: You MUST use this before creative work.\n"
    "- hotline:dial (hotline:hotline-dial): Call another\n"
    "  workspace.\n"
)
HOOK_TEXT = (
    "**Below is the full content of your 'superpowers:using-superpowers' skill**\n"
    "---\nname: using-superpowers\ndescription: Use when starting any conversation\n---\n"
    '"Let\'s build X" → superpowers:brainstorming first.\n'
    "# Conversation (core)\n\nHow you talk."
)


def detail_events(tmp_path: Path) -> list[dict]:
    karen_dir = tmp_path / "skills" / "karen"
    karen_dir.mkdir(parents=True)
    (karen_dir / "SKILL.md").write_text("---\nname: karen\ndescription: >-\n  Run Karen's day:\n  start, plan.\n---\n# Karen\n", encoding="utf-8")
    names = ["tn:code", "karen", "superpowers:brainstorming", "hotline:dial", "superpowers:using-superpowers", "conversation"]
    return [
        {"type": "attachment", "timestamp": "2026-12-15T10:00:00Z", "cwd": str(tmp_path), "attachment": {"type": "skill_listing", "names": names, "content": LISTING}},
        {"type": "attachment", "timestamp": "2026-12-15T10:00:00Z", "attachment": {"type": "hook_additional_context", "hookName": "SessionStart", "hookEvent": "SessionStart", "content": [HOOK_TEXT]}},
        {"type": "user", "timestamp": "2026-12-15T10:00:01Z", "promptId": "p1", "message": {"role": "user", "content": "plan the page"}},
        _assistant("msg_1", [{"type": "thinking", "thinking": ""}], _usage()),
        _assistant("msg_1", [{"type": "text", "text": "Loading brainstorming."}], _usage()),
        _assistant("msg_1", [{"type": "tool_use", "id": "tu_1", "name": "Skill", "input": {"skill": "superpowers:brainstorming", "args": "page design"}}], _usage()),
        {"type": "user", "timestamp": "2026-12-15T10:00:02Z", "isMeta": True, "sourceToolUseID": "tu_1", "invokedSkill": {"name": "superpowers:brainstorming", "path": "plugin:superpowers:brainstorming"}, "message": {"role": "user", "content": [{"type": "text", "text": "Base directory for this skill: /nonexistent\n\n" + "b" * 4000}]}},
        {"type": "user", "timestamp": "2026-12-15T10:00:02Z", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "Launching skill"}]}},
        _assistant("msg_2", [{"type": "tool_use", "id": "tu_2", "name": "Bash", "input": {"command": "cat a/one/SKILL.md b/two/SKILL.md"}}], _usage()),
        _assistant("msg_2", [{"type": "tool_use", "id": "tu_3", "name": "Bash", "input": {"command": "python3 - <<'EOF'\nprint('r0/fake/SKILL.md')\nEOF"}}], _usage()),
        {"type": "user", "timestamp": "2026-12-15T10:00:03Z", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu_2", "content": "y" * 800},
            {"type": "tool_result", "tool_use_id": "tu_3", "content": "r0/fake/SKILL.md"},
        ]}},
        # A background task's notification is queued like a prompt but is not one.
        {"type": "attachment", "timestamp": "2026-12-15T10:00:04Z", "attachment": {"type": "queued_command", "prompt": "<task-notification>done</task-notification>"}},
        {"type": "user", "timestamp": "2026-12-15T10:00:06Z", "promptId": "p2", "message": {"role": "user", "content": "<command-name>/karen</command-name>"}},
        {"type": "user", "timestamp": "2026-12-15T10:00:06Z", "isMeta": True, "invokedSkill": {"name": "karen", "path": "userSettings:karen"}, "message": {"role": "user", "content": [{"type": "text", "text": f"Base directory for this skill: {karen_dir}\n\n# Karen\n" + "k" * 396}]}},
    ]


@pytest.fixture
def detail_result(tmp_path):
    root = tmp_path / "claude"
    _write(root / "-work-repo" / f"{SID}.jsonl", detail_events(tmp_path))
    return si.inspect_session(SID, "claude", claude_root=root, prices=PRICES)


def _load(result, name):
    return next(l for l in result["skills"]["loaded"] if l["name"] == name)


def test_skill_size_reason_and_description(detail_result):
    brainstorming = _load(detail_result, "superpowers:brainstorming")
    text_len = len("Base directory for this skill: /nonexistent\n\n") + 4000
    assert brainstorming["chars"] == text_len
    assert brainstorming["tokens_est"] == round(text_len / 4)
    assert brainstorming["reason"] == "Loading brainstorming."
    assert brainstorming["description"] == "You MUST use this before creative work."
    assert brainstorming["listed_name_only"] is False
    assert brainstorming["file_description"] is None


def test_skill_named_earlier_by_a_hook(detail_result):
    brainstorming = _load(detail_result, "superpowers:brainstorming")
    assert [n["label"] for n in brainstorming["named_in"]] == ["SessionStart hook, turn 0"]
    assert "superpowers:brainstorming first" in brainstorming["named_in"][0]["snippet"]


def test_name_only_listing_falls_back_to_skill_file(detail_result):
    karen = _load(detail_result, "karen")
    assert karen["how"] == "slash"
    assert karen["listed_name_only"] is True
    assert karen["description"] is None
    assert karen["file_description"] == "Run Karen's day: start, plan."
    assert karen["chars"] > 0


def test_hook_skills_split_the_pasted_text(detail_result):
    using = _load(detail_result, "superpowers:using-superpowers")
    conversation = _load(detail_result, "conversation")
    assert using["shared"] is True and conversation["shared"] is True
    assert using["chars"] + conversation["chars"] == len(HOOK_TEXT)
    assert conversation["chars"] == len("# Conversation (core)\n\nHow you talk.")
    # The listing gave no line for it; the pasted frontmatter did.
    assert using["file_description"] == "Use when starting any conversation"


def test_one_command_reading_two_skills_counts_once(detail_result):
    one, two = _load(detail_result, "one"), _load(detail_result, "two")
    assert one["shared"] is True and two["shared"] is True
    assert one["chars"] == two["chars"] == 800
    loads = detail_result["skills"]["loaded"]
    names = [l["name"] for l in loads]
    # A script's heredoc that mentions a SKILL.md path does not read it.
    assert "fake" not in names
    expected = sum(l["tokens_est"] for l in loads if l["name"] != "two")
    assert detail_result["skills"]["tokens_est_total"] == expected


def test_listing_descriptions_and_name_only_count(detail_result):
    skills = detail_result["skills"]
    assert skills["descriptions"]["hotline:dial"] == "Call another workspace."
    assert skills["descriptions"]["karen"] == ""
    assert skills["listed_name_only"] == 1
    assert skills["listed_with_description"] == 3


def test_task_notification_is_not_a_turn(detail_result):
    assert [t["prompt"] for t in detail_result["turns"]] == ["plan the page", "/karen"]


def test_codex_listing_cut_short_shows_skill_file(tmp_path):
    root4 = tmp_path / "root4"
    (root4 / "code").mkdir(parents=True)
    (root4 / "code" / "SKILL.md").write_text("---\nname: tn:code\ndescription: Use when writing code in any project, full text.\n---\n", encoding="utf-8")
    skills = (
        "<skills_instructions>\n- `r4` = `" + str(root4) + "`\n### Available skills\n"
        "- tn:code: Use when writing code in any pro (file: r4/code/SKILL.md)\n</skills_instructions>"
    )
    events = [
        {"type": "turn_context", "timestamp": "2026-12-15T11:00:00Z", "payload": {"model": "gpt-6-astra"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:00Z", "payload": {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": skills}]}},
        {"type": "event_msg", "timestamp": "2026-12-15T11:00:01Z", "payload": {"type": "user_message", "message": "fix it"}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:02Z", "payload": {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Reading the code skill"}]}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:02Z", "payload": {"type": "function_call", "name": "exec_command", "call_id": "c1", "arguments": json.dumps({"cmd": "cat r4/code/SKILL.md"})}},
        {"type": "response_item", "timestamp": "2026-12-15T11:00:03Z", "payload": {"type": "function_call_output", "call_id": "c1", "output": "z" * 120}},
    ]
    root = tmp_path / "codex"
    _write(root / "2026" / "12" / "15" / f"rollout-2026-12-15T11-00-00-{CODEX_SID}.jsonl", events)
    result = si.inspect_session(CODEX_SID, "codex", codex_root=root, prices=PRICES)
    load = _load(result, "tn:code")
    assert load["description"] == "Use when writing code in any pro"
    assert load["file_description"] == "Use when writing code in any project, full text."
    assert load["reason"] == "Reading the code skill"
    assert load["chars"] == 120


def test_http_inspect_refuses_a_non_loopback_host(tmp_registry):
    import http.client

    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port)
        conn.request("GET", f"/api/inspect?session={SID}", headers={"Host": f"evil.example:{port}"})
        resp = conn.getresponse()
        assert resp.status == 403
        assert json.loads(resp.read())["error"] == "host must be loopback"
    finally:
        httpd.shutdown()
