# Persistent story API (issue #9)

Implements the approved `2026-12-02-story-round-v1` baseline, confirmed in
PRs #25/#27. Coordinator execution/audits were independently reviewed and merged in PR #28;
backend deployment preparation was reviewed and merged in PR #29. Stores canonical stories, immutable history, requests, leases and
agent results in PostgreSQL. No model calls run inside the API/coordinator.
Worker runtime and isolated Story Workshop prototype files are unchanged.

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
GET returns current state; POST receipts always say queued. A queued round waits for the coordinator process described below. Story creation itself has no retry/idempotency guarantee.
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
Round events/error diagnostics are populated by persisted transitions; see below.

## Worker task protocol

`POST /v1/tasks/claim` and `POST /v1/tasks/{task_id}/result` implement the existing
approved wire shapes. Worker identities are nonblank, NUL-free text; proposal/review
strings retain whitespace and reject blank/NUL input. Wrong result type or proposal
reference maps to 422 invalid_request; a forged self-review assignment maps to
409 lease_mismatch. The PR #27 corrections were approved at b3a43ec.
Tasks are inserted by the coordinator; there is no
public task-creation shortcut. HTTP tests seed tasks as an admin in the temporary
cluster only. Successful result receipts mean persisted results, not story commit.

Claims hold a transaction-scoped per-worker advisory lock and a story row lock,
then round/task locks. Results serialize the global submission ID, then use the
same story->round/task lock order. Coordinator mutations also lock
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
Those task-only tests establish no live Ollama or worker deployment result.

## Durable coordinator and one local synthetic round

After applying migration 004 and rerunning bootstrap, use the same private PG*
runtime environment as the API. In a second terminal from the repository root:

```bash
.venv/bin/python -m story_api.coordinator
```

The process scans batches of at most 32 pending/running rounds every 0.5 seconds.
Each step commits separately, and persisted last_checked_at rotates waiting
rounds fairly through bounded batches. A busy story is skipped before consuming a batch slot. Selection retains the
story lock through the step, and a round is visited at most once per batch. Use --batch-size (1–1000) and --interval (minimum 0.05 seconds) for local
experiments. --once processes one batch and exits; --round UUID processes one
specified round once, returning its saved outcome even after completion.
No public commit endpoint is introduced.

With a separate local test database/queue, run in a third terminal:

```bash
.venv/bin/python -m story_api.fake_round --api http://127.0.0.1:8000
```

This uses shared seed/proposal/review JSON fixtures and the existing worker
transport with fixed generation, without Ollama. It creates a synthetic story,
submits its request, acts as two independent process identities, waits for the
coordinator and verifies one accepted passage at version 1 with unchanged facts.
It prints synthetic story/round IDs and persisted audit events. Run from the
repository checkout so fixture files and worker modules are available. It writes
test stories and requires an isolated queue; it is not a live model demonstration.

Each round has one proposal task and one independent review task. A proposal
uses a saved version snapshot; its approved passage is appended with one blank
line. Coordinator rechecks saved approval, worker independence and canonical
version while holding the story lock, then updates canonical state, inserts
immutable version history and completes the round in one transaction. Terminal
step replay never appends again. Missing/corrupt snapshot or inconsistent task
state is recorded as failed; rejection/stale state leaves current canonical text
intact. A 15-minute round deadline cancels unfinished tasks and releases leases.
There is no model work while any database locks are held.

Round GET/list retain their approved fields. Each response uses one read-only
REPEATABLE READ transaction, so metadata/version/events share a database snapshot
when a coordinator commits concurrently. Write transactions remain READ COMMITTED. Events now contain id,kind,payload,
created_at, with UTC timestamps and task/proposal/review/submission identifiers.
Kinds are proposal_requested, proposal_recorded, review_requested, review_recorded
and round_committed/rejected/stale/failed. Error is null on success or a sanitized
terminal explanation. Runtime can only SELECT/INSERT the event audit table.
A late task cannot overwrite an existing terminal round outcome.

Validation command remains `python -m pytest -q tests/api -p no:cacheprovider`.
Coordinator tests launch actual API/coordinator/fake-worker processes, restart
between stages, race coordinators and terminate a temporary database transaction
just before commit to verify rollback and recovery. Migration/security/backup
tests include event audit preservation. They do not use shared K3s resources.

This is the first proposal/review slice. Full three-role scheduling, synthesis
and bounded refinement remain separate integration work, alongside further access
control and real-model cross-node evaluation. ARM64 build and initial cloud1
backend deployment passed the guided checks recorded in the setup log; a live
worker-driven proposal/review round remains pending.
There is no database/storage/control-plane high-availability claim.


## Backend packaging preparation

Issue #15 preparation is in [k8s/backend/README.md](../k8s/backend/README.md):
nonroot image recipe, hashed Linux ARM64 dependency lock, private runtime
Deployments/Service, explicit admin migration Job, nonsecret rendering, preflight,
backup and data-preserving rollback. These files are accompanied by actual local
build and user-reported live server validation, migration, rollout and private
story persistence evidence in docs/coursework-setup-log.md. Remaining task/model
integration checks are tracked under #15/#16/#17. API and coordinator readiness share the
same runtime-role/schema checks through `python -m story_api.readiness`.

## Evaluation preparation

The [evaluation runner](../docs/evaluation-runner.md) drives bounded concurrent
fresh-story rounds, retains failures and timings, and optionally verifies SQL
history/leases and collects read-only resource samples. Local fixture evidence
is separate from coordinated live-model and failure experiments (#18/#19).
