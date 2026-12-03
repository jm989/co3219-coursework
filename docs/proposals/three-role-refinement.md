# Three-role coordinator and bounded refinement proposal

**PROPOSED / UNAPPROVED.** Discussion for Jayden and Siji, issues #43 and #13.
These examples are illustrative and are not the current wire format. No worker,
API, schema, deployment or coordinator change is authorised by this document.

## Current baseline, source d992ce7

The approved v1 contract in `docs/worker-api-proposal.md` has `propose` and
`review` tasks. The merged `story_api/coordinator.py` schedules one proposal
and one independent review, rejects the round on a rejection, and conditionally
commits an approved passage. It does not dispatch three roles, synthesize or
refine. Review eligibility excludes the proposal author's worker ID. Leases,
submission replay and version checks are described in the approved contract.
The pilot worker defaults to continuity; prototype role helpers are separate
from the durable path. `round_events` currently has `UNIQUE(round_id,kind)`
(`migrations/004_round_outcomes.sql`), so repeated stage events need a reviewed
forward migration. The deployed backend uses v1 and the proposed worker pilot targets v1; the
pilot deployment remains pending. A document merge does not approve the extension.

## Proposed workflow and bounds

Use a versioned new workflow selected at round creation; preserve v1 for old
clients, workers and in-flight rounds. The coordinator persists each transition.
All tasks use the same immutable story snapshot and base version:

1. Schedule one contribution each for `plot`, `character_dialogue` and
   `continuity`. Each task requires that role capability and a unique logical
   stage key. Record the actual author worker identity per contribution.
2. Schedule one synthesis task that references all three saved contribution IDs.
   The synthesizer produces one candidate passage. Synthesis is an explicit
   capability, not an implicit coordinator model call.
3. Schedule a review of that candidate by a worker distinct from the candidate author. A contribution author may
   review if they did not author the candidate. An approval permits the atomic commit below.
   A rejection creates one revision task using that candidate and its review
   feedback; it must be performed by the synthesizer or another synthesis-capable
   worker. A revision is a new candidate with a parent and a new author identity.
4. Independently review the revision, excluding the revision author. A previous contributor or reviewer may
   review if they did not author the revised candidate. Approval permits commit; rejection
   terminates the round as rejected. Missing eligible capacity waits until the
   round deadline, then fails; it never relaxes independence.

The recommended minimum preserves the existing author/reviewer inequality for
each candidate and makes contribution and synthesis provenance visible to the
reviewer. Three distinct workers can fill the three contribution roles, with
one synthesizing and another reviewing, provided their capabilities support the
assignments. A contributor who reviews may favour their own contribution; this
is a quality risk, so record that relationship. An optional stricter alternative
excludes all contribution authors from final review, but may need additional
worker capacity. Siji must agree on the rule, capabilities and resource budget;
three running workers alone do not prove eligible capacity.

The logical budget is at most three contributions, one synthesis, two reviews
and one revision: **seven accepted task results**, at most two candidate versions
and one revision. Lease expiry may cause repeated executions/model calls; to
bound actual calls, require a persisted maximum of two leases per logical task
and at most one model call per lease, yielding at most 14 model calls per round.
Claim replay must return the same lease without consuming another attempt. A
worker crash after a model call still consumes its lease attempt. Reaching an
attempt limit or deadline fails the round without commit. Enforcement requires
new protocol, worker and persistence work; existing v1 does not enforce this
model-call budget. Internal model retries must be disabled or counted within
this limit. The bound depends on compliant workers and a model adapter that
accounts for calls; a server-side lease limit alone cannot prove or enforce the
number of calls made by an untrusted worker. A 15-minute overall deadline is a proposed starting point, subject
to capacity/model timings; the existing v1 lease/model timeouts remain unchanged.

## Proposed identities and examples

The following abbreviated JSON describes logical records, not valid v1 payloads.
IDs are symbolic. A future shared fixture must specify UUIDs, validation limits,
errors and full request/response schemas.

```json
{"workflow":"three-role-v2","round_id":"r1","base_version":4,
 "stage":"contribution","role":"plot","stage_key":"contribution:plot",
 "snapshot_id":"s4","allowed_capabilities":["contribute:plot"]}
```

```json
{"candidate_id":"c1","stage":"synthesis","author_worker_id":"worker-s",
 "contribution_ids":["p-plot","p-character","p-continuity"],
 "parent_candidate_id":null,"text":"A proposed passage."}
```

```json
{"review_id":"review-1","candidate_id":"c1","reviewer_worker_id":"worker-r",
 "decision":"reject","feedback":"Clarify the character's motive."}
```

```json
{"candidate_id":"c2","stage":"revision","author_worker_id":"worker-s",
 "parent_candidate_id":"c1","feedback_review_id":"review-1",
 "text":"A revised passage."}
```

```json
{"review_id":"review-2","candidate_id":"c2","reviewer_worker_id":"worker-r",
 "decision":"approve"}
```

The same eligible reviewer may re-review if distinct from that candidate's
author, but approval applies only to the exact candidate reviewed. Persist candidate text and provenance, input IDs, review
results and author/reviewer identities. Reject a review for another candidate,
self-review, missing lineage, duplicate stage, unsupported role or altered base.
Facts are context; model output cannot directly mutate canonical facts.

## Proposed transaction and recovery invariants

- A result transaction checks the active lease, worker, logical task, attempt,
  base version and input lineage. An exact replay of an already recorded
  submission returns its original receipt; conflicting reuse fails. An old lease
  cannot write a new result after expiry or reassignment. A duplicate result
  cannot consume another stage or create a second review.
- The coordinator resumes from persisted tasks/results after restart. Unique
  `(round, workflow, stage key)` constraints and idempotent creation prevent
  concurrent coordinator scans from creating duplicate logical tasks. Audit
  events need immutable stage/attempt identities rather than the current
  one-event-per-kind constraint. Migrations must retain v1 history and grants.
- Before each scheduling/result/commit transition, verify the story still has
  the original base version. Staleness terminates the round without appending;
  do not automatically rebase an old candidate. Expired deadline, exhausted
  attempts, malformed outputs and unavailable authority yield explicit outcomes;
  no unreviewed candidate commits.
- In one transaction, lock the story and round, recheck base, candidate lineage,
  saved approval, identity independence and terminal state; append only the
  reviewed passage, insert one immutable version/history row and mark committed.
  A unique round-to-version relation plus transactional conditional version
  update prevents two commits. After uncertain acknowledgement or restart,
  read the durable outcome; replay cannot append again. A rejected or failed
  round leaves the canonical text and version unchanged by that round.

## Implementation boundary

Existing v1 can continue its approved proposal, independent review and atomic
commit cycle unchanged. Its current worker and client payloads remain valid for
v1 rounds; no role selection or revision is inferred from their instructions.
The v2 workflow, capabilities, lineage, budgets, repeated events, storage and
rollout require joint agreement and subsequent implementation and tests.

## Alternatives and decisions required

A simpler single synthesizer plus reviewer extends the existing slice with fewer
changes, but does not collect three role-specific contributions. Parallel
independent reviews of every contribution add review calls and coordination;
the proposed single final review is smaller but leaves contribution quality to
synthesis and final review. Discuss these trade-offs with Siji before choosing.

Before implementation agree: role/capability and task JSON/version negotiation;
worker support and rollout order; exact author/reviewer exclusions and minimum
capacity; whether one reviewer and one revision suffice; synthesis ownership;
attempt/call/time budgets and retry accounting; contribution/candidate size and
validation rules; event/lineage schema, forward migrations and runtime grants;
terminal error/API semantics; stale and in-flight v1 handling; and shared
fixed-response fixtures and concurrency/restart tests. No compatibility or
security guarantee follows from these illustrative records.
