-- Run with psql -X -v ON_ERROR_STOP=1 -f migrations/001_initial.sql.
-- Transactional and replay-safe; never edits the existing public.persistence_check.
BEGIN;
SELECT pg_advisory_xact_lock(3219, 1);
CREATE SCHEMA IF NOT EXISTS storytelling;
CREATE TABLE IF NOT EXISTS storytelling.schema_migrations (
    version integer PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
SELECT NOT EXISTS (
    SELECT 1 FROM storytelling.schema_migrations WHERE version = 1
) AS apply_migration \gset
\if :apply_migration
CREATE TABLE storytelling.stories (
    id uuid PRIMARY KEY,
    title text NOT NULL,
    content text NOT NULL DEFAULT '',
    facts jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(facts) = 'array'),
    version integer NOT NULL DEFAULT 0 CHECK (version >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE storytelling.rounds (
    id uuid PRIMARY KEY,
    story_id uuid NOT NULL REFERENCES storytelling.stories(id),
    base_version integer NOT NULL CHECK (base_version >= 0),
    request text NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','running','committed','rejected','stale','failed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE (id, story_id)
);
CREATE UNIQUE INDEX one_active_round_per_story ON storytelling.rounds(story_id)
    WHERE status IN ('pending','running');
CREATE TABLE storytelling.story_versions (
    story_id uuid NOT NULL REFERENCES storytelling.stories(id),
    version integer NOT NULL CHECK (version >= 0),
    content text NOT NULL,
    facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'array'),
    round_id uuid UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (story_id, version),
    FOREIGN KEY (round_id, story_id) REFERENCES storytelling.rounds(id, story_id)
);
CREATE TABLE storytelling.tasks (
    id uuid PRIMARY KEY,
    round_id uuid NOT NULL REFERENCES storytelling.rounds(id),
    type text NOT NULL CHECK (type IN ('propose','review')),
    base_version integer NOT NULL CHECK (base_version >= 0),
    context jsonb NOT NULL CHECK (jsonb_typeof(context) = 'object'),
    instructions text NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','leased','completed','cancelled','failed')),
    worker_id text,
    lease_id uuid,
    lease_expires_at timestamptz,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK (status <> 'leased' OR
        (worker_id IS NOT NULL AND lease_id IS NOT NULL AND lease_expires_at IS NOT NULL)),
    UNIQUE (id, round_id)
);
CREATE INDEX claimable_tasks ON storytelling.tasks(type, created_at)
    WHERE status IN ('pending','leased');
-- One unfinished lease per worker. Expired leases are released by the claim
-- transaction before assigning work; time-dependent predicates cannot be indexes.
CREATE UNIQUE INDEX one_lease_per_worker ON storytelling.tasks(worker_id)
    WHERE status = 'leased';
CREATE TABLE storytelling.submissions (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL UNIQUE REFERENCES storytelling.tasks(id),
    worker_id text NOT NULL,
    lease_id uuid NOT NULL,
    base_version integer NOT NULL CHECK (base_version >= 0),
    request_body jsonb NOT NULL CHECK (jsonb_typeof(request_body) = 'object'),
    acknowledgement jsonb NOT NULL CHECK (jsonb_typeof(acknowledgement) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, task_id)
);
CREATE TABLE storytelling.proposals (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL UNIQUE,
    round_id uuid NOT NULL,
    submission_id uuid NOT NULL UNIQUE,
    text text NOT NULL CHECK (length(text) BETWEEN 1 AND 8000),
    FOREIGN KEY (task_id, round_id) REFERENCES storytelling.tasks(id, round_id),
    FOREIGN KEY (submission_id, task_id) REFERENCES storytelling.submissions(id, task_id),
    UNIQUE (id, round_id)
);
ALTER TABLE storytelling.tasks ADD COLUMN proposal_id uuid;
ALTER TABLE storytelling.tasks ADD CONSTRAINT task_proposal_round
    FOREIGN KEY (proposal_id, round_id) REFERENCES storytelling.proposals(id, round_id);
ALTER TABLE storytelling.tasks ADD CONSTRAINT task_proposal_type
    CHECK ((type = 'review' AND proposal_id IS NOT NULL)
        OR (type = 'propose' AND proposal_id IS NULL));
CREATE TABLE storytelling.reviews (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL UNIQUE,
    round_id uuid NOT NULL,
    submission_id uuid NOT NULL UNIQUE,
    proposal_id uuid NOT NULL,
    decision text NOT NULL CHECK (decision IN ('approve','reject')),
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 2000),
    FOREIGN KEY (task_id, round_id) REFERENCES storytelling.tasks(id, round_id),
    FOREIGN KEY (submission_id, task_id) REFERENCES storytelling.submissions(id, task_id),
    FOREIGN KEY (proposal_id, round_id) REFERENCES storytelling.proposals(id, round_id)
);
INSERT INTO storytelling.schema_migrations(version) VALUES (1);
\endif
COMMIT;
