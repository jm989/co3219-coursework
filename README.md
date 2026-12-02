# CO3219 distributed storytelling coursework

K3s hosts the storytelling application across `cloud1`, `cloud2`, and `cloud3`. PostgreSQL stores versioned story state. A coordinator assigns proposal and review tasks to workers.

## Current implementation

- `k8s/postgres.yaml` defines the PostgreSQL StatefulSet and internal Services. The existing deployment on `cloud1` passed a pod replacement persistence test.
- Application migrations, the story API, the coordinator, and the workers are the next milestone.

On `jayden/story-api`, `migrations/001_initial.sql` provides a transactional,
replay-safe first schema for stories, versions, rounds, leases and agent results.
It is not yet deployed or integrated with a running API. The worker contract
remains proposed until reconciled with Siji's implementation.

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
These tests do not yet verify concurrent API operations or the worker protocol.
Application role permissions, backup/restore, task claiming and coordinator
commit transactions are still pending. Do not deploy this branch's migration
to the shared database before coordinating the change.

## Responsibilities

| Owner | First milestone | Follow-up |
| --- | --- | --- |
| Jayden | Own the PostgreSQL application schema and migrations, application database role, story and task API, and the coordinator for one proposal and review round. Test with a fake worker. Start on `jayden/story-api`. | Demonstrate rejection of stale results, measure API and coordinator behavior under load, and document database and coordinator limitations. |
| Siji | Own the agent worker, proposal and review handlers, model adapter, and worker deployment on `cloud3`. Test with a mock API and fixed model output. Start on `siji/agent-worker`. | Add the character and dialogue role, demonstrate recovery after worker replacement, and measure worker scaling and model throughput. |
| Both | Agree on the worker API before the branches diverge. Review each other's pull requests. Run the first cross-node story round together. | Agree on the minimum web demo once the round works. Prepare the group demo and capture evidence for the individual reports. |

## First integration milestone

Draft for joint review: [Worker API v1 proposal](docs/worker-api-proposal.md).
This contract is proposed, not yet agreed or implemented.

1. Agree on how a worker claims a task and submits a proposal or review. Record an example request and response in the repo with a task ID, task type, story version, story context, and the expected behavior for retries and stale results.
2. Jayden tests the API and coordinator against fixed worker results. Siji tests the worker against the agreed examples. Both can do this in local environments.
3. Run the API and coordinator on `cloud1` and the worker on `cloud3`. Complete a proposal and review round and verify that the accepted story version is saved in PostgreSQL.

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
