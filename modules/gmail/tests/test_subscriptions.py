"""Tests for the handled-sender derivation — the part that must not go stale."""
import json

import pytest

import _gmail
import subscriptions


def test_handled_is_derived_from_journal_and_apps_script(tmp_path, monkeypatch):
    """Hand-maintaining this list would rot; it comes from the two places that
    already know the answer."""
    journal = tmp_path / "unsubscribes.json"
    journal.write_text(json.dumps({"entries": [
        {"sender": "News@Example.com"},                # case must not matter
        {"sender": "hello@example.org"},               # manual-pending still counts
    ]}))
    script = tmp_path / "Code.gs"
    script.write_text('''
      const SENDER_RULES = [
        { from: "notifications@github.com", label: "Auto-Archive-1m" },
        { from: "news@carrier.example.com.br", label: "Auto-Archive-1m" },
      ];
    ''')
    monkeypatch.setattr(subscriptions, "JOURNAL", journal)
    monkeypatch.setattr(subscriptions, "APPS_SCRIPT", script)

    exact, domains = subscriptions.handled_senders()
    assert subscriptions.is_handled("News@Example.com", exact, domains), "case-insensitive"
    assert subscriptions.is_handled("hello@example.org", exact, domains), "pending still handled"
    assert subscriptions.is_handled("notifications@github.com", exact, domains)
    assert subscriptions.is_handled("news@carrier.example.com.br", exact, domains)
    assert not subscriptions.is_handled("someone@else.com", exact, domains)


def test_handled_survives_missing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(subscriptions, "JOURNAL", tmp_path / "nope.json")
    monkeypatch.setattr(subscriptions, "APPS_SCRIPT", tmp_path / "nope.gs")
    assert subscriptions.handled_senders() == (set(), set())


def test_journal_and_rules_are_read_from_the_home_folder():
    """Both inputs live in the home folder, at the paths they had in the tool's
    own folder before the move: data/unsubscribes.json and the Apps Script."""
    assert subscriptions.JOURNAL == _gmail.HOME / "data" / "unsubscribes.json"
    assert subscriptions.APPS_SCRIPT == (
        _gmail.HOME / "apps-script" / "auto-archive-emails" / "Code.gs")
    exact, domains = subscriptions.handled_senders()
    assert exact == {"news@example.com", "hello@example.org",
                     "notifications@github.com", "alerts@bank.example"}
    assert domains == {"carrier.example.com.br"}


def test_github_is_flagged_as_not_a_newsletter():
    """It sets List-Unsubscribe per thread; unsubscribing kills PR notifications."""
    assert "notifications@github.com" in subscriptions.NOT_A_NEWSLETTER


def test_domain_rules_hide_every_address_under_them():
    """SENDER_RULES holds bare domains as well as addresses; matching only exact
    addresses made domain-ruled publishers reappear every round after being handled."""
    exact, domains = {"a@b.com"}, {"carrier.com.br", "social.example"}
    for addr in ("contact@carrier.com.br", "orders@carrier.com.br",
                 "survey@cx.carrier.com.br", "security@social.example"):
        assert subscriptions.is_handled(addr, exact, domains), addr
    assert not subscriptions.is_handled("x@notcarrier.com.br", exact, domains)


@pytest.mark.parametrize("addr, expected", [
    ("inside@tool.ai", "tool.ai"),
    ("founder@tool.ai", "tool.ai"),
    # Country-code domains like .com.br need three labels or every .com.br
    # collapses into one.
    ("news@carrier.com.br", "carrier.com.br"),
    ("news@email.carrier.com.br", "carrier.com.br"),
    ("gym@contact.gym.example", "gym.example"),
    ("help@gym.example", "gym.example"),
    ("x@a.b.c.co.uk", "c.co.uk"),
])
def test_registrable_domain(addr, expected):
    assert subscriptions.registrable_domain(addr) == expected


def test_publisher_grouping_merges_addresses_of_one_domain():
    subs = {
        "inside@tool.ai": _sub(14, 14, name="Tool Founder"),
        "founder@tool.ai": _sub(14, 13, name="Tool Founder"),
        "other@example.com": _sub(3, 3, name="Other"),
    }
    grouped = subscriptions.group_by_publisher(subs)
    assert grouped["tool.ai"]["messages"] == 28
    assert grouped["tool.ai"]["unread"] == 27
    assert grouped["tool.ai"]["addresses"] == ["founder@tool.ai", "inside@tool.ai"]
    assert grouped["example.com"]["messages"] == 3


def test_publisher_grouping_merges_across_domains_on_display_name():
    """A publication that moved platform sends from its own domain and from a
    newsletter-platform address; no domain rule can see that they are one."""
    subs = {
        "info@designmag.example": _sub(54, 53, name="Design Mag"),
        "designmag@mail.newsletters.example": _sub(19, 19, name="Design Mag"),
    }
    grouped = subscriptions.group_by_publisher(subs)
    assert len(grouped) == 1
    only = next(iter(grouped.values()))
    assert only["messages"] == 73 and len(only["addresses"]) == 2


def _sub(messages, unread, name=""):
    return {"from_name": name, "messages": messages, "unread": unread,
            "oldest_days": 100, "newest_days": 1,
            "one_click": True, "http": True, "mailto": False, "list_id": ""}


@pytest.mark.parametrize("addr, risky", [
    ("security@facebookmail.com", True),
    ("no-reply@google.com", True),          # sign-in and security alerts
    ("billing@vendor.com", True),
    ("help@gym.example", True),
    ("accounts-noreply@x.com", True),
    ("newsletter@council.example.org", False),
    ("inside@tool.ai", False),
    ("googlewallet-noreply@google.com", False),
])
def test_risky_address_flags_account_and_security_shaped_senders(addr, risky):
    """Grouping is for review, not action: a publisher group can mix marketing with
    security mail, and cutting the group would take the security mail with it."""
    assert subscriptions.risky_address(addr) is risky


def test_not_a_subscription_domains_come_from_config():
    """Mail from a product the person builds is their own test mail; it must never
    be offered as a subscription. The domains are a config key, empty by default."""
    subscriptions.apply_config({})
    assert not subscriptions.is_handled("app@mail.myproduct.example", set(), set())

    subscriptions.apply_config(_gmail.load_config())
    for addr in ("app@mail.myproduct.example", "me@myproduct.example"):
        assert subscriptions.is_handled(addr, set(), set()), addr
    assert not subscriptions.is_handled("me@notmyproduct.example", set(), set())
    subscriptions.apply_config({})


def test_rule_senders_excludes_the_journal():
    """A sneak-back audit must not treat the unsubscribe journal as an exclusion:
    every unsubscribed sender is in it, so doing that reported 0 resumptions when
    there were 11."""
    exact, domains = subscriptions.rule_senders()
    j_exact, _ = subscriptions.handled_senders()
    assert "news@example.com" in j_exact, "journal holds unsubscribed senders"
    assert "news@example.com" not in exact, "rules must not include journal entries"
    assert "notifications@github.com" in exact, "rule-kept senders are present"
