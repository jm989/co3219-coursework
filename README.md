# CO3219 distributed storytelling coursework

The system is designed to run the storytelling application on K3s across `cloud1`, `cloud2`, and `cloud3`. PostgreSQL stores versioned story state. A coordinator assigns proposal and review tasks to workers.

## Current implementation

- `k8s/postgres.yaml` defines the PostgreSQL StatefulSet and internal Services. The existing deployment on `cloud1` passed a pod replacement persistence test.
- Story/round and leased-task APIs are approved and merged through PRs #25/#27.
- The [durable coordinator and synthetic round runner](story_api/README.md) are locally tested, independently reviewed and merged through PR #28.
- Backend packaging was reviewed through PR #29. The Linux ARM64 image is built and imported on cloud1; guided live terminal evidence confirms four migrations, restricted login, API/coordinator rollout, private readiness and PostgreSQL-backed story creation/readback. Evidence and limits are in the setup log. The first real cross-node model round remains pending.
- [Bounded worker scaling](k8s/scaler/README.md) is implemented for local verification under #19: durable queue sampling, explicit bounds/cooldown, observe-only default, singleton control and named-target RBAC. Its image build, agreed worker target, shared apply and live measurements remain pending.

On `jayden/story-api`, `migrations/001_initial.sql` provides a transactional,
replay-safe first schema for stories, versions, rounds, leases and agent results.
Local HTTP tests exercise the schema through the persistent API; guided shared deployment and an initial story persistence check passed on 3 December. The worker/story baseline was approved through PRs #25/#27; see its recorded
revision and remaining coordinator/role/deployment limits.

## Local migration tests

Install PostgreSQL 17 (`brew install postgresql@17` on macOS), then run:

```bash
python3 tests/database/run_local.py
```

The runner starts an isolated temporary PostgreSQL cluster with a private Unix
socket and no TCP listener, applies the migration twice, checks key constraints
and version-checked updates, then stops it and removes the temporary data.
It does not connect to Kubernetes or change the shared database. Set
`POSTGRES_BIN` to your PostgreSQL binary directory on other systems.
These database tests do not verify the worker protocol. Separate HTTP integration
tests in `tests/api` verify story/round concurrency and process restart; see
[API instructions](story_api/README.md).
Runtime role permissions and an isolated backup/restore test are implemented
as described below. Task claims/results have provisional local HTTP coverage; coordinator commit
transactions have separate local coverage and independent review through merged PR #28. Do not deploy this branch's migration
to the shared database before coordinating the change.

## Database runtime role and local backup verification

Issue [#8](https://github.com/jm989/co3219-coursework/issues/8) separates the
database owner/migration connection from the API's `story_app` login. Run the
existing local test command above to verify migration replay, SCRAM login with
a generated test password, permission denials, transaction rollback, and a
custom-format backup restored to a separate database with matching table data.
The test is isolated and does not need a live model, worker, or K3s credentials.

`scripts/bootstrap_runtime_role.sql` runs **after** migrations, using the same
database owner/admin connection. It creates `story_app` if absent, rejects an
unexpected privileged/owning existing role, and applies explicit grants:

| Tables | Runtime privileges |
| --- | --- |
| stories, rounds, tasks | SELECT, INSERT, UPDATE |
| story_versions, submissions, proposals, reviews, task_leases, round_events | SELECT, INSERT |
| schema_migrations and unrelated tables | None |

Runtime has schema USAGE, not CREATE, and no DELETE/TRUNCATE/table ownership.
History/audit rows are append-only to this login. Future tables are deliberately
not auto-granted: the migration owner must review explicit grants after each
schema change and rerun the bootstrap. This script does not enforce narrative
acceptance, version checks or every cross-table invariant; API transactions own
those rules. Migration/admin users retain maintenance powers.

For a **local or separately authorised** target, configure PostgreSQL's standard
`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and private `PGPASSFILE` outside Git.
An admin/migration connection applies:

```bash
psql -X -v ON_ERROR_STOP=1 -f migrations/001_initial.sql
psql -X -v ON_ERROR_STOP=1 -f migrations/002_round_requests.sql
psql -X -v ON_ERROR_STOP=1 -f migrations/003_task_leases.sql
psql -X -v ON_ERROR_STOP=1 -f migrations/004_round_outcomes.sql
psql -X -v ON_ERROR_STOP=1 -f scripts/bootstrap_runtime_role.sql
psql -X -c '\password story_app'
```

The final command securely prompts for the new runtime password locally. Run it
only for initial provisioning or explicitly coordinated rotation; the bootstrap
itself never sets, prints or changes a password. Do not use the existing admin
password for the runtime role. In K3s, retain existing `postgres-credentials`
key `POSTGRES_PASSWORD` for admin/migration setup. The API Secret name is
`story-api-database`, key `PGPASSWORD` for the separate `story_app` credential.
Nonsecret runtime settings: `PGHOST=postgres.storytelling.svc.cluster.local`,
`PGPORT=5432`, `PGDATABASE=storytelling`, `PGUSER=story_app`.
Jayden created and wired this runtime Secret during the coordinated cloud1 deployment; values remain outside Git. Its creation and actual runtime login checks are recorded in the setup log.
Readiness must use runtime credentials; it must not fall back to admin/demo mode.

Backup/restore template (PostgreSQL 17 tools, trusted own backup):

```bash
umask 077
pg_dump --format=custom --file=/private/backup/location/storytelling.dump
createdb co3219_restore_check
pg_restore --exit-on-error --single-transaction --no-owner \
  --dbname=co3219_restore_check /private/backup/location/storytelling.dump
```

Choose a new backup filename and an unused restore database name. `PGDATABASE`
selects the source for pg_dump; explicit restore target prevents overwriting it.
The directory must exist, be private and be outside Git. Never use the live
database as the restore target. Compare story text, facts, versions and audit
rows, then test restricted-role reads and history-change denial on the restore.
The automated test performs those comparisons for all existing tables and
preserves the legacy public.persistence_check row.

`pg_dump` contains database objects, not global roles/passwords. This tested
same-cluster restore reuses the runtime role. For a different PostgreSQL cluster,
an administrator must first provision the equivalent restricted role (without
granting ownership), then restore and validate grants/passwords. A local restore
does not establish cloud1 disk-loss recovery or database high availability.
Keep backup archives and password files outside Git and never post their contents.

No shared cluster migration/role/Secret change is authorised by running the
local tests. Reserve a named deployment operator/window under issue #15 first.

## Responsibilities

| Owner | First milestone | Follow-up |
| --- | --- | --- |
| Jayden | Own the PostgreSQL application schema and migrations, application database role, story and task API, and the coordinator for one proposal and review round. Test with a fake worker. Start on `jayden/story-api`. | Demonstrate rejection of stale results, measure API and coordinator behavior under load, and document database and coordinator limitations. |
| Siji | Own the agent worker, proposal and review handlers, model adapter, and worker deployment on `cloud3`. Test with a mock API and fixed model output. Start on `siji/agent-worker`. | Add the character and dialogue role, demonstrate recovery after worker replacement, and measure worker scaling and model throughput. |
| Both | Agree on the worker API before the branches diverge. Review each other's pull requests. Run the first cross-node story round together. | Agree on the minimum web demo once the round works. Prepare the group demo and capture evidence for the individual reports. |

## First integration milestone

Approved baseline: [Worker and story API v1](docs/worker-api-proposal.md),
confirmed through PRs #25 and #27. File path is retained for existing links.
Merged PR #28 adds one durable proposal/review/commit cycle and an isolated fake
round runner; see [API/coordinator instructions](story_api/README.md). Full
three-role scheduling and real K3s/model integration remain outstanding.

1. Backend build/migration/rollout and initial story persistence have passed; finish the remaining integrated task-claim/model-network checks under #15/#16.
2. Coordinate Siji's worker deployment against the private API Service.
3. Run the first real cross-node round and verify its PostgreSQL version/history.

## Working together

Use the [technical checklist and parallel-work tracker](https://github.com/jm989/co3219-coursework/issues/6)
for issue ownership, priority, dependencies and acceptance tests. Start with a
ready issue assigned to your role and claim it before editing; follow the issue
workflow in [AGENTS.md](AGENTS.md). The tracker records the current gaps and links
the Jayden, Siji and joint task lists. It is an issue-based board; no GitHub
Projects permissions are required. Read the latest merged setup log as evidence,
since ChatGPT project uploads and status chats are dated snapshots.

Open a local clone in Codex, pull the latest `main`, and work on your own branch. Push your branch and open a pull request with what changed and how you tested it. Coordinate changes to the shared K3s deployment so one person applies them at a time.

Keep implementation, interface examples, and test instructions in this repository. Use the [shared ChatGPT project](https://chatgpt.com/g/g-p-6b05d335683881919bb3198470ee68a9/project) for decisions and handovers. Keep cluster credentials, join tokens, and real Secret values outside Git. The PostgreSQL manifest references an existing Kubernetes Secret by name.

### Shared setup log

`docs/coursework-setup-log.md` is the single maintained setup log. Read the
workflow in [AGENTS.md](AGENTS.md). Each person synchronises their own branch with
main, appends verified results, and commits those entries with the related work.
PR merges combine the history. If edits conflict, preserve both contributors'
valid entries; fetching alone does not prevent concurrent edits.

Start a session on your own clean working branch:

```bash
git status --short --branch
git fetch origin
git merge origin/main
```

Inspect and preserve uncommitted work before merging. Repeat the sync before
finalising a PR and after the other person's PR merges. Avoid changing a branch
or files used by another active agent; use a separate worktree when needed.

For a ChatGPT upload, export the merged log to a location outside the repository:

```bash
git fetch origin
python3 scripts/export_setup_log.py "/path/to/upload-folder/coursework-setup-log.md"
```

The exported file is labelled with its source commit and export time. The script
does not push, merge, connect to the cluster, or upload to ChatGPT. Refresh Sources
manually. For the first conversion of an existing legacy copy, reconcile its
entries into Git first, then pass `--replace-existing`. Edited snapshots are also
protected from silent replacement. Screenshot files remain separate assets;
copy `docs/evidence/` alongside the export to preserve relative image links.
