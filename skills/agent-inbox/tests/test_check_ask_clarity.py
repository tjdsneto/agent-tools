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


# A context layer long enough to pass, for tests about other measures.
CONTEXT = (
    "The agent registry is the list of live agent sessions that the inbox reads. It was rewritten "
    "this week so the inbox can show which session asked a question. The inbox reads the registry "
    "once, when it starts, so it keeps the old list until it restarts."
)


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
        "digest": "Recommended: merge — one restart picks up both.",
        "context": CONTEXT,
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
        "context": CONTEXT,
        "digest": "Recommend sibling so craft gets its own done criteria.",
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


def test_cold_reader_bad_specimen_flags_context_picture_and_jargon():
    # ib-ahep as it was sent: Tiago answered "I don't understand the question and proposal."
    r = run(fixture("ask-cold-reader-bad.json"))
    assert r.returncode == 1, r.stdout
    assert {"context_missing", "visual_without_picture", "unexplained_jargon"} <= over(r)


def test_cold_reader_good_specimen_passes():
    r = run(fixture("ask-cold-reader-good.json"))
    assert r.returncode == 0, r.stdout


def test_diagram_requirement_survives_plain_language_rewrite():
    data = json.loads(fixture("ask-cold-reader-good.json"))
    del data["html"]
    assert over(run(data)) == {"visual_without_picture"}
    assert run(data, "--attached").returncode == 0


def test_design_proposals_without_ui_words_need_a_picture():
    titles = (
        "Add a separate schema for video jobs?",
        "Introduce a thumbnail service?",
        "Approve a new recovery flow?",
        "Change who owns retries?",
    )
    for title in titles:
        assert over(run({"title": title, "context": CONTEXT})) == {"visual_without_picture"}, title


def test_design_proposal_in_detail_needs_a_picture():
    data = {
        "title": "Should the scheduler keep failed jobs?",
        "detail": "I propose adding a table to keep failed jobs.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"visual_without_picture"}


def test_ownership_transfer_needs_a_picture():
    data = {
        "title": "Move retry ownership from the scheduler to the worker?",
        "detail": "The worker would decide when to retry failed jobs.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"visual_without_picture"}


def test_existing_service_approval_needs_no_picture():
    data = {
        "title": "Approve restarting the existing service?",
        "detail": "The service reads failed jobs from the existing retry table.",
        "context": CONTEXT,
    }
    assert run(data).returncode == 0


def test_plain_language_ownership_transfer_needs_a_picture():
    data = {
        "title": "Should the worker take over retries from the scheduler?",
        "detail": "Today the scheduler decides when to retry a job. Under the proposal the worker would make that decision.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"visual_without_picture"}


def test_negated_design_change_needs_no_picture():
    data = {
        "title": "Approve restarting the existing service?",
        "detail": "We do not need to add a table for this restart.",
        "context": CONTEXT,
    }
    assert run(data).returncode == 0
    data["detail"] += " I propose adding a new service."
    assert over(run(data)) == {"visual_without_picture"}


def test_incidental_parenthetical_does_not_explain_jargon():
    data = {
        "title": "Use disposable Postgres for the test run?",
        "detail": "We tested disposable Postgres (on Friday) and would like to repeat the run.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"unexplained_jargon"}
    data["detail"] = "We tested disposable Postgres (a temporary database for tests)."
    assert run(data).returncode == 0


def test_jargon_can_be_explained_in_context():
    data = {
        "title": "Use disposable Postgres for the test run?",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"unexplained_jargon"}
    data["context"] += " Disposable Postgres is a temporary test database we can delete afterwards."
    assert run(data).returncode == 0


def test_use_a_new_schema_needs_a_picture():
    data = {
        "title": "Should we use a new schema for failed jobs?",
        "detail": "The proposed schema would store failed jobs in one place.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"visual_without_picture"}
    assert run(data, "--attached").returncode == 0


def test_before_after_ownership_sentences_need_a_picture():
    data = {
        "title": "Can the worker own retries?",
        "detail": "Today the scheduler owns retries. Under the proposal the worker would own them.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"visual_without_picture"}
    # Describing today alone, with no proposal sentence, is not a design change.
    data["detail"] = "Today the scheduler owns retries. It has done so since March."
    assert run(data).returncode == 0


def test_frequency_parenthetical_does_not_explain_jargon():
    data = {
        "title": "Use disposable Postgres for the test run?",
        "detail": "We tested disposable Postgres (twice already) and would like to repeat the run.",
        "context": CONTEXT,
    }
    assert over(run(data)) == {"unexplained_jargon"}
    data["detail"] = "We tested disposable Postgres, which is a temporary database we delete after the run."
    assert run(data).returncode == 0


def test_autopilot_handover_ask_misses_context():
    # ib-ce34 as the autopilot built it: a count and a path, no reason.
    data = {
        "title": "am-videos 0391 keeps moving between agents: what should happen?",
        "summary": "0391 (Install the Kokoro voice outside the worker image, so the free fallback voice works "
        "without image rebuilds) was handed over 3 times, last by reviewer to shipper. Read its hand-over "
        "notes and say what to do; your answer goes back to shipper.",
        "detail": "Item: `/Users/tjdsneto/projects/am-videos/.ana/issues/0391-kokoro-outside-image.md`",
        "control": {"type": "text"},
    }
    assert {"context_missing", "file_pointer_only"} <= over(run(data))


def test_local_file_pointers():
    for detail in (
        "Read `~/projects/inbox/report.md`.",
        "/var/tmp/report.md",
        "Item: .ana/issues/0001-example.md",
    ):
        assert "file_pointer_only" in over(run({"detail": detail})), detail


def test_web_links_are_not_local_file_pointers():
    for detail in (
        "[Report](https://example.org/docs/report.md)",
        "[Report](https://example.org/tmp/report.md)",
        "Item: https://example.org/tmp/report.md",
    ):
        assert "file_pointer_only" not in over(run({"detail": detail})), detail


def test_prose_compare_summaries_from_reviewed_entry_fail():
    data = json.loads(fixture("ask-prose-compare-summaries.json"))
    assert "prose_compare_missing_arms" in over(run(data))
    # Labelled short arms are acceptable when the entry contains the full wording.
    data["detail"] = data["detail"].split("Texto completo das quatro respostas:")[0]
    assert "prose_compare_missing_arms" not in over(run(data))


def test_same_comparison_with_full_replies_passes():
    result = run(fixture("ask-prose-compare-full.json"))
    assert result.returncode == 0, result.stdout


def test_context_field_counts_as_the_layer():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["context"] = CONTEXT
    assert "context_missing" not in over(run(data))


def test_context_heading_in_portuguese_counts():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = "### Contexto\n\n" + CONTEXT + "\n\n## Detalhes\n\n" + data["detail"]
    assert "context_missing" not in over(run(data))


def test_context_section_must_open_detail():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = data["detail"] + "\n\n## Context\n\n" + CONTEXT
    assert "context_missing" in over(run(data))


def test_thin_context_is_flagged():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = "## Context\n\nSee the issue.\n\n## Proposal\n\n" + " ".join(["word"] * 60)
    assert "context_missing" in over(run(data))


def test_context_section_keeps_nested_subheadings():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = (
        "## Context\n\n### Goal\n\n"
        + " ".join(["word"] * 34)
        + "\n\n## Proposal\n\nKeep the proposal."
    )
    assert "context_missing" not in over(run(data))


def test_context_section_stops_at_parent_heading():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = (
        "### Context\n\n#### Goal\n\nShort note.\n\n## Proposal\n\n"
        + " ".join(["word"] * 60)
    )
    assert "context_missing" in over(run(data))


def test_context_section_ignores_hash_inside_code_fence():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = (
        "## Context\n\n```sh\n# shell comment\necho ok\n```\n\n"
        + CONTEXT
        + "\n\n## Proposal\n\nProceed."
    )
    assert "context_missing" not in over(run(data))


def test_non_context_heading_starting_with_label_is_flagged():
    for heading in ("## Context missing", "## Background notes", "**Context missing**"):
        data = json.loads(fixture("ask-cold-reader-bad.json"))
        data["detail"] = f"{heading}\n\n" + " ".join(["word"] * 34)
        assert "context_missing" in over(run(data)), heading


def test_bold_context_heading_stops_at_peer_bold_heading():
    data = json.loads(fixture("ask-cold-reader-bad.json"))
    data["detail"] = "**Context**\n\nToo short.\n\n**Proposal**\n\n" + " ".join(["word"] * 60)
    assert "context_missing" in over(run(data))

    data["detail"] = "**Context**\n\n" + CONTEXT + "\n\n**Proposal**\n\nProceed."
    assert "context_missing" not in over(run(data))


def test_list_to_judge_without_a_page_is_flagged():
    r = run(fixture("ask-judged-list-bad.json"), "--attached")
    # The clips are attached, but nothing in the open part shows the moments the list names.
    assert over(r) == {"judged_list_without_page", "moment_without_media"}, r.stdout


def test_same_judgments_on_a_page_pass():
    r = run(fixture("ask-judged-list-good.json"))
    assert r.returncode == 0, r.stdout


def test_naming_items_in_a_sentence_is_not_a_list():
    data = json.loads(fixture("ask-judged-list-bad.json"))
    data["detail"] = "The run confirmed M01, M02 and M15 on its own.\nM19 is the only one left, and it does not change the decision."
    assert "judged_list_without_page" not in over(run(data, "--attached"))


# What the answer depends on is in the open part of the page (agent-tools 0182).

OPEN_PART = {
    "sent_to_background", "decision_in_fold", "material_not_visible",
    "moment_without_media", "open_without_link", "local_link",
}


def test_questions_tiago_could_not_answer_from_the_page_are_flagged():
    # Each is the question as an agent sent it, trimmed. The checker of the day passed all four.
    for name, flags in (
        ("ask-answer-in-fold-bad.json", {"sent_to_background", "decision_in_fold"}),
        ("ask-moments-bad.json", {"decision_in_fold"}),
        ("ask-links-digest-bad.json", {"local_link", "material_not_visible", "open_without_link", "decision_in_fold"}),
        ("ask-decision-in-fold-bad.json", {"decision_in_fold"}),
    ):
        assert over(run(fixture(name), "--attached")) == flags, name


def test_the_same_questions_rewritten_pass():
    for name in ("answer-in-fold", "moments", "links-digest", "decision-in-fold"):
        r = run(fixture(f"ask-{name}-good.json"))
        assert r.returncode == 0, name + r.stdout


def test_an_attachment_alone_does_not_show_the_moment():
    data = json.loads(fixture("ask-answer-in-fold-good.json"))
    data["digest"] = data["digest"].replace("![", "[")  # a link to the clip instead of its player
    data["digest"] += "\n\nThe second line starts at 4.4 s."
    assert over(run(data, "--attached")) == {"moment_without_media"}


def test_an_html_page_shows_above_the_answer_with_no_setting():
    """Every html page is open above the answer (agent-tools 0191), so it shows the moment and the material."""
    data = json.loads(fixture("ask-moments-good.json"))
    data.pop("picture", None)
    data["digest"] = "No filme, o salto do mascote acontece aos 7,4–7,8 s."
    assert not over(run(data))
    del data["html"]
    assert "moment_without_media" in over(run(data))


def test_sending_him_to_background_is_flagged():
    data = json.loads(fixture("ask-moments-good.json"))
    data["summary"] += " Open Background below."
    assert over(run(data)) == {"sent_to_background"}
    data["summary"] = data["summary"].replace(" Open Background below.", " The render runs in the background.")
    assert not over(run(data))


def test_a_length_or_a_frame_shape_is_not_a_moment():
    data = json.loads(fixture("ask-clear.json"))
    del data["html"]  # a page would show the moment
    data["digest"] = "The film runs 20–30 s in 9:16 and renders 20 s and 41 s cuts."
    assert "moment_without_media" not in over(run(data, "--attached"))
    data["digest"] = "In the film, the logo jumps at 0:21."
    assert "moment_without_media" in over(run(data, "--attached"))
    data["digest"] = "In the film, the logo jumps at 21.5 s."
    assert "moment_without_media" in over(run(data, "--attached"))


def test_option_label_in_a_fold_is_flagged():
    data = json.loads(fixture("ask-answer-in-fold-good.json"))
    data["detail"] = "Picking “No, it is about the volume” leaves the item as it is."
    assert over(run(data)) == {"decision_in_fold"}


def test_local_link_hosts():
    base = json.loads(fixture("ask-links-digest-good.json"))
    for url in ("http://127.0.0.1:8797/e/x", "http://localhost:5199/?a=b", "https://ana.localhost/#/issues"):
        assert over(run({**base, "links": [{"label": "Open it", "url": url}]})) == {"local_link"}, url
        assert over(run({**base, "detail": f"Logs: {url}"})) == {"local_link"}, url
    for url in ("https://am-videos.home/?view=evals", "https://localhost.example.org/a"):
        assert "local_link" not in over(run({**base, "links": [{"label": "Open it", "url": url}]})), url


def test_a_pure_yes_or_no_needs_no_link_and_no_digest():
    data = {
        "title": "Restart the inbox tonight?",
        "summary": "The inbox shows an old list of sessions until it restarts. A restart takes ten seconds.",
        "context": CONTEXT,
        "control": {"type": "choice", "options": [
            {"id": "restart", "label": "Restart it", "description": "The list is right again tonight."},
            {"id": "wait", "label": "Wait", "description": "The next deploy restarts it anyway."},
        ]},
    }
    assert run(data).returncode == 0


def test_older_arms_in_detail_still_count_as_on_the_page():
    data = json.loads(fixture("ask-prose-compare-good.json"))
    data["detail"] = data.pop("digest")
    assert "prose_compare_missing_arms" not in over(run(data))


def test_reports_are_only_checked_for_local_links():
    sys.path.insert(0, str(HERE.parents[2] / "modules" / "inbox" / "src"))
    from agent_inbox.clarity import measure

    report = {"title": "Run done", "detail": "Recommended: read http://localhost:8797/e/x", "html": "<p>x</p>"}
    result = measure(report)
    assert result["local_link"] == 1
    assert not (OPEN_PART - {"local_link"}) & set(result)
