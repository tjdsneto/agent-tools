"""Unit tests for the pure helpers — no network, no 1Password, no mailbox.
The config comes from the fixture home that conftest points AGT_GMAIL_HOME at."""
import pytest

import _gmail


def test_config_is_secret_free():
    cfg = _gmail.load_config()
    account = cfg["accounts"]["personal"]
    assert account["app_password"].startswith("op://")
    assert "@" in account["email"]
    # Pinned 1Password account — two accounts can both have a "Private" vault.
    assert cfg["secrets"]["account"] == "personal.1password.example"
    # Review must not pull bodies by default: private mail stays out of transcripts.
    assert cfg["defaults"]["bodies"] is False


def test_resolve_account_uses_the_configured_default():
    cfg = _gmail.load_config()
    name, account = _gmail.resolve_account(cfg)
    assert name == "personal"
    assert account["email"] == "me@example.com"
    assert _gmail.resolve_account(cfg, "personal")[0] == "personal"
    assert _gmail.resolve_account(cfg, "work")[0] == "work"
    with pytest.raises(SystemExit):
        _gmail.resolve_account(cfg, "nope")


def test_resolve_account_defaults_to_the_only_one():
    cfg = {"accounts": {"solo": {"email": "a@example.com", "app_password": "op://V/i/f"}}}
    assert _gmail.resolve_account(cfg) == ("solo", cfg["accounts"]["solo"])


def test_strip_app_password_removes_googles_display_spacing():
    # Google shows app passwords as "abcd efgh ijkl mnop"; IMAP LOGIN rejects
    # the spaces, so a pasted-as-shown password must still work.
    assert _gmail.strip_app_password("abcd efgh ijkl mnop") == "abcdefghijklmnop"
    assert _gmail.strip_app_password(" abcdefghijklmnop\n") == "abcdefghijklmnop"


def test_quote_escapes_backslash_and_quote():
    r"""IMAP quoted strings escape only \ and ". An unescaped quote inside a
    label name is exactly how the Apps Script copy's `Don't-Auto-Archive`
    exclusion could have silently stopped matching."""
    assert _gmail.quote("is:unread") == '"is:unread"'
    assert _gmail.quote('label:"a b"') == '"label:\\"a b\\""'
    assert _gmail.quote("back\\slash") == '"back\\\\slash"'
    # An apostrophe needs no escaping — it is not special to IMAP.
    assert _gmail.quote("Don't-Auto-Archive") == '"Don\'t-Auto-Archive"'


@pytest.mark.parametrize("raw, expected", [
    (b'1 (X-GM-LABELS (\\Inbox \\Important Bills) UID 42)',
     ["\\Inbox", "\\Important", "Bills"]),
    # Quoted names must survive intact — splitting on whitespace would tear
    # "Auto Archive" into two bogus labels.
    (b'1 (X-GM-LABELS ("Auto Archive" \\Inbox))', ["Auto Archive", "\\Inbox"]),
    (b'1 (X-GM-LABELS ())', []),
    (b'1 (FLAGS (\\Seen))', []),
    (b"", []),
    (None, []),
])
def test_parse_labels(raw, expected):
    assert _gmail.parse_labels(raw) == expected


@pytest.mark.parametrize("exists", [1000, 2000, 5000, 10000])
def test_capped_warning_fires_on_gmails_folder_limit_values(exists):
    """Gmail's folder cap truncates silently: a 12k inbox reports exactly 2000
    and older_than:1y returns nothing. Landing on an offered limit is the only
    signal IMAP gives us, so warn rather than report a fake total."""
    warning = _gmail.capped_warning(exists)
    assert warning and str(exists) in warning
    assert "Folder size limits" in warning


@pytest.mark.parametrize("exists", [0, 1, 346, 1999, 2001, 12345])
def test_capped_warning_silent_on_ordinary_counts(exists):
    assert _gmail.capped_warning(exists) is None


def test_mailbox_arg_quotes_names_with_spaces():
    """Every Gmail special folder has a space in it. imaplib passes the name
    through verbatim, so an unquoted `[Gmail]/All Mail` gets `BAD Could not
    parse command` from the server."""
    assert _gmail.mailbox_arg("INBOX") == "INBOX"
    assert _gmail.mailbox_arg("[Gmail]/All Mail") == '"[Gmail]/All Mail"'
    # Already-quoted names must not be double-quoted.
    assert _gmail.mailbox_arg('"[Gmail]/Sent Mail"') == '"[Gmail]/Sent Mail"'


def _two_account_cfg(default=None):
    cfg = {"accounts": {
        "personal": {"email": "me@example.com", "app_password": "op://V/p/password"},
        "work": {"email": "me@work.example", "app_password": "op://V/w/password"},
    }}
    if default:
        cfg["defaults"] = {"account": default}
    return cfg


def test_resolve_account_uses_defaults_account_when_several_exist():
    name, account = _gmail.resolve_account(_two_account_cfg("personal"))
    assert (name, account["email"]) == ("personal", "me@example.com")
    # Explicit --account still wins over the default.
    assert _gmail.resolve_account(_two_account_cfg("personal"), "work")[0] == "work"


def test_resolve_account_refuses_to_guess_between_accounts():
    """Ambiguity must be an error, not a guess: on a mutating command, guessing
    wrong archives in the wrong mailbox."""
    with pytest.raises(SystemExit) as err:
        _gmail.resolve_account(_two_account_cfg())
    assert "--account is required" in str(err.value)


def test_resolve_account_rejects_a_default_naming_no_such_account():
    with pytest.raises(SystemExit) as err:
        _gmail.resolve_account(_two_account_cfg("nope"))
    assert "not a configured account" in str(err.value)


def test_config_routes_each_account_to_its_1password_account():
    """A work app password can live in a WORK 1Password account; reading it with
    the personal pin would fail on a vault that doesn't exist there."""
    cfg = _gmail.load_config()
    assert set(cfg["accounts"]) == {"personal", "work"}
    secrets = cfg["secrets"]

    personal = cfg["accounts"]["personal"]
    assert _gmail.op_account_for(personal, secrets) == "personal.1password.example"
    assert personal["app_password"].startswith("op://Private/")

    work = cfg["accounts"]["work"]
    assert _gmail.op_account_for(work, secrets) == "work.1password.example"
    assert work["app_password"].startswith("op://Work/")

    # A bare command must stay on personal — never default to the work mailbox.
    assert cfg["defaults"]["account"] == "personal"
    assert _gmail.resolve_account(cfg)[0] == "personal"


@pytest.mark.parametrize("encoded, plain", [
    ("Notes - Re&AOc-us", "Notes - Reçus"),     # a non-ASCII label
    ("Bills", "Bills"),
    ("&-", "&"),                                # `&-` is a literal ampersand
    ("Receipts &- Notes", "Receipts & Notes"),
    ("&AOk-", "é"),
    ("", ""),
])
def test_mutf7_decode(encoded, plain):
    assert _gmail.mutf7_decode(encoded) == plain


@pytest.mark.parametrize("plain", [
    "Notes - Reçus", "Bills", "&", "Receipts & Notes", "é", "café — notes", "",
])
def test_mutf7_roundtrips(plain):
    assert _gmail.mutf7_decode(_gmail.mutf7_encode(plain)) == plain


def test_mutf7_decode_tolerates_malformed_input():
    """A truncated escape must not raise — better a literal than a crash mid-review."""
    assert _gmail.mutf7_decode("A &AOc") == "A &AOc"
    assert _gmail.mutf7_decode("&!!!-x") == "&!!!-x"


def test_parse_labels_decodes_non_ascii_names():
    raw = b'1 (X-GM-LABELS ("Notes - Re&AOc-us" \\Inbox Bills))'
    assert _gmail.parse_labels(raw) == ["Notes - Reçus", "\\Inbox", "Bills"]


@pytest.mark.parametrize("raw, expected", [
    # Gmail sends system labels escaped; a live round-trip showed \\Starred.
    (rb'1 (X-GM-LABELS (\\Starred \\Inbox))', ["\\Starred", "\\Inbox"]),
    (rb'1 (X-GM-LABELS ("Notes - Re&AOc-us" \\Important))', ["Notes - Reçus", "\\Important"]),
])
def test_parse_labels_unescapes_system_labels(raw, expected):
    assert _gmail.parse_labels(raw) == expected


class _CountingFake:
    """Returns canned SEARCH counts so purpose_of can be tested offline."""
    def __init__(self, total, promo):
        self.total, self.promo = total, promo
    def select(self, mailbox, readonly=True):
        return "OK", [b"1"]
    def uid(self, command, *args):
        q = " ".join(str(a) for a in args)
        n = self.promo if "category:promotions" in q else self.total
        return "OK", [b" ".join(str(i).encode() for i in range(n))]


@pytest.mark.parametrize("total, promo, expected", [
    (10, 10, "marketing"),        # pure promo
    (10, 6, "marketing"),         # at the floor
    (10, 5, "mixed"),
    # A low promo share is UNCLEAR, never "transactional": Gmail files
    # individual-writer newsletters under Updates, and two such newsletters
    # scored 0% despite being content subscriptions worth leaving.
    (10, 2, "unclear"),
    (10, 0, "unclear"),
    (0, 0, "unknown"),
])
def test_purpose_of_classifies_by_gmails_promotions_category(total, promo, expected):
    """Advisory classifier: it can confirm "safe to leave", never "must keep"."""
    purpose, share = _gmail.purpose_of(_CountingFake(total, promo), ["a@b.c"])
    assert purpose == expected


def test_purpose_of_needs_addresses():
    assert _gmail.purpose_of(_CountingFake(5, 5), [])[0] == "unknown"
