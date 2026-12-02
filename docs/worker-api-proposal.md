# Worker and story API v1 baseline

Status: **APPROVED BASELINE**, revision `2026-12-02-story-round-v1`.
Jayden confirmed the merge; Siji approved exact `96876d3` in
[PR #25](https://github.com/jm989/co3219-coursework/pull/25), merged as `5a3fef6`.
Siji also approved the compatible-capability 204 behaviour and lease upgrade
handling at `b3a43ec` in [PR #27](https://github.com/jm989/co3219-coursework/pull/27),
merged as `86bfc60`. This records the existing agreement; it does not approve
new coordinator code or establish shared deployment.

Coordinator audit/outcome population below was independently reviewed and merged
through PR #28 at corrected implementation d25399e. Original story/round/claim/result fields and fixture IDs are retained.

## Scope and ownership

First milestone: create a story and a round; one worker proposes the next passage;
a different worker reviews it; the coordinator commits an approved passage as
the next story version in PostgreSQL. A rejected proposal ends this first round
without a commit. Bounded revision rounds and additional agent roles follow.
This milestone is a vertical slice, not the full three-agent coursework requirement.

Jayden owns task allocation, state/version validation, persistence and coordination.
Siji owns polling, model calls, proposal/review generation and result retries.
Workers call the API; they do not write directly to PostgreSQL.
Both implementations use these JSON examples for fake-worker/mock-API tests.

Base URL is configured through `STORY_API_URL`, not a hard-coded node/pod IP.
All bodies use `Content-Type: application/json`. Worker routes start with `/v1`;
UI story/round routes use `/api` as specified below. Persisted story, round, task,
lease, proposal and submission IDs are UUID strings; worker IDs are text. Clients
treat IDs as opaque and do not derive meaning from UUID structure. Versions are
non-negative integers; dates are UTC RFC3339. All examples are synthetic.

## Story and round interface

The exact machine-readable examples are in
[story-round-examples.json](contracts/story-round-examples.json) and
[worker-api-examples.json](contracts/worker-api-examples.json). Both carry the
same baseline revision above. The linked PR reviews record joint approval.

| Method and route | Request | Response |
| --- | --- | --- |
| POST `/api/stories` | `title`, optional `content` (default empty), optional `facts` string array (default empty) | 201 canonical story: `id,title,content,facts,version` with version 0 |
| GET `/api/stories/{story_id}` | none | 200 same canonical shape at current committed version |
| POST `/api/stories/{story_id}/rounds` | `Idempotency-Key` header and JSON `prompt` | 202 stable acceptance receipt `{id,status:"queued"}` |
| GET `/api/stories/{story_id}/rounds` | none | 200 array of newest 8 round views, newest first, or `[]` |
| GET `/api/stories/{story_id}/rounds/{round_id}` | none | 200 single round view belonging to that story |

Story creation atomically inserts the canonical story and immutable seed history.
It has no idempotency key in this milestone: clients must not automatically retry
a lost create response as if it were guaranteed to return the same story.
Title is trimmed, nonempty and at most 200 characters; content at most 32,000;
facts at most 100 nonempty trimmed strings of at most 1,000 characters each.
NUL characters in title, content, facts or round prompt return 422 before
persistence. Unknown request fields and incorrect JSON types return 422. UI UUID creation and
seed initialization replace the prototype's hard-coded `demo` ID in issue #14.

Round prompt is trimmed, nonempty and at most 1,000 characters. Key is 1–128
visible ASCII characters, scoped to one story. Store both key and normalized
validated request in PostgreSQL. Same story/key/prompt returns the original 202
receipt even after completion, expiry of worker leases, or story advancement.
Changing the normalized prompt under that key returns `409 idempotency_conflict`.
A new key while a round is pending/running returns `409 story_busy`, without
creating a round or reserving that rejected key. The UI retains its key across
network retries; a new user action generates a fresh key. Separate stories may
use the same key. Keys remain stored with round history; no expiry in v1.

Round view fields are exactly `id,story_id,base_version,prompt,status,version,
created_at,finished_at,events,error`. `version` is the version committed by this
round, or null; it is not the story's latest unrelated version. Timestamps are UTC;
`finished_at` is null until terminal processing. Status maps SQL `pending` to
`queued`, `committed` to `completed`; `running,rejected,stale,failed` are unchanged.
POST's `queued` is an acceptance receipt; poll GET for live state. Before the
coordinator processes a round, events is empty and error is null. The #11
implementation populates events with `{id,kind,payload,created_at}`; IDs are UUIDs
and timestamps UTC. Payloads include task/proposal/review/submission IDs at the
relevant transition. Error is a sanitized terminal explanation or null on success.
Coordinator event/outcome population is implemented and independently reviewed in PR #28. POST never calls the model.

Missing story/round returns `404 story_not_found` / `round_not_found` respectively.
Malformed UUIDs, missing keys or invalid bodies return `422 invalid_request`.
Database failures return `503 database_unavailable`. All use the documented
`error.code/message` envelope and do not echo submitted values or driver details.
`GET /health` returns 200 `{status:"ok"}` while the process serves requests;
`GET /ready` returns 200 `{status:"ready"}` only after runtime-role DB/schema reads,
otherwise 503. There is no admin or in-memory fallback. Keep the service private.

The existing prototype UI must be adapted to this persistence path under #14;
its process-local coordinator remains a separate demonstration. The authoritative
coordinator runs from this backend under #11 as a separate polling process,
reusing the prototype's append-only, version-checked, independent-review rules. This API does not start another in-memory coordinator.

## 1 Claim a task

`POST /v1/tasks/claim`

```json
{
  "worker_id": "plot-cloud3-01",
  "capabilities": ["propose"]
}
```

`worker_id` is unique per running worker process, stable across its request retries.
Supported capabilities are `propose` and `review`. The server chooses a compatible
task. A reviewer must have a different worker ID from the proposal's author;
the review task is not available to that author. Role prompts are supplied in
`instructions`, allowing the same worker implementation to serve multiple roles.

Response `200 OK` for a proposal task:

```json
{
  "task_id": "10000000-0000-0000-0000-000000000003",
  "round_id": "10000000-0000-0000-0000-000000000002",
  "type": "propose",
  "lease_id": "10000000-0000-0000-0000-000000000005",
  "lease_expires_at": "2026-12-01T12:05:00Z",
  "story_id": "10000000-0000-0000-0000-000000000001",
  "base_version": 0,
  "story_context": {
    "text": "Maya and Leo reach the abandoned station.",
    "facts": ["Both characters are students.", "They need to recover a research drive."]
  },
  "instructions": "Propose the next passage, approximately 80 words. Preserve the facts.",
  "proposal": null
}
```

Response `200 OK` for a review task:

```json
{
  "task_id": "10000000-0000-0000-0000-000000000004",
  "round_id": "10000000-0000-0000-0000-000000000002",
  "type": "review",
  "lease_id": "10000000-0000-0000-0000-000000000006",
  "lease_expires_at": "2026-12-01T12:06:00Z",
  "story_id": "10000000-0000-0000-0000-000000000001",
  "base_version": 0,
  "story_context": {
    "text": "Maya and Leo reach the abandoned station.",
    "facts": ["Both characters are students.", "They need to recover a research drive."]
  },
  "instructions": "Review the proposed passage for contradictions, coherence and the stated goal.",
  "proposal": {
    "proposal_id": "10000000-0000-0000-0000-000000000007",
    "text": "Maya checks the corridor while Leo searches the dark laboratory for the drive."
  }
}
```

- `204 No Content`: no eligible task. Empty body; worker waits 2 seconds with
  small random jitter before polling again. It must not parse an empty body as JSON.
- Claims are allocated atomically in PostgreSQL, for example using row locks and
  `SKIP LOCKED`. Two workers cannot obtain the same active lease.
- One active task per worker ID. Repeating a claim while that worker has a valid
  lease returns that same task/lease for compatible capabilities. This handles a
  lost claim response. Incompatible capabilities return empty 204 without
  revocation/renewal or an attempt increment; a compatible retry replays the lease.
- Proposed lease duration: 300 seconds, measured by the server. Expired work can
  be claimed again with a **new lease ID**. The old result cannot complete it.
- No heartbeat endpoint in the first milestone. Workers bound model requests to
  at most 180 seconds, reserving time for submission. Later testing may require
  lease renewal. Expiration makes the task eligible for retry; it does not prove
  the previous computation stopped.

## 2 Submit a proposal or review

`POST /v1/tasks/{task_id}/result`

Proposal request to `/v1/tasks/10000000-0000-0000-0000-000000000003/result`:

```json
{
  "worker_id": "plot-cloud3-01",
  "lease_id": "10000000-0000-0000-0000-000000000005",
  "submission_id": "10000000-0000-0000-0000-000000000008",
  "base_version": 0,
  "result": {
    "type": "proposal",
    "text": "Maya checks the corridor while Leo searches the dark laboratory for the drive."
  }
}
```

Review request to `/v1/tasks/10000000-0000-0000-0000-000000000004/result`:

```json
{
  "worker_id": "continuity-cloud3-02",
  "lease_id": "10000000-0000-0000-0000-000000000006",
  "submission_id": "10000000-0000-0000-0000-000000000009",
  "base_version": 0,
  "result": {
    "type": "review",
    "proposal_id": "10000000-0000-0000-0000-000000000007",
    "decision": "approve",
    "reason": "The passage preserves both characters and advances the retrieval goal."
  }
}
```

Review `decision` is exactly `approve` or `reject`. `reason` is required.
Proposal `text` is a complete next passage, appended by the coordinator; it is
not a replacement for the existing story. First-round proposals do not change
canonical facts. The proposal ID in a review must match the assigned task.
The task type and submitted result type must match. Text/reason must be nonempty.
Proposed limits: text 8,000 characters, reason 2,000 characters.

First successful submission returns `200 OK`:

```json
{
  "task_id": "10000000-0000-0000-0000-000000000003",
  "submission_id": "10000000-0000-0000-0000-000000000008",
  "status": "recorded",
  "proposal_id": "10000000-0000-0000-0000-000000000007"
}
```

For a review, the response has the same fields with `proposal_id` set to the
reviewed proposal's ID. **Recorded means durably saved, not committed to the story.**
The worker does not perform or wait for the coordinator's story commit.
User-facing story/round APIs expose the committed version and round outcome.

## Retry and conflict rules

Workers generate one submission ID per computed result and retain the exact
request body until acknowledged. A timeout or retryable 5xx response means retry
that same request with bounded backoff, not regenerate content or change IDs.
Initial worker process memory is sufficient for this cache; if the process dies,
the server's lease timeout enables another worker to retry the task.

The API applies these rules transactionally:

1. If `submission_id` already exists and the task, worker, lease, version and
   result match, return the **original 200 response**, even if its lease has since
   expired or the story advanced. JSON key order is irrelevant to matching.
2. Reusing that ID with different content or a different task returns
   `409 submission_conflict`. Submission IDs are globally unique.
3. For a new submission, validate the assigned worker, active lease, task state,
   result type, referenced proposal and story version before recording it.
4. A second submission ID for an already completed task returns
   `409 task_completed`; it cannot insert another result.
5. An expired/superseded lease returns `409 lease_expired`; wrong ownership or
   lease ID returns `409 lease_mismatch`. The worker discards that attempt and polls.
6. If the submitted version differs from the task's base version, or the current
   story version has advanced, return `409 stale_version`. Cancel obsolete round
   work; any regeneration uses fresh tasks/context, not the same submission ID.

Example conflict body:

```json
{
  "error": {
    "code": "stale_version",
    "message": "Story advanced; discard this task result.",
    "current_version": 1
  }
}
```

Other responses: `404 task_not_found`, `422 invalid_request`, `503 database_unavailable`
(for example database outage). All errors use the `error.code/message` envelope;
`current_version` is included only where relevant. No success is acknowledged
until the database transaction commits.

Coordinator commit is a **separate atomic transaction**: verify stored approval
and proposal, lock/check story base version, append the passage, insert version
history, and mark the round committed. At most one commit per round, enforced
with a database uniqueness constraint. Reject stale rounds and retain their
audit records. If the coordinator restarts after a commit, retrying must not
append the passage twice. Serialise active rounds per story for this milestone;
different stories can progress concurrently.

## Independent acceptance tests

Jayden's fake worker:

1. Claim proposal, submit fixed passage, and receive `recorded`.
2. Claim review using another worker ID, approve the assigned proposal, run
   coordinator and verify exactly one new committed story version.
3. Replay an identical submission after commit: same 200 acknowledgement,
   no additional result/version. Alter its payload: 409.
4. Race two claims: only one active lease per task. Simulate expiry and reclaim;
   reject the old lease. Simulate a lost claim response and return the same lease.
5. Advance the story before a new result/commit: reject stale work without
   overwriting current text. Reject malformed or mismatched review results.
6. Submit a rejection: round ends without changing the story.

Siji's mock API and fixed model responses:

1. Handle 204, both 200 claim shapes, and both submission shapes above.
2. Retry an identical result after a simulated timeout; do not rerun the model.
3. Discard work on terminal 409s; log validation errors without an infinite retry.
4. Bound model-call time; handle unavailable Ollama without reporting success.
5. Poll with stable process ID; never complete a task using an old lease.

## Implementation ownership after agreement

- Local PostgreSQL development/migration setup, separate application role and
  environment-based configuration; do not alter the shared cluster yet.
- Tables/constraints for stories, immutable versions, rounds, leased tasks,
  submissions/proposals/reviews; task results and version history must be durable.
- Version-checked append transaction and at-most-once round commit tests.
- Story creation/read APIs and fake-worker fixtures; these are outside the worker
  contract. Keep endpoint-specific bindings consistent with this approved baseline.
- Database health check and backup/restore test instructions.

## Agreement checklist and boundaries

- [x] Both approve exact revision `2026-12-02-story-round-v1` and shared JSON fixtures.
- [x] Both agree on story/round routes, state mapping, limits and idempotency scope.
- [x] Both agree on the two worker routes, JSON fields and result acknowledgement.
- [x] Both agree on 300-second leases, 180-second model timeout and no heartbeat.
- [x] Both agree on append-only passage semantics and approve/reject first round.
- [x] Both agree on retry/conflict handling and independent tests.

This is an approved internal baseline API. `worker_id`/`lease_id` are coordination fields,
not a complete authentication scheme. Keep the service private and settle access
control before exposure. No real credentials belong in these examples.
Only one person applies shared K3s changes at a time. Both review PRs before
merging the agreed contract and corresponding implementations.

## First slice and later three-role collaboration

The first persisted round is one proposal plus an independent approve/reject
review. Plot, character/dialogue and continuity policies already exist in the
standalone worker. The target extension is role-specific proposals from plot, character/dialogue
and continuity agents, independent cross-role review, synthesis of accepted
contributions, and independent review of the combined passage. A revision may
use peer feedback once and must be re-reviewed before commit. Persisted role/
phase dispatch and synthesis remain #13/#11 follow-up integration; the prototype still
demonstrates those policies separately. The current worker polling path defaults
to continuity. No role/phase fields or refinement endpoint are silently added
here. Agree any wire extension with Siji and update shared fixtures before
connecting full role scheduling. The #11 coordinator preserves this first-slice
scope and uses the existing instructions/context/proposal fields.
