"""Shared plumbing for the gmail scripts: the home folder, config, the app
password, and the IMAP connection.

Home folder: every config and data file lives in $AGT_GMAIL_HOME, default
${XDG_CONFIG_HOME:-~/.config}/agent-tools/gmail. Inside it: `config.toml`,
`data/` (journals and the mutation log), and optionally the Apps Script source
at `apps-script/auto-archive-emails/Code.gs`. The code never writes next to
itself.

Secrets policy (same as gcal): the app password lives in 1Password and is read
at runtime via `op read`. It is never written to disk, never passed as a process
argument, and never printed. In a non-interactive shell `op` may prompt for
approval on every call; a caching wrapper on PATH named `op` (such as opc) keeps
cron and agent shells promptless.

Why IMAP and not the Gmail API: archiving requires `gmail.modify`, which is in
Google's *restricted* scope tier (verification, security assessment). Gmail's
IMAP extensions cover everything this capability needs without any of that:

  X-GM-RAW     search using full Gmail query syntax (`is:unread`, `newer_than:7d`)
  X-GM-LABELS  read and write labels, including the special `\\Inbox`
  archive      = remove the `\\Inbox` label. NOT an IMAP delete: `\\Deleted` +
                expunge moves the thread to Trash, which is a different and much
                more destructive thing.
"""
import base64
import imaplib
import os
import pathlib
import re
import subprocess
import tomllib

HOME_ENV = "AGT_GMAIL_HOME"


def home_dir(env=None):
    """The folder holding config.toml and data/: $AGT_GMAIL_HOME, else
    ${XDG_CONFIG_HOME:-~/.config}/agent-tools/gmail."""
    env = os.environ if env is None else env
    explicit = env.get(HOME_ENV)
    if explicit:
        return pathlib.Path(explicit).expanduser()
    base = env.get("XDG_CONFIG_HOME") or str(pathlib.Path.home() / ".config")
    return pathlib.Path(base).expanduser() / "agent-tools" / "gmail"


HOME = home_dir()
CONFIG_PATH = HOME / "config.toml"
DATA_DIR = HOME / "data"
MUTATIONS_LOG = DATA_DIR / "mutations.log"


def load_config(path=None):
    path = pathlib.Path(path or CONFIG_PATH)
    try:
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except FileNotFoundError:
        raise SystemExit(
            f"gmail: no config at {path} (set {HOME_ENV} to the folder holding config.toml)"
        ) from None
    if not cfg.get("accounts"):
        raise SystemExit(f"gmail: no [accounts.*] configured in {path}")
    return cfg


def resolve_account(cfg, name=None):
    """Return (name, account_cfg).

    With one account configured, `--account` is optional. With several, it falls
    back to `[defaults].account` — so adding a work slot never silently changes
    which mailbox a bare `gmail review` touches. Without that default, ambiguity
    is an error rather than a guess: on a mutating command, guessing wrong means
    archiving in the wrong mailbox.
    """
    accounts = cfg["accounts"]
    if name in (None, ""):
        if len(accounts) == 1:
            return next(iter(accounts.items()))
        default = cfg.get("defaults", {}).get("account")
        if default:
            if default not in accounts:
                raise SystemExit(
                    f"gmail: [defaults].account = '{default}' is not a configured "
                    f"account (have: {', '.join(accounts)})"
                )
            return default, accounts[default]
        raise SystemExit(
            f"gmail: --account is required (have: {', '.join(accounts)}), "
            "or set [defaults].account in config.toml"
        )
    if name not in accounts:
        raise SystemExit(
            f"gmail: unknown account '{name}' (have: {', '.join(accounts)})"
        )
    return name, accounts[name]


def op_read(ref, account=None):
    """Resolve an op:// reference. Returns the secret — callers must never print it."""
    cmd = ["op", "read", ref]
    if account:
        cmd += ["--account", account]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(
            f"gmail: failed to read {ref} from 1Password "
            f"(is the item created?): {proc.stderr.strip()}"
        )
    return proc.stdout.strip()


def op_account_for(account_cfg, secrets):
    """Which 1Password *account* holds this slot's app password.

    Defaults to the pinned [secrets].account. A slot can override it, e.g. a
    work mailbox whose credential belongs in the employer's 1Password account,
    where the personal vault doesn't exist. Same shape as gcal's per-account
    override.
    """
    return account_cfg.get("op_account") or secrets.get("account")


def connect(cfg, account_cfg):
    """Logged-in IMAP4_SSL connection. Caller closes it (see close()).

    Google app passwords are shown to humans in groups of four ("abcd efgh ijkl
    mnop") and people paste them that way; IMAP LOGIN rejects the spaces, so
    strip them rather than fail with an opaque AUTHENTICATIONFAILED.
    """
    imap_cfg = cfg.get("imap", {})
    host = imap_cfg.get("host", "imap.gmail.com")
    port = int(imap_cfg.get("port", 993))
    secrets = cfg.get("secrets", {})

    password = op_read(account_cfg["app_password"], op_account_for(account_cfg, secrets))
    password = strip_app_password(password)

    conn = imaplib.IMAP4_SSL(host, port)
    try:
        conn.login(account_cfg["email"], password)
    except imaplib.IMAP4.error as exc:
        raise SystemExit(
            f"gmail: IMAP login failed for {account_cfg['email']}: {exc}\n"
            "  - is the app password still valid (revoked ones fail this way)?\n"
            "  - is IMAP enabled in Gmail settings → Forwarding and POP/IMAP?"
        ) from None
    return conn


def close(conn):
    """Best-effort logout; never let teardown mask a real error."""
    try:
        conn.logout()
    except Exception:
        pass


def strip_app_password(password):
    """Remove the display whitespace Google shows in app passwords."""
    return re.sub(r"\s+", "", password)


def gmail_search(conn, query, mailbox="INBOX", readonly=True):
    """UIDs matching a Gmail search query, via the X-GM-RAW extension.

    Takes real Gmail syntax, so the same queries used in the Apps Script rules
    work here unchanged. Returns newest-last, as IMAP does.
    """
    conn.select(mailbox_arg(mailbox), readonly=readonly)
    typ, data = conn.uid("SEARCH", "X-GM-RAW", quote(query))
    if typ != "OK":
        raise SystemExit(f"gmail: IMAP search failed for {query!r}: {data}")
    return data[0].split() if data and data[0] else []


# Gmail's "Folder size limits" IMAP setting (Settings → Forwarding and POP/IMAP)
# exposes only the newest N messages per folder. When it's on, every count and
# search is silently truncated — an inbox of 12,000 looks like exactly 2,000 and
# "older_than:1y" returns nothing. These are the values Gmail offers.
FOLDER_CAPS = (1000, 2000, 5000, 10000)


def mailbox_arg(mailbox):
    """A mailbox name safe to hand to SELECT/EXAMINE.

    imaplib passes the name through verbatim, so anything containing a space —
    which is every Gmail special folder, e.g. `[Gmail]/All Mail` — must be
    quoted or the server answers `BAD Could not parse command`.
    """
    if mailbox.startswith('"') and mailbox.endswith('"'):
        return mailbox
    return quote(mailbox) if re.search(r"\s", mailbox) else mailbox


def mailbox_count(conn, mailbox="INBOX"):
    """Messages the server exposes in a mailbox (IMAP EXISTS)."""
    typ, data = conn.select(mailbox_arg(mailbox), readonly=True)
    if typ != "OK":
        raise SystemExit(f"gmail: cannot select {mailbox}: {data}")
    return int(data[0])


def capped_warning(exists):
    """A warning if this mailbox count looks like Gmail's folder cap rather than
    a real total. Heuristic by necessity — IMAP reports no cap, it just lies —
    but a count landing exactly on an offered limit is the signal."""
    if exists in FOLDER_CAPS:
        return (
            f"warning: INBOX reports exactly {exists} messages, which is a Gmail "
            "'Folder size limits' value — IMAP is likely showing only the newest "
            f"{exists} and hiding everything older. Counts and searches here are "
            "truncated. Fix: Gmail → Settings → Forwarding and POP/IMAP → Folder "
            "size limits → do not limit."
        )
    return None


# Policy: unsubscribe from MARKETING and CONTENT only — never from account or
# transactional mail. Gmail already sorts bulk mail into categories, and
# `category:promotions` is a far better signal than guessing from an address: in
# the mailbox this was built against, promotional messages were outnumbered ten to
# one by "updates", i.e. most bulk mail was transactional.
MARKETING_FLOOR = 0.60      # at or above -> confidently marketing
LOW_PROMO_CEILING = 0.20    # at or below -> Gmail calls it Updates; ambiguous

# What this classifier can and cannot do, established by testing it on a real
# mailbox: `category:promotions` reliably identifies RETAIL marketing (a retail
# chain scored 80%), but Gmail files individual-writer newsletters under Updates
# instead — two such newsletters scored 0% promotional despite being exactly the
# content subscriptions worth leaving. List-Id was absent from every sender
# sampled and Precedence appeared on only one, so neither rescues it.
#
# Therefore a low promo share means "unclear", NEVER "transactional". Claiming
# otherwise would refuse to unsubscribe the content newsletters that are the whole
# point. The only signal trustworthy enough to BLOCK on is an account/security
# shaped address (see subscriptions.risky_address).


def purpose_of(conn, addresses, mailbox="INBOX"):
    """('marketing'|'mixed'|'unclear', promo_share) for a set of senders.

    Advisory only — it can confirm "safe to leave", never "must keep". See the
    note above the thresholds for why.
    """
    if not addresses:
        return "unknown", 0.0
    from_clause = "from:(" + " OR ".join(addresses) + ")"
    total = len(gmail_search(conn, f"{from_clause}", mailbox=mailbox, readonly=True))
    if not total:
        return "unknown", 0.0
    promo = len(gmail_search(conn, f"{from_clause} category:promotions",
                             mailbox=mailbox, readonly=True))
    share = promo / total
    if share >= MARKETING_FLOOR:
        return "marketing", share
    if share <= LOW_PROMO_CEILING:
        return "unclear", share
    return "mixed", share


def quote(value):
    r"""Quote a string for the IMAP wire protocol.

    IMAP quoted strings escape only `\` and `"`. Getting this wrong is how a
    subject or label with a quote in it turns into a malformed command — and how
    a *label exclusion* silently stops matching, which is precisely the bug the
    Apps Script copy had with `Don't-Auto-Archive`.
    """
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


# ---------------------------------------------------------- modified UTF-7
# IMAP encodes non-ASCII in mailbox and label names as "modified UTF-7"
# (RFC 3501 §5.1.3): `Notes - Reçus` arrives as `Notes - Re&AOc-us`. Python ships
# no codec for it. Without this, accented labels display mangled AND a write
# aimed at one silently misses, because the name we send never matches.

def mutf7_decode(value):
    """modified UTF-7 → text."""
    out, i = [], 0
    while i < len(value):
        char = value[i]
        if char != "&":
            out.append(char)
            i += 1
            continue
        end = value.find("-", i + 1)
        if end == -1:                      # malformed; take it literally
            out.append(value[i:])
            break
        chunk = value[i + 1:end]
        if chunk == "":                    # `&-` is a literal ampersand
            out.append("&")
        else:
            b64 = chunk.replace(",", "/")
            b64 += "=" * (-len(b64) % 4)
            try:
                # validate=True matters: by default b64decode silently DISCARDS
                # characters outside the alphabet, so malformed input decodes to
                # empty string and the text vanishes instead of falling back.
                out.append(base64.b64decode(b64, validate=True).decode("utf-16-be"))
            except Exception:
                out.append(value[i:end + 1])
        i = end + 1
    return "".join(out)


def mutf7_encode(value):
    """text → modified UTF-7."""
    out, buf = [], []

    def flush():
        if not buf:
            return
        raw = "".join(buf).encode("utf-16-be")
        b64 = base64.b64encode(raw).decode("ascii").rstrip("=").replace("/", ",")
        out.append(f"&{b64}-")
        buf.clear()

    for char in value:
        if char == "&":
            flush()
            out.append("&-")
        elif 0x20 <= ord(char) <= 0x7E:
            flush()
            out.append(char)
        else:
            buf.append(char)
    flush()
    return "".join(out)


LABELS_RE = re.compile(rb"X-GM-LABELS \((?P<labels>.*?)\)")


def parse_labels(raw):
    r"""Label names out of an `X-GM-LABELS (...)` FETCH response.

    Gmail returns a space-separated list that mixes bare atoms (`Bills`),
    quoted strings when a name contains spaces (`"Auto-Archive-1w"`), and
    backslash-prefixed system labels (`\\Inbox`, `\\Important`). Splitting on
    whitespace alone would tear quoted names apart.
    """
    match = LABELS_RE.search(raw or b"")
    if not match:
        return []
    blob = match.group("labels").decode("utf-8", "replace")
    return [
        mutf7_decode(imap_unescape(
            token[1:-1] if token.startswith('"') and token.endswith('"') else token
        ))
        for token in re.findall(r'"[^"]*"|\S+', blob)
    ]


def imap_unescape(token):
    r"""Undo IMAP's `\` and `\"` escaping.

    Gmail returns system labels escaped — `\\Starred` on the wire for `\Starred` —
    so without this every system label reads with a doubled backslash. The
    `startswith("\\")` filters elsewhere still worked, which is exactly why this
    stayed invisible until a live round-trip printed a label name.
    """
    return token.replace('\\"', '"').replace("\\\\", "\\")
