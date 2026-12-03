BEGIN;
SELECT pg_advisory_xact_lock(3219, 1);
SELECT NOT EXISTS (SELECT 1 FROM storytelling.schema_migrations WHERE version=5) AS apply_migration \gset
\if :apply_migration
ALTER TABLE storytelling.rounds ADD COLUMN workflow text NOT NULL DEFAULT 'v1' CHECK (workflow IN ('v1','three-role-v2')), ADD COLUMN deadline timestamptz;
ALTER TABLE storytelling.rounds ADD CONSTRAINT v2_deadline CHECK (workflow='v1' OR deadline IS NOT NULL);
ALTER TABLE storytelling.tasks DROP CONSTRAINT tasks_type_check;
ALTER TABLE storytelling.tasks DROP CONSTRAINT task_proposal_type;
ALTER TABLE storytelling.tasks ADD COLUMN stage_key text, ADD COLUMN required_capability text, ADD COLUMN stage_input jsonb;
ALTER TABLE storytelling.tasks ADD CONSTRAINT task_type_workflow CHECK ((type IN ('propose','review') AND stage_key IS NULL AND ((type='review' AND proposal_id IS NOT NULL) OR (type='propose' AND proposal_id IS NULL))) OR (type='v2' AND stage_key IS NOT NULL AND required_capability IS NOT NULL AND stage_input IS NOT NULL AND proposal_id IS NULL));
CREATE UNIQUE INDEX v2_stage_per_round ON storytelling.tasks(round_id,stage_key) WHERE stage_key IS NOT NULL;
CREATE TABLE storytelling.v2_generation_starts (lease_id uuid PRIMARY KEY REFERENCES storytelling.task_leases(id), task_id uuid NOT NULL REFERENCES storytelling.tasks(id), worker_id text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE storytelling.v2_results (id uuid PRIMARY KEY, task_id uuid NOT NULL UNIQUE REFERENCES storytelling.tasks(id), round_id uuid NOT NULL REFERENCES storytelling.rounds(id), submission_id uuid NOT NULL UNIQUE REFERENCES storytelling.submissions(id), stage_key text NOT NULL, worker_id text NOT NULL, result jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE storytelling.v2_events (id uuid PRIMARY KEY, round_id uuid NOT NULL REFERENCES storytelling.rounds(id), stage_key text NOT NULL, attempt integer NOT NULL CHECK(attempt>=0), kind text NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(round_id,stage_key,attempt,kind));
INSERT INTO storytelling.schema_migrations(version) VALUES (5);
\endif
COMMIT;
