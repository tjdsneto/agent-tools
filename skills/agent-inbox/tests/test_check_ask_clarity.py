import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "check-ask-clarity"
FIXTURES = HERE / "fixtures"


def run(payload, *args):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=text,
        capture_output=True,
        text=True,
    )


def over(result):
    return {line.split()[1].rstrip(":") for line in result.stdout.splitlines() if line.startswith("OVER")}


def fixture(name):
    return (FIXTURES / name).read_text()


def test_mechanism_dump_specimen_fails():
    r = run(fixture("ask-mechanism-dump.json"))
    assert r.returncode == 1, r.stdout
    assert {"mechanism_hits", "options_restated", "visual_without_picture"} <= over(r)


def test_clear_ask_with_html_passes():
    r = run(fixture("ask-clear.json"))
    assert r.returncode == 0, r.stdout


def test_visual_topic_passes_when_attached():
    data = json.loads(fixture("ask-clear.json"))
    data["html"] = None
    r = run(data, "--attached")
    assert r.returncode == 0, r.stdout
    assert "visual_without_picture" not in over(r)


def test_visual_topic_without_picture_fails():
    data = json.loads(fixture("ask-clear.json"))
    data["html"] = None
    r = run(data)
    assert "visual_without_picture" in over(r)


def test_long_summary_fails():
    data = {
        "title": "Merge now?",
        "summary": " ".join(["word"] * 80),
        "detail": "CI is green.",
        "control": {
            "type": "choice",
            "options": [
                {"id": "merge", "label": "Merge"},
                {"id": "wait", "label": "Wait"},
            ],
        },
    }
    assert "summary_words" in over(run(data))


def test_fact_choice_needs_no_picture():
    data = {
        "title": "Merge the registry refactor before the inbox restart?",
        "summary": "CI is green. Restarting first keeps the old board until the next deploy.",
        "detail": "Recommended: merge — one restart picks up both.",
        "control": {
            "type": "choice",
            "options": [
                {"id": "merge", "label": "Merge now, then restart", "recommended": True},
                {"id": "restart", "label": "Restart first, merge after"},
            ],
        },
    }
    r = run(data)
    assert r.returncode == 0, r.stdout


def test_file_arg_works():
    path = FIXTURES / "ask-clear.json"
    r = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout


def test_prose_compare_bad_fails_pointer_and_arms():
    r = run(fixture("ask-prose-compare-bad.json"))
    assert r.returncode == 1, r.stdout
    flags = over(r)
    assert "file_pointer_only" in flags
    assert "prose_compare_missing_arms" in flags
    # Mentions Visual Explainer but is not a UI judgment — must not demand a picture.
    assert "visual_without_picture" not in flags


def test_prose_compare_good_passes():
    r = run(fixture("ask-prose-compare-good.json"))
    assert r.returncode == 0, r.stdout


def test_policy_ask_mentioning_visual_explainer_needs_no_picture():
    data = {
        "title": "Widen ana 0023 for inbox craft, or file a sibling?",
        "summary": "Channel lives in 0023; craft is organization on the page. A live miss bolted on Visual Explainer for a prose compare.",
        "detail": "Recommend sibling so craft gets its own done criteria.",
        "control": {
            "type": "choice",
            "options": [
                {"id": "sibling", "label": "Sibling", "recommended": True},
                {"id": "widen", "label": "Widen"},
            ],
        },
    }
    r = run(data)
    assert r.returncode == 0, r.stdout
    assert "visual_without_picture" not in over(r)
