from datetime import datetime

import pytest

from agent_inbox.errors import ValidationError
from agent_inbox.validate import normalize_source, validate_answer, validate_control, validate_request

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B", "recommended": True}]}
MULTI = {"type": "multi", "options": [{"id": "x", "label": "X"}, {"id": "y", "label": "Y"}, {"id": "z", "label": "Z"}]}


def test_choice_control_is_normalised():
    out = validate_control(CHOICE)
    assert out == {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B", "recommended": True}]}


@pytest.mark.parametrize("n", [1, 7])
def test_option_count_bounds(n):
    opts = [{"id": str(i), "label": str(i)} for i in range(n)]
    with pytest.raises(ValidationError, match="2-6 options"):
        validate_control({"type": "choice", "options": opts})


def test_duplicate_option_ids_rejected():
    with pytest.raises(ValidationError, match="duplicate"):
        validate_control({"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]})


def test_choice_allows_one_default():
    opts = [{"id": "a", "label": "A", "default": True}, {"id": "b", "label": "B", "default": True}]
    with pytest.raises(ValidationError, match="at most one default"):
        validate_control({"type": "choice", "options": opts})


def test_text_and_approve_controls():
    assert validate_control({"type": "text"}) == {"type": "text", "size": "short"}
    assert validate_control({"type": "text", "size": "long"}) == {"type": "text", "size": "long"}
    assert validate_control({"type": "approve"}) == {"type": "approve"}
    with pytest.raises(ValidationError):
        validate_control({"type": "text", "size": "huge"})
    with pytest.raises(ValidationError, match="control.type"):
        validate_control({"type": "number"})


def test_answer_choice():
    ctl = validate_control(CHOICE)
    assert validate_answer(ctl, "b", None) == "b"
    with pytest.raises(ValidationError, match="one of a, b"):
        validate_answer(ctl, "c", None)
    with pytest.raises(ValidationError):
        validate_answer(ctl, ["a", "b"], None)


def test_answer_multi_accepts_single_and_dedupes():
    ctl = validate_control(MULTI)
    assert validate_answer(ctl, "x", None) == ["x"]
    assert validate_answer(ctl, ["z", "x", "z"], None) == ["z", "x"]
    with pytest.raises(ValidationError):
        validate_answer(ctl, [], None)
    with pytest.raises(ValidationError):
        validate_answer(ctl, ["x", "nope"], None)


def test_answer_text_and_approve():
    assert validate_answer({"type": "text", "size": "short"}, "hi", None) == "hi"
    with pytest.raises(ValidationError, match="empty"):
        validate_answer({"type": "text", "size": "short"}, "  ", None)
    assert validate_answer({"type": "approve"}, "approve", None) == "approve"
    with pytest.raises(ValidationError, match="reason"):
        validate_answer({"type": "approve"}, "revise", "")
    assert validate_answer({"type": "approve"}, "revise", "too wide") == "revise"


def test_request_ask_defaults_and_required():
    out = validate_request({"title": "Which split?", "control": CHOICE}, "ask")
    assert out["priority"] == "normal"
    assert out["control"]["type"] == "choice"
    with pytest.raises(ValidationError, match="needs a control"):
        validate_request({"title": "t"}, "ask")
    with pytest.raises(ValidationError, match="title"):
        validate_request({"control": CHOICE}, "ask")
    with pytest.raises(ValidationError, match="one line"):
        validate_request({"title": "a\nb", "control": CHOICE}, "ask")


def test_request_post_rules():
    out = validate_request({"title": "Nightly run done"}, "post")
    assert out["priority"] == "low"
    assert "control" not in out
    with pytest.raises(ValidationError, match="no control"):
        validate_request({"title": "t", "control": CHOICE}, "post")


def test_request_html_cap_source_and_expiry():
    with pytest.raises(ValidationError, match="2 MB"):
        validate_request({"title": "t", "html": "x" * (2 * 1024 * 1024 + 1)}, "post")
    with pytest.raises(ValidationError, match="source"):
        validate_request({"title": "t", "source": {"kind": "k", "extra": 1}}, "post")
    out = validate_request({"title": "t", "expires_at": "2026-12-01T09:00:00-03:00"}, "post")
    assert isinstance(out["expires_at"], datetime)
    with pytest.raises(ValidationError, match="timezone"):
        validate_request({"title": "t", "expires_at": "2026-12-01T09:00:00"}, "post")
    with pytest.raises(ValidationError, match="priority"):
        validate_request({"title": "t", "priority": "meh"}, "post")

def test_topic_is_an_optional_topic_id():
    assert validate_request({"title": "t"}, "post")["topic"] is None
    assert validate_request({"title": "t", "topic": "tp-7k3q"}, "post")["topic"] == "tp-7k3q"
    for bad in ("7k3q", "tp-", "tp-7k 3q", 7, ["tp-7k3q"]):
        with pytest.raises(ValidationError, match="topic must be a topic id"):
            validate_request({"title": "t", "topic": bad}, "post")


def test_other_is_a_reserved_option_id():
    for ctype in ("choice", "multi"):
        opts = [{"id": "other", "label": "Else"}, {"id": "a", "label": "A"}]
        with pytest.raises(ValidationError, match="reserved"):
            validate_control({"type": ctype, "options": opts})


def test_an_id_that_only_differs_by_case_is_not_reserved():
    out = validate_control({"type": "choice", "options": [{"id": "Other", "label": "Else"}, {"id": "a", "label": "A"}]})
    assert [o["id"] for o in out["options"]] == ["Other", "a"]


def test_other_answer_needs_a_comment_and_a_stored_other_does_not():
    ctl = validate_control(CHOICE)
    assert validate_answer(ctl, "other", "because this") == "other"
    for blank in (None, "", "  "):
        with pytest.raises(ValidationError, match="other needs a comment"):
            validate_answer(ctl, "other", blank)
    stored = {"type": "choice", "options": [{"id": "other", "label": "Something else"}, {"id": "a", "label": "A"}]}
    assert validate_answer(stored, "other", None) == "other"
    assert validate_answer(ctl, "b", "a note") == "b"
    for blank in (None, "", "  "):
        assert validate_answer(ctl, blank, "because this") == "other"
        with pytest.raises(ValidationError, match="value must be one of a, b"):
            validate_answer(ctl, blank, "  ")
    with pytest.raises(ValidationError, match="value must be one of other, a"):
        validate_answer(stored, "", "a note")


def test_bridge_is_kept_only_when_true():
    assert validate_control({**CHOICE, "bridge": True})["bridge"] is True
    assert "bridge" not in validate_control({**CHOICE, "bridge": False})
    with pytest.raises(ValidationError, match="bridge"):
        validate_control({**CHOICE, "bridge": "yes"})


@pytest.mark.parametrize(("source", "project", "issue"), [
    ({"kind": "ana-issue", "ref": "am-videos/0200"}, "am-videos", "0200"),
    ("0051", "agent-tools", "0051"),
    ({"kind": "issue", "ref": "ana#0068"}, "ana", "0068"),
    ({"kind": "ana-issue", "ref": "agent-tools 0014"}, "agent-tools", "0014"),
    ({"kind": "ana", "ref": "0141"}, "agent-tools", "0141"),
    ({"kind": "ana-issue", "ref": "0062", "url": ""}, "agent-tools", "0062"),
])
def test_normalizes_legacy_issue_sources(source, project, issue):
    req = validate_request({"title": "Question", "source": source}, "post", project="agent-tools")
    assert req["source"] == {"kind": "ana-issue", "project": project, "id": issue, "title": ""}


@pytest.mark.parametrize("kind", ["ana-issue", "github-issue", "github-pr", "file"])
def test_canonical_source(kind):
    source = {"kind": kind, "project": "agent-tools", "id": "0051", "title": "Issue", "url": "https://example.com"}
    req = validate_request({"title": "Question", "control": {"type": "approve"}, "source": source}, "ask", script="cron")
    assert req["source"] == source


def test_script_question_rejects_missing_context():
    with pytest.raises(ValidationError, match="script ask needs a source or topic"):
        validate_request({"title": "Question", "control": {"type": "approve"}}, "ask", script="cron")


@pytest.mark.parametrize(("source", "label"), [
    ({"kind": "session", "ref": "Resume experiment"}, "Resume experiment"),
    ({"kind": "ana-issue", "ref": "Issue without a number"}, "Issue without a number"),
    ({"url": "https://example.com/report"}, "https://example.com/report"),
    ({"kind": "note", "ref": "Unsafe link", "url": "javascript:alert(1)"}, "Unsafe link"),
])
def test_stored_legacy_source_keeps_reference_or_safe_link(source, label):
    normalized = normalize_source(source, project="agent-tools", stored=True)
    assert normalized["id"] == label
    assert normalized.get("url") == (source.get("url") if "ref" not in source else None)
    with pytest.raises(ValidationError):
        normalize_source(source, project="agent-tools")


# Payloads main's validator accepted. Only a script ask that names nothing is the intended change.
EARLIER_SOURCES = [
    {"url": "https://example.com/report"},
    {"kind": "report", "ref": "nightly", "url": "https://example.com/report"},
    {"kind": "handoff", "ref": "handoff-ana-evals", "url": "file:///Users/example/tmp/handoff-ana-evals.md"},
    {"kind": "global-skills-review", "ref": "global-skills-review-2026-12-06"},
    {"kind": "ana-run", "ref": ".ana/runs/20261125-180755-shipper/report.md"},
    {"kind": "ana-issue", "ref": "0016", "url": "file:///Users/example/.ana/issues/0016-x.md"},
    {"kind": "note", "ref": "Unsafe link", "url": "javascript:alert(1)"},
    {},
]


@pytest.mark.parametrize("source", EARLIER_SOURCES)
@pytest.mark.parametrize("post_class", ["report", "activity"])
def test_post_keeps_the_source_contract_from_main(source, post_class):
    req = validate_request({"title": "Report", "class": post_class, "source": source}, "post", script="autopilot")
    assert req["source"] == source


@pytest.mark.parametrize("source", EARLIER_SOURCES)
def test_attended_ask_keeps_earlier_sources(source):
    req = validate_request({"title": "Question", "control": {"type": "approve"}, "source": source}, "ask")
    assert req["source"] == source


@pytest.mark.parametrize("source", [s for s in EARLIER_SOURCES if s])
def test_script_ask_with_an_earlier_reference_names_its_subject(source):
    req = validate_request({"title": "Question", "control": {"type": "approve"}, "source": source}, "ask", script="hermes")
    assert req["source"] == source


@pytest.mark.parametrize("source", [{}, {"kind": "file"}, {"kind": "file", "ref": 5}])
def test_script_ask_whose_source_names_nothing_is_rejected(source):
    with pytest.raises(ValidationError, match="script ask needs a source or topic"):
        validate_request({"title": "Question", "control": {"type": "approve"}, "source": source}, "ask", script="cron")
    req = validate_request(
        {"title": "Question", "control": {"type": "approve"}, "source": source, "topic": "tp-abcd"}, "ask", script="cron",
    )
    assert req["topic"] == "tp-abcd"


@pytest.mark.parametrize("kind", ["ask", "post"])
def test_source_with_unknown_keys_is_still_rejected(kind):
    raw = {"title": "t", "source": {"kind": "k", "extra": 1}}
    if kind == "ask":
        raw["control"] = {"type": "approve"}
    with pytest.raises(ValidationError, match="source takes"):
        validate_request(raw, kind)


@pytest.mark.parametrize("source", [
    {"kind": "ana-issue", "project": "", "id": "0141", "title": ""},
    {"kind": "ana", "ref": "0141", "project": ""},
])
def test_stored_source_without_a_project_takes_the_entry_project(source):
    assert normalize_source(source, project="agent-tools", stored=True)["project"] == "agent-tools"
