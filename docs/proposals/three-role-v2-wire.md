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
expired). A recorded exact submission replay is handled first even after either
boundary or a terminal outcome. No stale or late new result can commit.

## One-shot generation start

Before dispatching a model request, a compliant worker POSTs its task ID,
worker ID and lease ID to `generation-start`. In one committed transaction the
server verifies identity, lease, task, deadline and base version, then marks that
lease's previously unconsumed start as consumed. Only the request that changes
unconsumed to consumed receives 200 `dispatch_granted: true`; a concurrent or
later request receives 409 `generation_already_started`, never another grant.
A database failure before the transaction commits returns 503, but the client
cannot distinguish it from a lost response after commit. On **any ambiguous
response**, do not dispatch and do not treat a retry as permission. A retry can
return 409 or, if the first request did not commit, 200; even that later 200 is
not permission for a worker that already observed ambiguity. Wait for expiry,
or replay an already saved result. This may consume a lease without a model
request and sacrifices availability to preserve the bound. Never call the model
while holding a DB transaction open.

Upon an unambiguous first 200 the worker dispatches at most one model request,
with internal model/HTTP retries disabled and timeout at most 180 seconds. Store
completed result and stable submission ID durably before sending the result;
after restart replay that exact saved result without another dispatch. If it was
not saved, wait for lease expiry even if claim replay returns the same lease.
The pod UID may survive a container restart and is not proof that the process
retained its state. Result acknowledgements may be retried using identical body
and submission ID; these replays consume no new lease or model dispatch.
Server-enforced starts bound grants to 14 (seven tasks × two leases); the actual
model-call bound additionally relies on compliant workers and adapter retries
being disabled. A worker that dispatches without a grant or repeats calls violates
the protocol; the server cannot independently count those calls.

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
At commit, one transaction rechecks active round, original story version, exact
saved candidate, independent approval and lineage; conditionally append once,
insert a single history row and finish the round. A unique round-to-version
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
