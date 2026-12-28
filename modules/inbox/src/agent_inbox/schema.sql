CREATE TABLE IF NOT EXISTS entries (
    id            text PRIMARY KEY,
    kind          text NOT NULL CHECK (kind IN ('ask', 'post')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    engine        text,
    model         text,
    session_id    text,
    cwd           text,
    project       text,
    script        text,
    priority      text NOT NULL CHECK (priority IN ('urgent', 'normal', 'low')),
    mode          text CHECK (mode IN ('wait', 'resume')),
    title         text NOT NULL,
    summary       text,
    context       text,
    detail        text,
    html          text,
    control       jsonb,
    source        jsonb,
    expires_at    timestamptz,
    state         text NOT NULL CHECK (state IN (
                      'open', 'answered', 'delivered', 'expired', 'withdrawn', 'superseded', 'undelivered',
                      'unread', 'read', 'archived')),
    answer        jsonb,
    waiter_pid    integer,
    delivery      jsonb NOT NULL DEFAULT '{}'::jsonb,
    telegram_card jsonb,
    topic_path    jsonb,
    asker_identity jsonb,
    improve       jsonb NOT NULL DEFAULT '{}'::jsonb,
    superseded_by text REFERENCES entries (id),
    blocker       text,
    post_class    text NOT NULL DEFAULT 'report'
                  CHECK (post_class = 'report' OR (post_class = 'activity' AND kind = 'post' AND state <> 'unread')),
    change        jsonb,
    links         jsonb,
    digest        text,
    picture       text CHECK (picture IN ('asked'))
);

CREATE INDEX IF NOT EXISTS entries_state ON entries (state);
CREATE INDEX IF NOT EXISTS entries_project ON entries (project);
CREATE INDEX IF NOT EXISTS entries_session ON entries (session_id);
CREATE INDEX IF NOT EXISTS entries_topic ON entries ((topic_path->-1->>'id'));
CREATE INDEX IF NOT EXISTS entries_blocker ON entries (blocker) WHERE blocker IS NOT NULL;

CREATE TABLE IF NOT EXISTS events (
    seq      bigserial PRIMARY KEY,
    entry_id text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
    at       timestamptz NOT NULL DEFAULT now(),
    type     text NOT NULL CHECK (type IN ('answer', 'followup', 'reply', 'revise', 'state', 'update')),
    via      text,
    body     jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS events_entry ON events (entry_id, seq);

-- One channel for every change. TG_ARGV[0] names the column holding the entry id,
-- so one function serves both tables without referencing a field the row lacks.
CREATE OR REPLACE FUNCTION agent_inbox_notify() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify(
        'agent_inbox',
        json_build_object('table', TG_TABLE_NAME, 'id', to_jsonb(NEW) ->> TG_ARGV[0])::text
    );
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER entries_notify AFTER INSERT OR UPDATE ON entries
    FOR EACH ROW EXECUTE FUNCTION agent_inbox_notify('id');

CREATE OR REPLACE TRIGGER events_notify AFTER INSERT ON events
    FOR EACH ROW EXECUTE FUNCTION agent_inbox_notify('entry_id');

CREATE TABLE IF NOT EXISTS ops (
    key   text PRIMARY KEY,
    value jsonb NOT NULL
);

-- Next number to give in each project. Asks and posts share the counter.
CREATE TABLE IF NOT EXISTS id_counters (
    code    text PRIMARY KEY,
    next_n  integer NOT NULL CHECK (next_n >= 1)
);

-- Old `ib-xxxx` ids keep resolving after the one-time renumber.
CREATE TABLE IF NOT EXISTS entry_aliases (
    old_id    text PRIMARY KEY,
    entry_id  text NOT NULL REFERENCES entries (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS entry_aliases_entry ON entry_aliases (entry_id);

-- Line comments on a change under review, kept while the question is open. Not an event and with
-- no notify trigger: a saved draft must not reload the page it was typed on, or wake the asker.
-- whole: made on the branch's whole diff (commit_sha is then its head), not on one commit's.
CREATE TABLE IF NOT EXISTS change_comments (
    id         bigserial PRIMARY KEY,
    entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    path       text NOT NULL,
    side       text NOT NULL CHECK (side IN ('old', 'new')),
    start_line integer NOT NULL CHECK (start_line >= 1),
    end_line   integer NOT NULL CHECK (end_line >= start_line),
    commit_sha text NOT NULL,
    whole      boolean NOT NULL,
    body       text NOT NULL
);

CREATE INDEX IF NOT EXISTS change_comments_entry ON change_comments (entry_id, id);

-- Thumbs up or down on an entry's summary, one per summary text, with that text. Not an event and with
-- no notify trigger: it is for later skill work and never reaches the asker.
CREATE TABLE IF NOT EXISTS summary_ratings (
    id         bigserial PRIMARY KEY,
    entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    rating     text NOT NULL CHECK (rating IN ('up', 'down')),
    summary    text NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS summary_ratings_text ON summary_ratings (entry_id, md5(summary));
