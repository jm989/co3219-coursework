#!/bin/sh
# Runs only in a named, coordinated admin Job after a verified private backup.
set -eu
umask 077
: "${STORY_RUNTIME_PASSWORD:?Runtime Secret is required}"
: "${PGHOST:?Database host is required}"
: "${PGDATABASE:?Database name is required}"
: "${PGUSER:?Migration login is required}"
MIGRATIONS_DIR=${MIGRATIONS_DIR:-/migrations}
BOOTSTRAP_FILE=${BOOTSTRAP_FILE:-/migration-tools/bootstrap_runtime_role.sql}
for migration in "$MIGRATIONS_DIR"/[0-9]*.sql; do
    psql -X -v ON_ERROR_STOP=1 -f "$migration"
done
psql -X -v ON_ERROR_STOP=1 -f "$BOOTSTRAP_FILE"
# No credentials in argv or echo output. Replay never rotates an existing password.
psql -X -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT pg_advisory_xact_lock(3219, 3);
\getenv runtime_password STORY_RUNTIME_PASSWORD
SELECT rolpassword IS NULL AS needs_password FROM pg_authid WHERE rolname='story_app' \gset
\if :needs_password
ALTER ROLE story_app PASSWORD :'runtime_password';
\endif
COMMIT;
SQL
# A mismatched existing Secret must fail, not silently rotate the role.
PGUSER=story_app PGPASSWORD="$STORY_RUNTIME_PASSWORD" psql -X -w -v ON_ERROR_STOP=1 -At -c 'SELECT current_user;'
