import pathlib
import sys

import pytest

MODULE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE / "daemon"))

import auth  # noqa: E402


def test_ensure_token_creates_a_0600_file(tmp_path):
    path = tmp_path / "token"
    token = auth.ensure_token(path)
    assert len(token) >= 32
    assert path.stat().st_mode & 0o777 == 0o600


def test_ensure_token_is_stable_across_calls(tmp_path):
    path = tmp_path / "token"
    assert auth.ensure_token(path) == auth.ensure_token(path)


def test_token_ok_rejects_wrong_and_empty():
    assert auth.token_ok("abc", "abc")
    assert not auth.token_ok("abc", "abd")
    assert not auth.token_ok("", "abc")
    assert not auth.token_ok(None, "abc")


def test_origin_ok_accepts_only_the_pinned_extension():
    ext = "abcdefghijklmnopabcdefghijklmnop"
    assert auth.origin_ok(f"chrome-extension://{ext}", ext)
    assert not auth.origin_ok("chrome-extension://someotherextensionidhere", ext)
    assert not auth.origin_ok("https://evil.example", ext)
    assert not auth.origin_ok(None, ext)
    assert not auth.origin_ok("", ext)


def test_token_ok_denies_non_ascii_instead_of_crashing():
    assert not auth.token_ok("tokén", "token")


def test_origin_ok_denies_non_ascii_instead_of_crashing():
    ext = "abcdefghijklmnopabcdefghijklmnop"
    assert not auth.origin_ok("chrome-extension://é", ext)


def test_origin_ok_rejects_a_same_shaped_near_miss_id():
    """A negative case that differs only in content, not length or alphabet — the weak
    version of this test let a prefix-match bug through."""
    ext = "abcdefghijklmnopabcdefghijklmnop"
    near_miss = "abcdefghijklmnopabcdefghijklmnoa"  # final char differs
    assert len(near_miss) == len(ext)
    assert not auth.origin_ok(f"chrome-extension://{near_miss}", ext)


def test_origin_ok_rejects_an_origin_that_merely_starts_with_the_pinned_one():
    ext = "abcdefghijklmnopabcdefghijklmnop"
    assert not auth.origin_ok(f"chrome-extension://{ext}.evil.example", ext)


def test_ensure_token_repairs_loose_permissions_on_an_existing_file(tmp_path):
    path = tmp_path / "token"
    path.write_text("x" * 40, encoding="utf-8")
    path.chmod(0o644)
    auth.ensure_token(path)
    assert path.stat().st_mode & 0o777 == 0o600


def test_ensure_token_refuses_an_empty_token_file(tmp_path):
    path = tmp_path / "token"
    path.write_text("   \n", encoding="utf-8")
    path.chmod(0o600)
    with pytest.raises(SystemExit):
        auth.ensure_token(path)
