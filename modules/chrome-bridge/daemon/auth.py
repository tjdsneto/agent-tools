"""Auth for the bridge.

Two callers, two mechanisms, matched to what each can actually protect:

  extension -> Origin allowlist. It is loaded unpacked from a git repo, so any bundled
               secret would be committed. The browser sets Origin and a page cannot forge
               it, which is what blocks the real threat (a web page probing localhost).
               Note it is NOT a defense against local processes — anything running as this
               user can send any Origin it likes with curl.
  CLI       -> a 0600 token. Modest value by design: a process running as this user can
               already read the Bookmarks file and this repo. It keeps the CLI path
               explicit and excludes other accounts.
"""
import os
import pathlib
import secrets

TOKEN_BYTES = 32


# NOTE: no test asserts the constant-time property — timing assertions are flaky. If you
# refactor this, keep secrets.compare_digest; plain == would pass every test here.
def _constant_time_equal(supplied, expected):
    """compare_digest raises TypeError on non-ASCII str, so compare bytes instead.
    A malformed Origin or token is a denial, never a crash."""
    return secrets.compare_digest(str(supplied).encode("utf-8"), str(expected).encode("utf-8"))


def ensure_token(path):
    """Return the bridge token, generating a 0600 file on first use.

    Permissions are enforced on every call, not just at creation: a token restored from
    a backup or copied with `cp` would otherwise silently downgrade CLI auth to
    world-readable while this module's docstring still claimed 0600.
    """
    path = pathlib.Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        # O_EXCL + mode means the secret is never briefly world-readable, and two daemons
        # starting at once cannot clobber each other's token.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(secrets.token_urlsafe(TOKEN_BYTES))
    elif path.stat().st_mode & 0o777 != 0o600:
        path.chmod(0o600)
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit(
            f"bridge: token file {path} is empty. Delete it and restart the daemon "
            "to generate a new one."
        )
    return token


def token_ok(supplied, expected):
    if not supplied or not expected:
        return False
    return _constant_time_equal(supplied, expected)


def origin_ok(origin, extension_id):
    if not origin or not extension_id:
        return False
    return _constant_time_equal(origin, f"chrome-extension://{extension_id}")
