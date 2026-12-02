-- Append-only lease history distinguishes superseded leases from fabricated IDs.
BEGIN;
SELECT pg_advisory_xact_lock(3219, 1);
SELECT NOT EXISTS (
    SELECT 1 FROM storytelling.schema_migrations WHERE version = 3
) AS apply_migration \gset
\if :apply_migration
CREATE TABLE storytelling.task_leases (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL REFERENCES storytelling.tasks(id),
    worker_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at)
);
-- Schema 002 may already contain issued leases. Preserve their identities,
-- including expired leases, before claimers can overwrite the current task row.
-- Exact issue time was not stored: derive a conservative historical timestamp.
INSERT INTO storytelling.task_leases(id,task_id,worker_id,created_at,expires_at)
SELECT lease_id,id,worker_id,
       LEAST(created_at,lease_expires_at - interval '300 seconds'),lease_expires_at
FROM storytelling.tasks WHERE status='leased';
CREATE INDEX task_lease_history ON storytelling.task_leases(task_id);
INSERT INTO storytelling.schema_migrations(version) VALUES (3);
\endif
COMMIT;
