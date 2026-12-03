# Three-role narrative evaluation

Preparation for issue #20. Run only after #16's v2 worker rollout is verified and the named operator has agreed the workload and window. Record operator, UTC start and finish, deployed image identities, worker IDs and nodes, model, timeouts and the actual UI workflow setting. Use fresh stories and retain story and round IDs in private evidence. The earlier v1 multi-client evidence is in PR #56; it does not establish v2 role participation.

## Scenarios

Create each story through the persistent UI or the approved story API with the opening text and facts below. Record the exact user prompt and the returned story ID. Keep facts fixed during the round.

| Scenario | Opening text | Canonical facts | Prompt |
| --- | --- | --- | --- |
| Locked archive | Mina waits outside a sealed archive. Ivo stands beside her holding a key. | The archive is locked. Ivo has its only key. Mina has not entered it. | Continue the scene as they try to enter the archive and discover what is inside. |
| Radio tower | Arun reaches a silent radio tower at dusk. Bea is at the village, beyond his sight. | The radio has no power. Arun carries a charged battery. Bea has not heard Arun's message. | Continue the scene as Arun tries to contact Bea and warn her of a coming storm. |

Check whether the final continuation respects each fact, whether characters act only on knowledge they have, whether dialogue fits the scene and whether the plot advances the requested goal. Record specific passages and an evaluator's explanation in private evidence. Separate an observed contradiction from a subjective judgement about style or plausibility. A new character or detail warrants a reasoned review, not an automatic claim of error.

## Execute and collect

1. Verify the UI and both backend components are upgraded, the v2 workers are ready, and v2 is explicitly selected. Confirm their actual placement and distinct effective identities. Follow the operator and evidence instructions in [the worker runbook](../k8s/worker/README.md).
2. Submit a single request for the first scene. Capture submission time, request outcome and round ID. Observe the three contributions, synthesis and independent review. If rejected, record feedback, the revision and the second independent review. Do not force a rejection or repeat a request merely to obtain a preferred result. If no rejection/refinement occurs, record it as unobserved and plan a further agreed case.
3. Record terminal state, final story text and version. Compare rejected candidate text with the final canonical story. Record whether the final text contains any rejected material and assess whether it was incorporated legitimately after revision. A second rejection or failed round should leave the story unchanged. Record a failure or timeout as observed and retain partial evidence.
4. Repeat with the second scene. Save each model response, any incomplete, truncated or malformed output and visible error, subject to review before sharing. Where available, record individual inference start/end and end-to-end round start/end separately. Mark unavailable timings as unavailable.
5. On a fresh test story, submit two distinct requests near-concurrently in two separate browser sessions. Record the actual accepted, busy or queued outcome for each, including HTTP status if observed. A busy response may require a later distinct request after the active round finishes. Open a third independent session after terminal completion. Record all three visible versions and texts and compare with the API; distinguish browser observations from scripted HTTP checks.

## Read-only checks

For each recorded story and round, read `GET /api/stories/{story_id}` and `GET /api/stories/{story_id}/rounds/{round_id}` from an authorised client. Record the returned terminal state and story version. Use the existing private SQL access through the named operator to inspect `storytelling.v2_results` for `round_id`, `stage_key`, `worker_id` and `result`, and `storytelling.story_versions` for rows associated with the round. Link contribution IDs, candidate ID, review candidate ID and, when present, parent candidate and feedback review IDs. Confirm each candidate's reviewer has a different effective worker ID from its author. Check that an accepted round has exactly one version row and that a rejected or failed round has none. Compare the actual row with the API story and the expected base version. Do not record credentials in evidence.

Keep raw narrative and identifiers private until reviewed. Capture actual commands, times, outcomes, missing observations and limitations. A fixed-response local test, model-list response, or Ready pod alone does not establish real narrative quality or an executed three-role round. Use [the experiment plan](evaluation-experiments.md) for separately coordinated recovery and scaling measurements.
