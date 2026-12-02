# Worker API v1 proposal

Status: **PROPOSAL — Jayden and Siji must agree before treating this as fixed.**
Prepared 1 December 2026. No endpoints are implemented by this document.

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
All bodies use `Content-Type: application/json`. Routes start with `/v1`.
IDs are opaque strings; versions are non-negative integers; dates are UTC RFC3339.
The example IDs below are illustrative; clients must not parse their structure.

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
  "task_id": "task-propose-001",
  "round_id": "round-001",
  "type": "propose",
  "lease_id": "lease-001",
  "lease_expires_at": "2026-12-01T12:05:00Z",
  "story_id": "story-001",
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
  "task_id": "task-review-001",
  "round_id": "round-001",
  "type": "review",
  "lease_id": "lease-002",
  "lease_expires_at": "2026-12-01T12:06:00Z",
  "story_id": "story-001",
  "base_version": 0,
  "story_context": {
    "text": "Maya and Leo reach the abandoned station.",
    "facts": ["Both characters are students.", "They need to recover a research drive."]
  },
  "instructions": "Review the proposed passage for contradictions, coherence and the stated goal.",
  "proposal": {
    "proposal_id": "proposal-001",
    "text": "Maya checks the corridor while Leo searches the dark laboratory for the drive."
  }
}
```

- `204 No Content`: no eligible task. Empty body; worker waits 2 seconds with
  small random jitter before polling again. It must not parse an empty body as JSON.
- Claims are allocated atomically in PostgreSQL, for example using row locks and
  `SKIP LOCKED`. Two workers cannot obtain the same active lease.
- One active task per worker ID. Repeating a claim while that worker has a valid
  lease returns that same task/lease. This handles a lost claim response.
- Proposed lease duration: 300 seconds, measured by the server. Expired work can
  be claimed again with a **new lease ID**. The old result cannot complete it.
- No heartbeat endpoint in the first milestone. Workers bound model requests to
  at most 180 seconds, reserving time for submission. Later testing may require
  lease renewal. Expiration makes the task eligible for retry; it does not prove
  the previous computation stopped.

## 2 Submit a proposal or review

`POST /v1/tasks/{task_id}/result`

Proposal request to `/v1/tasks/task-propose-001/result`:

```json
{
  "worker_id": "plot-cloud3-01",
  "lease_id": "lease-001",
  "submission_id": "submission-001",
  "base_version": 0,
  "result": {
    "type": "proposal",
    "text": "Maya checks the corridor while Leo searches the dark laboratory for the drive."
  }
}
```

Review request to `/v1/tasks/task-review-001/result`:

```json
{
  "worker_id": "continuity-cloud3-02",
  "lease_id": "lease-002",
  "submission_id": "submission-002",
  "base_version": 0,
  "result": {
    "type": "review",
    "proposal_id": "proposal-001",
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
  "task_id": "task-propose-001",
  "submission_id": "submission-001",
  "status": "recorded",
  "proposal_id": "proposal-001"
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

Other responses: `404 task_not_found`, `422 invalid_request`, `503 unavailable`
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

## Work Jayden can start before agreement

- Local PostgreSQL development/migration setup, separate application role and
  environment-based configuration; do not alter the shared cluster yet.
- Tables/constraints for stories, immutable versions, rounds, leased tasks,
  submissions/proposals/reviews; task results and version history must be durable.
- Version-checked append transaction and at-most-once round commit tests.
- Story creation/read APIs and fake-worker fixtures; these are outside the worker
  contract. Keep endpoint-specific bindings isolated until both approve v1.
- Database health check and backup/restore test instructions.

## Agreement checklist and boundaries

- [ ] Both agree on the two routes, JSON fields and result acknowledgement.
- [ ] Both agree on 300-second leases, 180-second model timeout and no heartbeat.
- [ ] Both agree on append-only passage semantics and approve/reject first round.
- [ ] Both agree on retry/conflict handling and independent tests.

This is a proposed internal API. `worker_id`/`lease_id` are coordination fields,
not a complete authentication scheme. Keep the service private and settle access
control before exposure. No real credentials belong in these examples.
Only one person applies shared K3s changes at a time. Both review PRs before
merging the agreed contract and corresponding implementations.
