"""Offline coverage for harness vs provider (issue 0050)."""

from agent_registry import ops
from agent_registry.format import format_list
from agent_registry.models import resolve_provider


def test_register_defaults_provider_in_export(tmp_registry):
    sess = ops.register(agent_type="claude", session_id="s1", directory="/p")
    assert sess.provider is None
    assert sess.to_dict()["provider"] == "anthropic"
    assert resolve_provider(sess.agent_type, sess.provider) == "anthropic"


def test_agy_and_dsh_default_providers(tmp_registry):
    assert resolve_provider("agy", None) == "google"
    assert resolve_provider("dsh", None) == "deepseek"
    assert ops.register(agent_type="agy", session_id="agy1", directory="/p").to_dict()["provider"] == "google"
    assert ops.register(agent_type="dsh", session_id="dsh1", directory="/p").to_dict()["provider"] == "deepseek"


def test_register_explicit_deepseek_on_claude(tmp_registry):
    sess = ops.register(
        agent_type="claude",
        session_id="ds1",
        directory="/p",
        provider="deepseek",
    )
    assert sess.provider == "deepseek"
    exported = sess.to_dict()
    assert exported["agent_type"] == "claude"
    assert exported["provider"] == "deepseek"


def test_ping_updates_provider(tmp_registry):
    sess = ops.register(agent_type="claude", session_id="s2", directory="/p")
    updated = ops.ping(sess.registry_id, provider="deepseek")
    assert updated.provider == "deepseek"


def test_list_line_shows_provider_when_it_differs(tmp_registry):
    ops.register(
        agent_type="claude",
        session_id="plain",
        directory="/a",
        title="Plain",
    )
    ops.register(
        agent_type="claude",
        session_id="ds",
        directory="/b",
        title="Deep",
        provider="deepseek",
    )
    active, _stale = ops.list_split()
    text = format_list(active, [])
    assert "provider:deepseek" in text
    # Default anthropic is not annotated next to a plain Claude row.
    plain_line = [ln for ln in text.splitlines() if "plain" in ln][0]
    assert "provider:" not in plain_line
