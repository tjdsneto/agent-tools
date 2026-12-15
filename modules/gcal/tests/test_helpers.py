import datetime
import os

import pytest

import _gcal
from auth import check_identity, item_title_from_ref


def test_config_loads_and_has_both_accounts():
    cfg = _gcal.load_config()
    assert set(cfg["accounts"]) == {"personal", "work"}
    for account in cfg["accounts"].values():
        assert account["refresh_token"].startswith("op://")
        assert "@" in account["email"]
    assert cfg["secrets"]["client_id"].startswith("op://")
    # Pinned 1Password account — two op accounts can both have a "Private" vault.
    assert cfg["secrets"]["account"] == "personal.1password.example"
    assert "(" not in cfg["secrets"]["client_id"]  # op:// refs reject parens


def test_resolve_accounts_selectors():
    cfg = _gcal.load_config()
    assert set(_gcal.resolve_accounts(cfg, "all")) == {"personal", "work"}
    assert set(_gcal.resolve_accounts(cfg, "work")) == {"work"}
    with pytest.raises(SystemExit):
        _gcal.resolve_accounts(cfg, "nope")


def test_unmuted_filters_by_id_and_summary():
    cals = [
        {"id": "a@group.calendar.google.com", "summary": "Birthdays"},
        {"id": "b@group.calendar.google.com", "summary": "Work"},
        {"id": "c@group.calendar.google.com", "summary": "Keep"},
    ]
    kept = _gcal.unmuted(cals, ["Birthdays", "b@group.calendar.google.com"])
    assert [c["summary"] for c in kept] == ["Keep"]
    assert len(_gcal.unmuted(cals, None)) == 3


def test_identity_guard():
    assert check_identity("me@example.com", "me@example.com")
    assert check_identity("me@example.com", " ME@EXAMPLE.COM ")
    assert not check_identity("me@work.example", "me@example.com")
    assert not check_identity("me@work.example", None)


def test_item_title_from_ref():
    assert item_title_from_ref(
        "op://Private/Google Calendar Token - work/refresh_token"
    ) == "Google Calendar Token - work"


def test_client_refs_inherits_shared_client():
    secrets = {"client_id": "op://V/Shared/id", "client_secret": "op://V/Shared/secret"}
    assert _gcal.client_refs({"email": "x@y.z"}, secrets) == (
        "op://V/Shared/id", "op://V/Shared/secret",
    )


def test_client_refs_account_override_wins():
    secrets = {"client_id": "op://V/Shared/id", "client_secret": "op://V/Shared/secret"}
    account = {
        "email": "x@y.z",
        "client_id": "op://V/Work/id",
        "client_secret": "op://V/Work/secret",
    }
    assert _gcal.client_refs(account, secrets) == ("op://V/Work/id", "op://V/Work/secret")


@pytest.mark.parametrize("half", ["client_id", "client_secret"])
def test_client_refs_rejects_half_an_override(half):
    """A mixed pair authenticates as neither client; Google's `invalid_client`
    names no cause, so fail loudly here instead."""
    secrets = {"client_id": "op://V/Shared/id", "client_secret": "op://V/Shared/secret"}
    with pytest.raises(SystemExit) as err:
        _gcal.client_refs({"email": "x@y.z", half: "op://V/Work/x"}, secrets)
    missing = "client_secret" if half == "client_id" else "client_id"
    assert missing in str(err.value)


def test_op_account_defaults_then_overrides():
    secrets = {"account": "personal.1password.example"}
    assert _gcal.op_account_for({}, secrets) == "personal.1password.example"
    assert _gcal.op_account_for(
        {"op_account": "work.1password.example"}, secrets
    ) == "work.1password.example"
    # No pin anywhere → None, i.e. let `op` use its configured default.
    assert _gcal.op_account_for({}, {}) is None


def test_vault_defaults_then_overrides():
    assert _gcal.vault_for({}, {"vault": "Private"}) == "Private"
    assert _gcal.vault_for({"vault": "Work"}, {"vault": "Private"}) == "Work"
    assert _gcal.vault_for({}, {}) == "Private"


def test_work_slot_secrets_live_in_the_work_1password_account():
    """A slot pointed at another 1Password account carries its vault with it —
    the personal "Private" vault does not exist there, so a half-applied override
    would write the token nowhere."""
    cfg = _gcal.load_config()
    work = cfg["accounts"]["work"]
    assert _gcal.op_account_for(work, cfg["secrets"]) == "work.1password.example"
    assert _gcal.vault_for(work, cfg["secrets"]) == "Work"
    for ref in _gcal.client_refs(work, cfg["secrets"]) + (work["refresh_token"],):
        assert ref.startswith("op://Work/"), ref
    # Personal is untouched by all of the above.
    personal = cfg["accounts"]["personal"]
    assert _gcal.op_account_for(personal, cfg["secrets"]) == "personal.1password.example"
    assert _gcal.vault_for(personal, cfg["secrets"]) == "Private"


def test_config_accounts_resolve_to_a_full_client_pair():
    """Every slot must end up with both halves of an OAuth client."""
    cfg = _gcal.load_config()
    for account in cfg["accounts"].values():
        client_id, client_secret = _gcal.client_refs(account, cfg["secrets"])
        assert client_id.startswith("op://") and client_secret.startswith("op://")


def test_access_cache_roundtrip_and_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(_gcal, "CACHE_DIR", tmp_path)
    now = datetime.datetime.now(datetime.timezone.utc)

    _gcal._write_cache("t", "tok", now + datetime.timedelta(hours=1))
    assert _gcal._read_cache("t", now=now) == "tok"
    # 0600 — the cached access token must not be world-readable.
    assert os.stat(tmp_path / "t-access.json").st_mode & 0o777 == 0o600

    # Inside the pre-expiry slack window → treated as expired.
    slack = datetime.timedelta(seconds=_gcal.EXPIRY_SLACK - 10)
    assert _gcal._read_cache("t", now=now + datetime.timedelta(hours=1) - slack) is None
    assert _gcal._read_cache("missing", now=now) is None


def test_window_defaults_and_explicit(monkeypatch):
    cfg = {"defaults": {"days": 7, "timezone": "America/New_York"}}
    t0, t1 = _gcal.window(cfg)
    assert datetime.datetime.fromisoformat(t1) - datetime.datetime.fromisoformat(t0) \
        == datetime.timedelta(days=7)
    assert datetime.datetime.fromisoformat(t0).utcoffset() is not None

    t0, t1 = _gcal.window(cfg, start="2026-08-10", end="2026-08-12")
    assert t0.startswith("2026-08-10T00:00:00")
    assert t1.startswith("2026-08-12T00:00:00")

    t0, t1 = _gcal.window(cfg, days=1, start="2026-08-10")
    assert t1.startswith("2026-08-11")


def test_render_agenda_groups_by_day():
    events = [
        {"account": "personal", "calendar": "Personal", "id": "1", "title": "PTO",
         "start": "2026-08-20", "end": "2026-08-22", "all_day": True,
         "status": "confirmed", "rsvp": None, "meet_url": None, "organizer": None},
        {"account": "work", "calendar": "Work", "id": "2", "title": "Standup",
         "start": "2026-08-20T09:00:00-03:00", "end": "2026-08-20T09:15:00-03:00",
         "all_day": False, "status": "confirmed", "rsvp": "tentative",
         "meet_url": "https://meet.google.com/x", "organizer": "Alex"},
    ]
    out = _gcal.render_agenda(events)
    assert "Thu 20 Aug 2026" in out
    assert "all day" in out
    assert "09:00–09:15" in out and "[work] Standup" in out
    assert "(tentative)" in out and "https://meet.google.com/x" in out
    assert _gcal.render_agenda([]) == "No events in this window."
