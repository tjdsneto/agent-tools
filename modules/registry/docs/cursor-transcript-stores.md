# Cursor transcript stores

Cursor does not keep one transcript per conversation id. The id locates history only in the store that surface wrote. A later same-id file in another store can be a resume turn.

This is the map measured on this machine. Tools that search jsonl open the jsonl stores. Tools that cannot open a store say so.

| Store | Who writes it | Path | Jsonl tools |
|---|---|---|---|
| Classic jsonl | Classic window chat | `~/.cursor/projects/<workspace>/agent-transcripts/<id>/<id>.jsonl` | open |
| Agents jsonl | Agents / Glass / Grok Build | `~/.grok/agent-host-daemon/projects/<workspace>/agent-transcripts/<id>/<id>.jsonl` | open |
| CLI jsonl | CLI chat, plus a later resume of another surface | same shape as classic jsonl | open when the recorded kind is `cli` |
| CLI chats sqlite | CLI chat | `~/.cursor/chats/<workspace-hash>/<id>/store.db` and `meta.json` | do not open; say so |
| Grok session sqlite | Classic and Agents window chats | `~/.grok/agent-host-daemon/sessions/<id>/session.sqlite` and `meta.json` | do not open; say so |
| Composer database | Classic (and later IDE reopen) | `~/Library/Application Support/Cursor/User/globalStorage/state.vscdb` (`composerData:<id>`, lookup by key only; never scan values) | do not open; say so |

`agt sessions transcript <id>` opens the jsonl for the recorded kind and prints that path. Unknown kind does not guess.

`~/.cursor/agents` existed on this machine and was empty. It is not a transcript store.
