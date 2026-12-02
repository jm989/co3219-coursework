# Persistent story API (issue #9)

Provisional implementation of the proposed revision
`2026-12-02-story-round-v1` in [the contract](../docs/worker-api-proposal.md).
Joint agreement is pending #7. Stores canonical stories, seed history, requests
and round receipts in PostgreSQL. Task claims/results are provisionally implemented
for #10; task creation, scheduling and story commit remain #11. No model calls
run inside the API.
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

## Worker task protocol (provisional #10)

`POST /v1/tasks/claim` and `POST /v1/tasks/{task_id}/result` implement the existing
proposed wire shapes. Worker identities are nonblank, NUL-free text; proposal/review
strings retain whitespace and reject blank/NUL input. Wrong result type or proposal
reference maps to 422 invalid_request; a forged self-review assignment maps to
409 lease_mismatch. These implementation details remain subject to joint review.
The exact contract document under review in PR #25 is unchanged here.
Tasks are inserted by the future coordinator; there is no
public task-creation shortcut. HTTP tests seed tasks as an admin in the temporary
cluster only. Successful result receipts mean persisted results, not story commit.

Claims hold a transaction-scoped per-worker advisory lock and a story row lock,
then round/task locks. Results serialize the global submission ID, then use the
same story->round/task lock order. Future coordinator mutations must also lock
the story before its rounds/tasks. A claim locks at most one story; SKIP LOCKED
allows other stories to progress during contention. A transient 204 can therefore
mean no eligible unlocked work at that attempt; keep polling with jitter.

Repeat claims with a valid existing lease return that same lease without renewal.
A claim advertising incompatible capabilities returns empty 204 and preserves
the active lease, its expiration and attempt count. A later compatible request
replays that same lease. The worker can still complete the original assignment. Expired work gets a new
UUID and increments attempts; append-only task_leases preserves old identities so
old holders receive lease_expired while fabricated leases receive lease_mismatch.
After cleaning an obsolete/incompatible previous lease, a worker may receive 204
and obtain other work on its next poll. Model execution stays outside transactions.

Duplicate submissions compare the normalized UUID fields and exact validated
string values; JSON key order is irrelevant. Accepted receipts are stored in the
same transaction as proposal/review insertion and task completion. Accepted
submission replay is checked before current version, lease or task state. A
failed write/commit cannot return recorded. Runtime can SELECT/INSERT lease
history and cannot UPDATE/DELETE it. Apply migration 003 before rerunning grants. It backfills all current leased
rows, including expired ones, from schema 002. Historical issue timestamps are
derived from the earlier task creation time or expiry minus 300 seconds; lease
IDs, worker identities and exact expirations are preserved. Duplicate legacy
lease IDs fail the migration rather than discard history.

A canonical version change marks the obsolete round stale and cancels unfinished
work, committing that cancellation before returning 409. An incorrect submitted
version while canonical state is still valid returns 409 without cancelling the
healthy round. Independent review excludes the proposal author at claim and
result time. An independent review process ID is required; this internal protocol
still relies on private network access, not a complete worker authentication layer.

Run `python -m pytest -q tests/api/test_tasks.py -p no:cacheprovider` for the task
suite alone. Includes two-process races, expiry/reclaim, restart, rollback,
self-review/stale rejection and a real worker transport behind a loopback proxy
that drops the first accepted result acknowledgement. Fixed generation is called
once; the retry reuses the identical bytes and produces one durable result.
No live Ollama, worker deployment or coordinator execution is established by it.
