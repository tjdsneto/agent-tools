---
name: gmail
description: Review, archive, label and unsubscribe the person's Gmail, across one or more configured accounts, via the `gmail` CLI (IMAP + an app password), and govern their standing Apps Script auto-archive rules. Use when they want help going through the inbox, cleaning it up, listing or leaving newsletter subscriptions, checking whether an unsubscribed sender started sending again, or asks about auto-archive labels.
user-invocable: true
argument-hint: "[review | archive | label | unsubscribe | unsub-check | subscriptions]"
---

# gmail

Assisted inbox review. Command: `gmail` (same as `agt gmail`). Full docs and every hard-won gotcha: `modules/gmail/README.md` in agent-tools.

Auth is **IMAP + a Google app password** from 1Password, not OAuth: Gmail's API scopes are Google's *restricted* tier, and IMAP sidesteps that entirely.

## Home folder

Config and data live in `$AGT_GMAIL_HOME`, default `~/.config/agent-tools/gmail/`: `config.toml` (accounts, `op://` references, defaults), `data/` (journals, mutation log), and optionally the Apps Script source at `apps-script/auto-archive-emails/Code.gs`. If a command fails with "no config at …", the home is not set up: point the person at the README's config example. Do not create `config.toml` with guessed accounts.

The home folder may also hold the person's own notes, such as a `JOURNAL.md` of past cleanups and parked decisions. Read it when present, before proposing work that may already be decided or parked.

## The domain has two halves — do not mix them

| Half | Where | For |
|---|---|---|
| **Standing rules** | the person's Gmail Apps Script (source in the home folder when they keep it there) | Anything that should happen without being asked: `Auto-Archive-1d/-1w/-1m` track labels, and `SENDER_RULES` that tag a sender's mail automatically. Runs in Google, holds its own Gmail grant. |
| **Assisted review** | the `gmail` CLI | Anything needing a human decision: reviewing, bulk archiving, labelling, unsubscribing. |

**If it can be expressed as a rule, it belongs in the Apps Script**, not in a CLI invocation.

## Control model: propose → decide → execute

Never bulk-mutate the person's mail on your own initiative:

1. `gmail review` (or `gmail subscriptions`) → read the grouped output.
2. **Propose** groupings in chat: "these 12 look like newsletters — archive?"
3. Wait for the person to pick.
4. Execute with `--yes`, one sender or group at a time, so each gets its own audit entry.

Review is metadata-only by design (sender, subject, age, labels). **Do not pull message bodies into the transcript** unless the person asks about a specific message: it is their private mail.

## Accounts

- With several accounts, `[defaults].account` decides which mailbox a bare command touches. Any other account needs an explicit `--account <name>`. Never guess an account on a mutating command.
- A work account's app password may be deliberately short-lived: revoked after a cleanup and recreated on demand. Then an auth failure on `--account work` is the normal resting state, not a bug. Say so and point at <https://myaccount.google.com/apppasswords>; do not try to fix it.

## Journaling and the checks that are owed

- `data/unsubscribes.json`: one entry per unsubscribe attempt (sender, date, method, endpoint, result, message count at the time).
- `data/mutations.log`: every archive or label run, dry runs and refusals included.

**Owed check: `gmail unsub-check`.** Senders often "sneak back in after a while", and the journal exists to settle that with dates. Run it when subscriptions come up, before proposing a new unsubscribe batch, or when the person mentions a sender they thought they had left. When reporting it, say two things honestly:

- **One-click URLs are list-scoped.** Leaving one list is not leaving a sender, so continued mail is usually a *different list*, not a sender ignoring the unsubscribe.
- **`after:` is date-granular**, so a hit on the unsubscribe date itself is noise.

**Owed check: `gmail unsub-pending`.** Every unsubscribe that did not land, grouped by failure mode with the next thing to try. It regenerates `data/unsubscribes-pending.md` from the journal, so a sender that later unsubscribes drops off by itself. **Never hand-edit that note, and never keep a separate list of failures.**

| Mode | Meaning | Next step |
|---|---|---|
| `http-405` | declares one-click, then rejects POST | open the URL in a browser (GET) |
| `http-failed` | the POST failed | retry later, then browser |
| `http-no-oneclick` | an https link without one-click | open it in a browser |
| `mailto-only` | no https endpoint; **this tool never sends mail as the person** | they send the empty mail |
| `no-endpoint` | nothing usable in the header | link in the message body, or block |
| `ignored` | unsubscribed successfully but still sending | record a strike, do not report yet |

## Infringement ledger and escalation

`gmail unsub-check` records every resumption to `data/infringements.json`, one strike per (journal sender, actual sending address) per day, and classifies it:

- **IGNORED unsubscribe**: the same address is still sending after a successful unsubscribe.
- **new sending address**: the unsubscribe was list-scoped and the publisher moved the person to another list. Fix by unsubscribing that address.

**Do not report a sender on its first resumption. Record it. Report as spam only if it keeps coming back** (2 strikes; the summary line says when one qualifies). Reporting is manual in the Gmail UI; IMAP cannot do it.

Do **not** use `handled_senders()` to filter a sneak-back audit. It folds in the unsubscribe journal, so every unsubscribed sender excludes itself (the first version reported 0 resumptions where there were 11). Use `subscriptions.rule_senders()`, the Apps Script keeps only. That exclusion is still needed, or a bare-domain journal entry counts deliberately kept mail (say, sign-in alerts from an `account.` subdomain) as a sneak-back.

## Unsubscribe policy — the governing rule

**Unsubscribe from marketing and content subscriptions only. Never from account or transactional mail.** Receipts, login codes, statements, service notices and security alerts stay, even when 100% unread: unread is not the same as unwanted.

For anything that isn't clearly marketing, the move is **keep it and add `Auto-Archive-1m`** (plus a `SENDER_RULES` entry), not unsubscribe. That stops the clutter without risking anything irreplaceable.

What the tooling can and cannot tell you:

- `gmail subscriptions` reports a **% promotional** per publisher, from Gmail's own `category:promotions`. At 60% or more it says MARKETING: trustworthy, that is retail marketing.
- **A low score means UNCLEAR, never "transactional".** Gmail files individual-writer newsletters under *Updates*, so content newsletters can score 0%. `List-Id` and `Precedence` are usually absent, so no header rescues it. **Ask the person.**
- The one signal solid enough to act on alone is an **account or security-shaped address** (`security@`, `help@`, `billing@`, `no-reply@google.com`, …). `gmail unsubscribe` **refuses** those unless `--force`; `subscriptions` marks them `[!]`.

So: propose the clear MARKETING ones as cuts, name the UNCLEAR ones and ask, and never offer an account-shaped address as a cut at all.

## Safety rules — each was learned by getting it wrong

- **Archive is `UID MOVE` to `[Gmail]/All Mail`.** Never `-X-GM-LABELS (\Inbox)`: Gmail answers `OK` and changes nothing, which once reported "APPLIED to 898 messages" while zero moved. Never `\Deleted` + EXPUNGE: on Gmail that can mean Trash.
- **Never trust an IMAP `OK` as proof of effect. Re-count and verify.**
- **Archive, never delete.** Deleting also destroys the evidence needed to detect sneak-backs.
- **Archive is not undoable from the CLI**: IMAP UIDs are per mailbox, so the logged UIDs cannot restore a moved message. Say so before any large sweep.
- **The 500-message cap needs `--force`.** Prefer per-sender runs instead of forcing.
- **`Don't-Auto-Archive` is the opt-out**, honoured by both halves. If the person is about to add an Apps Script trigger and that label does not exist yet, get it created and their keepers tagged first: the first trigger run archives every tagged thread older than its window at once.
- **Archive with the group's ADDRESSES, never the bare domain**, unless a domain-wide sweep was explicitly approved. `from:<domain>` matches far more than the subscription group it came from (`from:google.com` once matched 699 messages against 9 reviewed). The cap only catches it above 500, so under that it passes silently. Take the addresses from `subscriptions --json`.
- **Dry run is the default.** Show the dry run before asking for approval.
- Gmail's IMAP **"Folder size limits"** setting silently truncates every count. `review` warns when a count lands on one of Gmail's limit values; if that fires, the fix is Gmail → Settings → Forwarding and POP/IMAP.
- Label names are **modified UTF-7** on the wire (`Notes - Reçus` → `Notes - Re&AOc-us`). Any new code touching labels must go through `mutf7_encode`/`mutf7_decode`, or writes silently miss.

## Commands

```
gmail probe [--account X]                       verify credential + IMAP + labels
gmail review [--days N] [--query Q] [--json]    metadata-only, grouped by sender
gmail archive <uids|--query Q> [--yes] [--force]
gmail label|unlabel <uids|--query Q> --label L [--yes]
gmail unsubscribe --from A [--from B] [--yes]   RFC 8058 one-click only, journalled
gmail subscriptions [--limit N] [--all]         bulk senders, handled ones hidden
gmail unsub-check                               sneak-back audit
gmail unsub-pending                             failed/manual unsubs + next steps (journal only)
gmail test                                      the test suite, no network
```

`gmail subscriptions` ranks bulk senders by unread volume and **hides senders already handled**: those in `unsubscribes.json`, those in the Apps Script's `SENDER_RULES`, and the domains in `[subscriptions].not_a_subscription_domains`. Repeated runs walk down the list. A good rhythm is "give me the next 10": the person names which to keep, the rest are cut (unsubscribe + archive), and the keeps get `Auto-Archive-1m` plus a `SENDER_RULES` entry.

Traps in this workflow, each hit for real:

- **`notifications@github.com` carries `List-Unsubscribe` but is not a newsletter**: unsubscribing would cut off PR and review notifications. Flagged in the output.
- **Utilities, carriers, banks and payment providers mix marketing with billing and service notices.** Don't unsubscribe one without asking. Before unsubscribing a sender the person has no relationship with, check its SPF/DKIM/DMARC: an unsubscribe POST to a *phishing* endpoint confirms a live address.
- **The same publication reappears under a new sender when it migrates platform.** That is a real mechanism behind "they sneak back in", and no unsubscribe of the old address prevents it.
- Senders can *lie about* one-click: some declare `List-Unsubscribe-Post` and then answer **HTTP 405** to a POST. Journalled as `ok: false`, so `unsub-pending` keeps surfacing it; the fix is a browser GET of the same URL.
