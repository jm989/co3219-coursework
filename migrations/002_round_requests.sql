-- Apply after 001 with psql -X -v ON_ERROR_STOP=1.
BEGIN;
SELECT pg_advisory_xact_lock(3219, 1);
SELECT NOT EXISTS (
    SELECT 1 FROM storytelling.schema_migrations WHERE version = 2
) AS apply_migration \gset
\if :apply_migration
ALTER TABLE storytelling.rounds
    ADD COLUMN request_key text,
    ADD COLUMN request_payload jsonb,
    ADD CONSTRAINT round_request_identity CHECK (
        (request_key IS NULL AND request_payload IS NULL) OR
        (request_key IS NOT NULL AND length(request_key) BETWEEN 1 AND 128
         AND request_payload IS NOT NULL AND jsonb_typeof(request_payload) = 'object')
    );
CREATE UNIQUE INDEX round_request_key ON storytelling.rounds(story_id, request_key)
    WHERE request_key IS NOT NULL;
INSERT INTO storytelling.schema_migrations(version) VALUES (2);
\endif
COMMIT;
