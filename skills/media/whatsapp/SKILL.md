---
name: whatsapp
description: Read Tiago's personal WhatsApp on this Mac — find a contact or chat, search messages, list a chat's history, and locate a chat's photos, PDFs and voice notes on disk. Two modes. The `wacli` CLI (a linked device with its own local store, `~/.wacli`) for contacts, chats, message search and sync. The WhatsApp Desktop app's own data directory (`~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/`, `ChatStorage.sqlite` + `Message/Media/`) for history and media wacli never synced, and for opening a file with the file tools. Use when a task needs "what did X send me", "find the comprovante/boleto/photo in chat Y", or a contact's number/JID. Not for Construfic export zips (obra-records' own skills) and not for sending without Tiago's explicit ask.
user-invocable: true
---

# whatsapp — Tiago's WhatsApp, two ways in

Two read surfaces already work on this Mac. Pick by what you need:

| Need | Mode |
|---|---|
| Find a contact, their number or JID | `wacli` |
| Search message text across chats, filter by chat/sender/date/media type | `wacli` |
| Messages newer than wacli's last sync | `wacli sync --once` first, then `wacli` |
| History from before wacli was linked, or a chat wacli has thin coverage of | Desktop directory |
| The actual file of a photo/PDF/audio someone sent, to open or copy | Desktop directory (or `wacli media download`) |

A JID is WhatsApp's address for a chat: `<phone>@s.whatsapp.net` for a person,
`<id>@g.us` for a group, `<id>@lid` for a privacy-masked contact id.

**Read only, by default.** Sending, editing, deleting, marking read, muting and
the like all touch Tiago's real account and reach other people. Do none of it
unless Tiago asked for that exact action in this conversation. Run read
commands with `--read-only` (or `WACLI_READONLY=1`), which makes wacli refuse
anything that writes.

## Mode 1 — `wacli` CLI

`wacli` is on `PATH` (today `~/.local/bin/wacli`). This skill does not install
or update it. Its store is `~/.wacli` (`wacli.db` messages/contacts,
`session.db` the linked-device auth, `LOCK`). Docs: `wacli docs`, or
`wacli <command> --help`.

### First: is it healthy?

```bash
wacli --read-only doctor
```

Look at `AUTHENTICATED` (must be `true`), `SESSION_REVOKED` (must be `false`),
`LOCKED` (another wacli is running if `true`) and `LAST_SYNC` (how stale the
local copy is). If `wacli` is not found, or auth/store is missing or revoked,
stop and tell Tiago: re-linking (`wacli auth`) shows a QR code he has to scan
on his phone. Do not run `wacli auth` yourself.

### Common commands

Add `--json` for machine-readable output (`{"success":…,"data":…}`); add
`--full` to stop table truncation.

```bash
# contacts: name → phone + JID
wacli --read-only contacts search "Maria"
wacli --read-only contacts show <jid-or-phone>

# chats
wacli --read-only chats list --query "<chat name>"
wacli --read-only chats list --unread

# search message text (FTS5 full-text search; give it a non-empty query)
wacli --read-only messages search "comprovante" --after 2026-11-01
wacli --read-only messages search "pix" --chat "<number, JID or exact name>" --context-before 2 --context-after 2
wacli --read-only messages search "boleto" --chat <jid> --has-media --type document

# a chat's history, newest first (--asc for oldest first)
wacli --read-only messages list --chat <jid> --limit 100
wacli --read-only messages list --chat <jid> --after 2026-11-01 --from-them

# one message and what surrounds it
wacli --read-only messages show <msg-id>
wacli --read-only messages context <msg-id>

# how much of each chat is in the local store
wacli --read-only history coverage
```

Results are paginated: when there are more, wacli prints a `--cursor …` line.
Repeat the same command with the same filters plus that cursor.

### Bringing the local copy up to date

`sync` connects as the linked device and pulls new messages into `~/.wacli`.
It writes only the local store, not the account, but it takes the store lock,
so run it without `--read-only`:

```bash
wacli sync --once              # sync until idle (30s default), then exit
wacli sync --once --refresh-contacts
```

Never run plain `wacli sync` in a tool call: it follows forever by default.
Older history for one chat: `wacli history backfill` asks the phone for it
(the phone must be online).

### Media through wacli

```bash
wacli media download --chat <jid> --id <msg-id> --output ./tmp/
```

Media links expire; a 403/404/410 means the phone has to re-upload it
(`--retry-on-phone`, which is a write). For old media the Desktop directory
below usually already has the file.

## Mode 2 — WhatsApp Desktop data directory

The Mac WhatsApp app keeps its full local history here:

```
~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/
  ChatStorage.sqlite        # chats + messages (Core Data SQLite, ~160 MB) + -wal/-shm
  Message/Media/<jid>/…     # sent and received files (~13 GB)
```

### Access: Full Disk Access, not sudo

macOS privacy protection (TCC) guards Group Containers. Without Full Disk
Access every read fails with `Operation not permitted`, even as root, so
`sudo` does not help; never ask for it. The app that runs the shell needs
Full Disk Access: Cursor, Terminal/iTerm, or Claude, whichever this session
runs in. Tiago grants it in System Settings › Privacy & Security › Full Disk
Access, then restarts that app. You can open the pane for him:

```bash
open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
```

If `ls` on the directory fails, say so and fall back to `wacli`; do not keep
retrying.

### Query a copy, never the live database

WhatsApp holds the database open. Copy it with its write-ahead log, then
query the copy. The copy is Tiago's whole private chat history: make it
readable by him alone (`umask 077`) and delete it when you are done.

```bash
WA="$HOME/Library/Group Containers/group.net.whatsapp.WhatsApp.shared"
umask 077
cp -f "$WA/ChatStorage.sqlite"     /tmp/wa-ChatStorage.sqlite
cp -f "$WA/ChatStorage.sqlite-wal" /tmp/wa-ChatStorage.sqlite-wal 2>/dev/null || true
cp -f "$WA/ChatStorage.sqlite-shm" /tmp/wa-ChatStorage.sqlite-shm 2>/dev/null || true
```

When the task is finished, remove all three copies:

```bash
rm -f /tmp/wa-ChatStorage.sqlite /tmp/wa-ChatStorage.sqlite-wal /tmp/wa-ChatStorage.sqlite-shm
```

Never write to anything under `$WA`.

### Tables you need

Core Data names everything with a `Z` prefix; `Z_PK` is the row id.

- `ZWACHATSESSION`: one row per chat. `ZPARTNERNAME` (display name),
  `ZCONTACTJID`, `ZLASTMESSAGEDATE`, `ZLASTMESSAGETEXT`, `ZMESSAGECOUNTER`.
- `ZWAMESSAGE`: one row per message. `ZCHATSESSION` (→ chat `Z_PK`),
  `ZMESSAGEDATE`, `ZISFROMME`, `ZTEXT`, `ZMESSAGETYPE`, `ZMEDIAITEM`
  (→ media `Z_PK`, null when no attachment).
- `ZWAMEDIAITEM`: one row per attachment. `ZMEDIALOCALPATH` (path of the file
  on disk), `ZTITLE`, `ZFILESIZE`.

Dates are seconds since 2001-01-01 (Apple's epoch): add `978307200` to get
Unix time, e.g. `datetime(ZMESSAGEDATE+978307200,'unixepoch','localtime')`.

```bash
sqlite3 /tmp/wa-ChatStorage.sqlite <<'SQL'
.mode column
.headers on
-- find the chat
SELECT Z_PK, ZPARTNERNAME, ZCONTACTJID,
       datetime(ZLASTMESSAGEDATE+978307200,'unixepoch','localtime') AS last_msg
FROM ZWACHATSESSION
WHERE ZPARTNERNAME LIKE '%Maria%'
ORDER BY ZLASTMESSAGEDATE DESC LIMIT 20;
SQL
```

### Locate a chat's media on disk

With the chat's `Z_PK` from the query above:

```bash
sqlite3 /tmp/wa-ChatStorage.sqlite <<'SQL'
.mode column
.headers on
SELECT datetime(m.ZMESSAGEDATE+978307200,'unixepoch','localtime') AS dt,
       m.ZISFROMME, substr(m.ZTEXT,1,60) AS text,
       mi.ZMEDIALOCALPATH, mi.ZTITLE, mi.ZFILESIZE
FROM ZWAMESSAGE m
JOIN ZWAMEDIAITEM mi ON mi.Z_PK = m.ZMEDIAITEM
WHERE m.ZCHATSESSION = <chat Z_PK>
ORDER BY m.ZMESSAGEDATE DESC LIMIT 30;
SQL
```

`ZMEDIALOCALPATH` is a relative path. Resolve it under `$WA/Message/` first,
then under `$WA/`, and use whichever exists (`ls` it; don't assume). The
shape of a file seen on this Mac:

```
$WA/Message/Media/<jid>/1/8/<uuid>.jpg
```

The folder is the chat's JID, then two hashed sub-folders, then a UUID file
name; `ZTITLE` holds the original name of a document. If a row's path does
not exist on disk, the app never downloaded that file: try
`wacli media download`, or ask Tiago to open the chat in the app.

Copy a file out before handing it to another tool (`cp -f "$WA/Message/…"
./tmp/`), so nothing reads from or writes into the container.

## Out of scope

- Construfic chat **export** zips (`_chat.txt` + attachments): obra-records
  has its own `weekly-whatsapp-chat` / import skills.
- Installing, upgrading or re-linking wacli: Tiago's call.
