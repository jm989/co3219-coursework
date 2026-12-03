-- Admin/migration connection only, AFTER application migrations.
-- Run with psql -X -v ON_ERROR_STOP=1 -f scripts/bootstrap_runtime_role.sql.
-- Credentials are intentionally separate: use psql's \password story_app.
BEGIN;
SELECT pg_advisory_xact_lock(3219, 2);
DO $$
DECLARE role_oid oid;
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'story_app') THEN
        CREATE ROLE story_app LOGIN NOINHERIT NOSUPERUSER NOCREATEDB
            NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    SELECT oid INTO role_oid FROM pg_roles WHERE rolname = 'story_app';
    IF EXISTS (SELECT FROM pg_roles WHERE oid = role_oid AND
        (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
         OR rolinherit OR NOT rolcanlogin))
       OR EXISTS (SELECT FROM pg_auth_members WHERE member = role_oid)
       OR EXISTS (SELECT FROM pg_namespace WHERE nspowner = role_oid)
       OR EXISTS (SELECT FROM pg_class WHERE relowner = role_oid)
       OR EXISTS (SELECT FROM pg_database WHERE datdba = role_oid) THEN
        RAISE EXCEPTION 'Existing story_app has unexpected privileges/ownership; inspect manually';
    END IF;
    IF has_database_privilege('story_app', current_database(), 'CREATE')
       OR has_schema_privilege('story_app', 'public', 'CREATE') THEN
        RAISE EXCEPTION 'story_app can create durable objects through existing grants; inspect manually';
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO story_app', current_database());
END $$;

-- Protect only the application's namespace; leave unrelated schemas unchanged.
REVOKE ALL ON SCHEMA storytelling FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA storytelling FROM PUBLIC;
REVOKE ALL ON SCHEMA storytelling FROM story_app;
REVOKE ALL ON ALL TABLES IN SCHEMA storytelling FROM story_app;
GRANT USAGE ON SCHEMA storytelling TO story_app;
GRANT SELECT, INSERT, UPDATE ON storytelling.stories, storytelling.rounds,
    storytelling.tasks TO story_app;
GRANT SELECT, INSERT ON storytelling.story_versions, storytelling.submissions,
    storytelling.proposals, storytelling.reviews, storytelling.task_leases, storytelling.round_events,
    storytelling.v2_generation_starts, storytelling.v2_results, storytelling.v2_events TO story_app;

-- No runtime access to schema_migrations; no DELETE/TRUNCATE/DDL privileges.
-- Future tables receive NO automatic grant. Review/reapply this explicit list
-- after adding migrations, using the same admin/migration owner as creation.
COMMIT;
