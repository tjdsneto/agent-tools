"""Tests for the mutation guards. No mailbox: a fake IMAP connection records
every command, so we assert on exactly what would go over the wire."""
import json

import pytest

import _gmail
import mutate


class FakeIMAP:
    """Records uid() calls and replays canned FETCH responses."""

    def __init__(self, search=(), labels_by_uid=None, store_typ="OK"):
        self.search_result = list(search)
        self.labels_by_uid = labels_by_uid or {}
        self.store_typ = store_typ
        self.calls = []
        self.selected = []

    def select(self, mailbox, readonly=True):
        self.selected.append((mailbox, readonly))
        return "OK", [b"10"]

    def uid(self, command, *args):
        self.calls.append((command, *args))
        if command == "SEARCH":
            return "OK", [b" ".join(self.search_result)]
        if command == "FETCH":
            uids = args[0].split(b",")
            out = []
            for uid in uids:
                labels = self.labels_by_uid.get(uid, [])
                blob = " ".join(labels)
                out.append((b"1 (UID " + uid + b' X-GM-LABELS (' +
                            blob.encode() + b"))", b""))
            return "OK", out
        if command == "STORE":
            return self.store_typ, [b"done"]
        raise AssertionError(command)

    def logout(self):
        pass


@pytest.fixture(autouse=True)
def _isolate_log(tmp_path, monkeypatch):
    monkeypatch.setattr(_gmail, "DATA_DIR", tmp_path)
    monkeypatch.setattr(_gmail, "MUTATIONS_LOG", tmp_path / "mutations.log")


def _run(argv, fake, monkeypatch):
    monkeypatch.setattr(_gmail, "connect", lambda cfg, account: fake)
    return mutate.main(argv)


def _log(tmp_path):
    lines = (tmp_path / "mutations.log").read_text().strip().splitlines()
    return [json.loads(l) for l in lines]


def test_dry_run_is_the_default_and_writes_nothing(tmp_path, monkeypatch, capsys):
    fake = FakeIMAP(search=[b"1", b"2", b"3"])
    _run(["archive", "--query", "from:x@y.com"], fake, monkeypatch)
    assert not any(c[0] == "STORE" for c in fake.calls), "dry run must not STORE"
    assert "DRY RUN" in capsys.readouterr().out
    assert _log(tmp_path)[-1]["result"] == "dry-run"


def test_archive_never_issues_the_destructive_idiom(tmp_path, monkeypatch):
    fake = FakeIMAPWithCaps(search=[b"1", b"2"])
    _run(["archive", "--query", "x", "--yes"], fake, monkeypatch)
    # \Deleted + EXPUNGE is how IMAP removes mail; on Gmail it can mean Trash.
    assert not any("FLAGS" in str(c) or "Deleted" in str(c) for c in fake.calls)


def test_blast_radius_cap_refuses_without_force(tmp_path, monkeypatch):
    fake = FakeIMAPWithCaps(search=[str(i).encode() for i in range(mutate.MAX_WITHOUT_FORCE + 1)])
    with pytest.raises(SystemExit) as err:
        _run(["archive", "--query", "in:inbox", "--yes"], fake, monkeypatch)
    assert "refusing to touch" in str(err.value)
    assert not any(c[0] == "STORE" for c in fake.calls)
    assert _log(tmp_path)[-1]["result"] == "refused-cap"


def test_force_lifts_the_cap(tmp_path, monkeypatch):
    fake = FakeIMAPWithCaps(search=[str(i).encode() for i in range(mutate.MAX_WITHOUT_FORCE + 1)])
    _run(["archive", "--query", "in:inbox", "--yes", "--force"], fake, monkeypatch)
    assert any(c[0] == "MOVE" for c in fake.calls)
    assert _log(tmp_path)[-1]["result"] == "applied"


def test_opt_out_label_is_excluded_in_query_and_rechecked_per_message(tmp_path, monkeypatch):
    # 2 carries the opt-out label despite the search returning it.
    fake = FakeIMAPWithCaps(search=[b"1", b"2"],
                            labels_by_uid={b"2": ['"' + mutate.OPT_OUT_LABEL + '"']})
    _run(["archive", "--query", "in:inbox", "--yes"], fake, monkeypatch)
    search_call = next(c for c in fake.calls if c[0] == "SEARCH")
    # Two layers of quoting, and both must be right: the whole Gmail query is an
    # IMAP quoted string, so the label's own quotes arrive escaped on the wire and
    # Gmail sees them unescaped after parsing.
    sent_query = search_call[2]
    assert sent_query.startswith('"') and sent_query.endswith('"'), sent_query
    as_gmail_sees_it = sent_query[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    assert f'-label:"{mutate.OPT_OUT_LABEL}"' in as_gmail_sees_it, as_gmail_sees_it
    move = next(c for c in fake.calls if c[0] == "MOVE")
    assert move[1] == b"1", "the protected UID must not be moved"
    entry = _log(tmp_path)[-1]
    assert entry["protected"] == 1 and entry["target"] == 1


def test_label_quotes_names_with_spaces(tmp_path, monkeypatch):
    fake = FakeIMAP(search=[b"7"])
    _run(["label", "--query", "x", "--label", "D - Banks", "--yes"], fake, monkeypatch)
    store = next(c for c in fake.calls if c[0] == "STORE")
    assert store[2] == "+X-GM-LABELS"
    assert store[3] == '("D - Banks")'


def test_unlabel_removes(tmp_path, monkeypatch):
    fake = FakeIMAP(search=[b"7"])
    _run(["unlabel", "--query", "x", "--label", "Auto-Archive-1w", "--yes"], fake, monkeypatch)
    store = next(c for c in fake.calls if c[0] == "STORE")
    assert store[2] == "-X-GM-LABELS"


def test_label_requires_a_label_name(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        _run(["label", "--query", "x", "--yes"], FakeIMAP(), monkeypatch)


def test_query_and_uids_are_mutually_exclusive(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        _run(["archive", "123", "--query", "x"], FakeIMAP(), monkeypatch)
    with pytest.raises(SystemExit):
        _run(["archive"], FakeIMAP(), monkeypatch)


def test_empty_selection_is_a_logged_no_op(tmp_path, monkeypatch, capsys):
    fake = FakeIMAP(search=[])
    _run(["archive", "--query", "from:nobody", "--yes"], fake, monkeypatch)
    assert "nothing to do" in capsys.readouterr().out
    assert not any(c[0] == "STORE" for c in fake.calls)
    assert _log(tmp_path)[-1]["result"] == "no-op"


def test_write_connection_is_not_readonly(tmp_path, monkeypatch):
    """A readonly SELECT would make every write fail; assert we opened for write."""
    fake = FakeIMAPWithCaps(search=[b"1"])
    _run(["archive", "--query", "x", "--yes"], fake, monkeypatch)
    assert any(readonly is False for _, readonly in fake.selected)


@pytest.mark.parametrize("label, expected", [
    ("\\Inbox", "\\Inbox"),          # system labels go bare, per Google's examples
    ("\\Starred", "\\Starred"),
    ("Bills", "Bills"),            # simple user label needs no quoting
    ("D - Banks", '"D - Banks"'),  # spaces do
    ("Don't-Auto-Archive", "Don't-Auto-Archive"),  # apostrophe is not special to IMAP
    ('weird"name', '"weird\\"name"'),
])
def test_label_atom_quotes_only_when_required(label, expected):
    assert mutate.label_atom(label) == expected


def test_label_atom_encodes_non_ascii_to_mutf7():
    """A write aimed at `Notes - Reçus` must go out as the mUTF-7 the server uses,
    or it silently matches nothing."""
    assert mutate.label_atom("Notes - Reçus") == '"Notes - Re&AOc-us"'
    assert mutate.label_atom("café") == "caf&AOk-"
    # System labels are never encoded.
    assert mutate.label_atom("\\Inbox") == "\\Inbox"


class FakeIMAPWithCaps(FakeIMAP):
    # str, not bytes: imaplib's real .capabilities is a tuple of uppercased str,
    # and a bytes fake let a TypeError through to production.
    def __init__(self, *a, caps=("IMAP4REV1", "MOVE", "X-GM-EXT-1"), **kw):
        super().__init__(*a, **kw)
        # Deliberately EMPTY, mirroring Gmail: the cached pre-login list omits
        # MOVE, and only an explicit CAPABILITY command reveals it.
        self.capabilities = ()
        self._fresh_caps = caps

    def capability(self):
        return "OK", [" ".join(self._fresh_caps).encode()]

    def uid(self, command, *args):
        if command == "MOVE":
            self.calls.append((command, *args))
            return "OK", [b"moved"]
        return super().uid(command, *args)


def test_archive_moves_to_all_mail_not_label_removal(tmp_path, monkeypatch):
    """The label-removal reading of archive returns OK and does nothing on Gmail —
    it silently reported 898 archived messages that never moved."""
    fake = FakeIMAPWithCaps(search=[b"1", b"2"])
    _run(["archive", "--query", "x", "--yes"], fake, monkeypatch)
    moves = [c for c in fake.calls if c[0] == "MOVE"]
    assert moves and moves[0][2] == '"[Gmail]/All Mail"'
    assert not any(c[0] == "STORE" for c in fake.calls), "must not use STORE for archive"


def test_archive_refuses_without_MOVE_rather_than_risking_trash(tmp_path, monkeypatch):
    fake = FakeIMAPWithCaps(search=[b"1"], caps=("IMAP4REV1", "X-GM-EXT-1"))
    with pytest.raises(SystemExit) as err:
        _run(["archive", "--query", "x", "--yes"], fake, monkeypatch)
    assert "MOVE" in str(err.value)
    assert not any(c[0] in ("MOVE", "STORE") for c in fake.calls)


def test_capability_check_asks_the_server_not_the_cached_greeting():
    """Gmail's pre-login CAPABILITY omits MOVE; imaplib caches that list. Trusting
    it made archive refuse a capability the server actually advertises."""
    fake = FakeIMAPWithCaps()
    assert fake.capabilities == (), "the cached list is the misleading one"
    assert mutate.server_supports(fake, "MOVE") is True
    assert mutate.server_supports(fake, "NOPE") is False
