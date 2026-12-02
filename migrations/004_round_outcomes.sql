BEGIN;
SELECT pg_advisory_xact_lock(3219, 1);
SELECT NOT EXISTS (
    SELECT 1 FROM storytelling.schema_migrations WHERE version = 4
) AS apply_migration \gset
\if :apply_migration
ALTER TABLE storytelling.rounds ADD COLUMN outcome_code text,
    ADD COLUMN outcome_message text, ADD COLUMN last_checked_at timestamptz;
CREATE INDEX coordinator_scan ON storytelling.rounds(last_checked_at ASC NULLS FIRST,created_at,id)
    WHERE status IN ('pending','running');
CREATE TABLE storytelling.round_events (
    id uuid PRIMARY KEY,
    round_id uuid NOT NULL REFERENCES storytelling.rounds(id),
    kind text NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(round_id,kind)
);
INSERT INTO storytelling.schema_migrations(version) VALUES (4);
\endif
COMMIT;
