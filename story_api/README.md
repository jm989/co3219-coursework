# Persistent story API (issue #9)

Provisional implementation of the proposed revision
`2026-12-02-story-round-v1` in [the contract](../docs/worker-api-proposal.md).
Joint agreement is pending #7. Stores canonical stories, seed history, requests
and round receipts in PostgreSQL. No task execution or model calls yet (#10–#11).
Worker files and the isolated Story Workshop prototype are unchanged.

## Local startup

Use a separately provisioned local PostgreSQL 17 database. Apply every numbered
migration in order as its owner, then bootstrap the restricted role and set its
password with the interactive prompt (see root README). Do not run these steps
against cloud1 until a shared deployment window is agreed under #15.

```bash
for migration in migrations/[0-9]*.sql; do
  psql -X -v ON_ERROR_STOP=1 -f "$migration" || break
done
psql -X -v ON_ERROR_STOP=1 -f scripts/bootstrap_runtime_role.sql
psql -X -c '\password story_app'
python3.14 -m venv .venv
.venv/bin/python -m pip install -r story_api/requirements.txt
```

Check that each migration succeeded before running bootstrap/startup. All
migration files use psql-specific replay guards, not raw driver execution.
The API never migrates using its runtime connection. Supply standard libpq `PG*`
environment variables as in `.env.example`. Use `PGUSER=story_app`, a private
PGPASSFILE (mode 600) or private PGPASSWORD; there is no admin fallback. The
example file is documentation and is not automatically loaded.

From the repository root, after exporting those variables:

```bash
.venv/bin/python -m uvicorn story_api.app:app --host 127.0.0.1 --port 8000
```

In another local terminal:

```bash
curl -sS http://127.0.0.1:8000/ready
curl -sS http://127.0.0.1:8000/api/stories \
  -H 'Content-Type: application/json' \
  -d '{"title":"Station","content":"Two students enter.","facts":["One archive key exists."]}'
```

Copy the returned UUID, then set it locally in place of the example value:

```bash
story_id='REPLACE_WITH_RETURNED_UUID'
curl -sS "http://127.0.0.1:8000/api/stories/$story_id/rounds" \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: archive-round-1' \
  -d '{"prompt":"Find the archive."}'
curl -sS "http://127.0.0.1:8000/api/stories/$story_id/rounds"
```

Repeating the same round POST returns the same 202 receipt. A changed prompt
with the same key gets 409; a fresh key during an active round gets 409 story_busy.
GET returns current state; POST receipts always say queued. A queued round stays
queued in this slice. Story creation itself has no retry/idempotency guarantee.
The new API does not yet serve the prototype's frontend; #14 owns that adapter.
Private access control and deployment belong to #15; loopback is the local default.

## Validation

```bash
.venv/bin/python -m pip install -r story_api/requirements-dev.txt
.venv/bin/python -m pytest -q tests/api -p no:cacheprovider
python3 tests/database/run_local.py
```

Set POSTGRES_BIN to the PostgreSQL 17 bin directory on other systems; default
is Homebrew Apple Silicon's path. Tests create disposable private Unix-socket
clusters (SCRAM runtime login), launch actual loopback HTTP server processes,
and remove their data when finished. No Docker, model, SSH or K3s access is used.
Run as a regular user because PostgreSQL initdb rejects root. Concurrency tests
use two API processes with the same DB; process-restart tests preserve DB state.

No connection pool or auth service is introduced here. Each request uses one
short transaction and a connection with three-second connection/lock and
five-second statement timeouts. Database errors return sanitized 503 responses.
Per-story row locking serialises requests across API replicas. Immutable seed
history and round identity persist across restarts; no canonical state is cached.
Round events/error diagnostics remain empty/null pending durable coordinator work.
