# Three-role v2 wire proposal

**PROPOSED / UNAPPROVED**: exact fixtures and semantics require Siji and Jayden's
agreement before #51 or worker runtime changes. Siji approved the workflow in
principle in [issue #43](https://github.com/jm989/co3219-coursework/issues/43#issuecomment-7387547189),
not these exact fields. All IDs, content and timestamps in
[three-role-v2-proposed.json](../contracts/three-role-v2-proposed.json) are
synthetic. The examples specify a rejection, one revision and approval; the
initial approval path ends after five tasks. This is not implemented or deployed.

## Routing and bounds

Omitting `workflow` from round creation retains v1, including the existing
in-flight rows, receipts and behaviour. Explicit `three-role-v2` opts in. The
same story/key and identical normalized prompt **and workflow** replay the
original receipt, including after termination; changing either gives 409
`idempotency_conflict`. Persist workflow, snapshot, base version and a server
clock deadline 900 seconds after round acceptance, atomically with the round.
Use v1 story and round endpoints; v2 worker operations are `/v2/tasks/claim`,
`/v2/tasks/{task_id}/generation-start` and `/v2/tasks/{task_id}/result`.
Unknown workflow, fields, JSON types, capabilities or malformed UUIDs yield 422
`invalid_request`. The v1 routes cannot allocate v2 tasks and v2 cannot allocate
v1 tasks. Workers explicitly configured for both may poll both routes. A single
transactional identity constraint enforces **one unexpired active lease per
worker ID across both versions**, even under concurrent claims. A compatible
repeat on its own version replays the existing lease; an incompatible or
opposite-version claim returns 204 empty without renewing or consuming attempts.
V1's compatible capability replay semantics remain unchanged.

A v2 claim requires `worker_id`, `workflow` and a nonempty set of capabilities:
`contribute:plot`, `contribute:character_dialogue`, `contribute:continuity`,
`synthesize`, `review:candidate`. No unrecognised capability is accepted. A
claim returns 204 when nothing is eligible, including an author attempting to
review their own candidate; it must not leak task details. The server chooses
one task atomically. Each contribution requires its matching role capability;
synthesis and revision require `synthesize`; both reviews require
`review:candidate`. The author of the exact candidate cannot review it. The
claim body includes the stage key, persisted normalized round prompt, exact
inputs and original snapshot shown in fixtures. The prompt is immutable for the
round and included in every stage and compatible claim replay. Persist contribution authors and whether a reviewer contributed; a
contributor may review another author's candidate. For the first run, use three
distinct role-scoped workers and equip at least two for both synthesis and review.

Text lengths count Unicode characters, are checked after trimming and reject NUL.
Prompt 1–1000, contribution 1–4000, candidate 1–8000, review reason 1–2000;
worker ID 1–128 characters; key 1–128 visible ASCII characters. These are
proposed limits, including the new 4000 contribution bound. Reject unknown
fields. Existing v1 story/context limits apply. Model output is content only;
it cannot update canonical facts. Fixtures show required result discriminators:
`contribution` with matching role, `candidate` for synthesis or revision, and
`review` with exact candidate ID, `approve`/`reject` and reason. Revision must
carry the parent candidate and rejection-review IDs as shown. The server
allocates result IDs and returns the durable `recorded` receipt; recording is
not a commit. Review approval applies only to the cited exact candidate.

Three role tasks precede one synthesis and its review. Approval commits; rejection
schedules one revision referencing the rejected candidate and feedback, then a
new independent review. Second rejection terminates without commit. Seven logical
tasks is the maximum; stage keys in the fixture are unique per round. Store a
maximum of two leases per task, each 300 seconds or until the earlier round
deadline. No lease renewal. Start and result require the current worker/lease,
active task and original story version. An attempt counter of two does **not**
expire a still-valid second lease: it remains eligible to submit until its lease
or round deadline, whichever comes first. At expiry without a result, no further
lease exists and the coordinator fails the round; at deadline, new work and
results are rejected. Server clock decides all boundaries (`now >= expiry` is
expired). When lease expiry and round deadline have both been reached, return
`round_expired` for a new start or result, taking priority over `lease_expired`.
A recorded exact submission replay is handled first even after either
boundary or a terminal outcome. No stale or late new result can commit.

## One-shot generation start

Before its first POST to `generation-start`, the worker atomically and durably
persists a start intent keyed by `(worker_id, task_id, lease_id)`. The state
volume must survive container restart with the same worker identity. A suitable
`emptyDir` can provide that minimum across container restarts in one pod; it does
not survive pod replacement or guarantee node/disk durability. If the
intent cannot be persisted and verified, do not send the POST or dispatch a
model request. Intent is written before any network request, even when that
request might never reach the server. Durable writes for intent and saved result
must be atomic and crash-safe, including the storage durability guarantees
needed by the chosen implementation; a partial or uncertain write is not proof
of safe state and must stop processing that lease.

The worker POSTs its task ID, worker ID and lease ID to `generation-start`. In
one committed transaction the server verifies identity, round deadline, lease,
task and base version, then marks the lease's previously unconsumed start as
consumed. Only the request that changes unconsumed to consumed receives 200
`dispatch_granted: true`; a concurrent or later request receives 409
`generation_already_started`, never another grant. Upon an unambiguous first
200 in the same uninterrupted process, the worker dispatches at most one model
request, with internal model/HTTP retries disabled and timeout at most 180
seconds. Any ambiguous response means no dispatch and no start retry for that
lease, even if the request was undelivered or rolled back and the server still
has an unconsumed start. Wait for expiry or replay a previously saved result.
Never call the model while holding a database transaction open.

Atomically persist the completed result and stable submission ID before sending
it. On container restart with the same worker identity, first replay an exact
saved result if present. If intent exists without a saved result, send no new
start POST and make no model request on that lease, even if claim replay returns
it and server state is unconsumed; wait for expiry. If local state is missing or
unreadable for a reclaimed lease whose history is uncertain, fail closed and
wait for expiry. Result acknowledgements may be retried with the identical body
and ID, including after expiry. A pod UID survives a container restart; a pod
replacement normally has a new UID and a separate worker identity, and must not
inherit or impersonate the old identity; the old lease expires under server rules. Namespace stored keys by worker, task
and lease. Retain intent/result until the lease and result-replay lifecycle is
resolved; cleanup must never make an active or uncertain lease appear fresh.

A future v2 worker therefore needs a writable state mount with these durability
properties. The current v1 pilot's read-only root and lack of a state mount do
not meet this proposed requirement; this document does not change the pilot.
Server-enforced starts bound grants to 14 (seven tasks × two leases); the actual
model-call bound also relies on compliant workers and adapter retries being
disabled. A worker that dispatches without a grant or repeats calls violates the
protocol; the server cannot independently count those calls.

## Results, errors and persistence

Exact stored `submission_id`/task/worker/lease/base/result replay returns the
original 200 receipt before testing expiry, current story version or terminal
status; JSON object key ordering is immaterial. A changed value or task under the
same globally unique submission ID returns 409 `submission_conflict`. A new ID
for a completed task returns 409 `task_completed`. Wrong lease/worker returns
409 `lease_mismatch`; expired/superseded lease `lease_expired`; elapsed round
`round_expired`; advanced story or mismatched base `stale_version`. Incorrect
stage, role, input lineage, result type or invalid text returns 422
`invalid_request`; nonexistent task returns 404 `task_not_found`; DB outage is
503 `database_unavailable`. Error bodies use the fixture's `error.code/message`
envelope without submitted content or secrets. New results require a consumed
generation start; otherwise return 409 `generation_not_started`. Failures do
not grant a dispatch or create a receipt.

Persist deterministic logical stage keys, lease attempt numbers and immutable
IDs; event identity includes round, stage, attempt and event kind so repeated
attempts do not collide with v1's existing `UNIQUE(round_id,kind)` rule. Define
and test forward migrations that preserve v1 rows, history and runtime grants;
no existing history is rewritten. Generation-start consumption, task/lease and
receipt updates require appropriate atomic uniqueness/locking across processes.
Persist each candidate's author, parent, feedback review and contribution IDs.
At commit, one transaction acquires the round and story locks, then reads the
fresh server clock as the deadline decision instant, after both locks have been
acquired (for PostgreSQL, `clock_timestamp()`, not transaction-frozen `now()`
or `transaction_timestamp()`). If `now >= round_deadline`, it
marks the round failed with `round_expired` and writes no canonical append or
history, even when approval was recorded before the deadline. Otherwise, under
the same locks it rechecks active round, original story version, exact saved
candidate, independent approval and lineage; conditionally append once, insert
a single history row and finish the round. The post-lock clock check is the
linearization point for the deadline decision: a transaction checking before the
deadline may commit after it, while a transaction first checking at or after it
must fail. Competing coordinators serialize on the locks; no model call occurs
under them. An exact previously recorded result receipt still replays 200. A unique round-to-version
constraint and terminal-state check prevent duplicate append across concurrent or
restarted coordinators. Failure, rejection or staleness leaves that round's
canonical state unchanged. See the fixture's two-attempt and one-commit cases;
actual database and fixed-worker tests are future #51 acceptance, not evidence
of execution here.

## Agreement checkpoint

Agree exact routes, fields, limits, status/error precedence, one-shot ambiguity
behaviour, worker durable result storage, attempt/deadline boundaries, v1 rollout,
capability assignment, migration/events/grants and shared fixtures. The current
fixtures are a concrete review target; publication, local validation or a PR merge
does not constitute exact contract approval or permission for shared deployment.
