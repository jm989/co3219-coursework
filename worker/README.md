# Continuity worker

From the repository root, run the demo and tests with Python 3.10 or later.
Both use only the standard library and run offline. The tests use fixed model
replies and a mock Worker API on the local machine.

```sh
python3 -B -m worker.demo
python3 -B -m unittest discover -s worker -v
```

The demo prints JSON with a proposal that has Ivo unlock the archive and an
`accept` review that explains how the continuation preserves the story's key
detail. The tests also cover task claims, result submission and retries, the
worker polling loop, and the Ollama client.

## Storytelling handlers

[continuity.py](continuity.py) adapts the plot, character/dialogue and
continuity guidance from the [Story Workshop prototype](../prototypes/story-workshop/storytelling/inference.py).
The handlers take story context and a model callable. A malformed reply raises
`ValueError`.

| Handler | Input and result |
| --- | --- |
| `propose` | Uses a role and story context to produce a continuation and rationale. |
| `review` | Uses a reviewer role, story context and a candidate to return `accept` or `revise` with a rationale. |
| `refine` | Given a peer review, returns `accepted`, `needs_review` with one revised candidate, or `failed` with no candidate when the revision budget is spent. |

The default polling worker uses the v1 proposal and review API. The opt-in v2
worker maps the existing role handlers to contribution, synthesis, revision and
independent-review tasks. The backend coordinator owns scheduling, the revision
budget and canonical commits.

## Three-role v2 polling

Set `WORKFLOW=three-role-v2`, `WORKER_CAPABILITIES` to a comma-separated,
nonempty set of supported capabilities, and `WORKER_STATE_DIR` to an existing
writable directory. Also set `WORKER_ID`, `STORY_API_URL`,
`OLLAMA_BASE_URL` and `OLLAMA_MODEL` as for v1.

Available capabilities are `contribute:plot`,
`contribute:character_dialogue`, `contribute:continuity`, `synthesize`
and `review:candidate`. Assign workers distinct role capabilities, and give at
least two workers both synthesis and review capabilities so a candidate can be
reviewed by another identity. For example:

```sh
export WORKFLOW=three-role-v2
export WORKER_CAPABILITIES=contribute:plot,synthesize,review:candidate
export WORKER_STATE_DIR=/path/to/existing/private/state
python3 -B -m worker
```

The worker owns its state directory exclusively. It creates a random server
identity derived from `WORKER_ID` and persists it before claiming, so
`WORKER_ID` may be at most 91 characters. Keep that state and the same
configuration across container restarts. A fresh or lost directory creates a
different server identity, so it cannot reclaim an older identity's lease.
A replacement pod needs its own state directory and pod-specific `WORKER_ID`.
Losing the state directory also loses unsent results, so the old lease must
expire. An initialization marker detects a missing state file and the worker
fails closed. A crash between writing the marker and the first state file also
fails closed. Recovery requires a fresh state directory and a new server identity;
the generated identity in a fresh directory provides this. Do not share an
identity or state volume with another worker.

Before each claim the worker persists a claim marker while retaining the most
recent generation intent. After an interrupted claim, a returned lease can be
processed if it differs from that retained intent: no generation start could
have been sent for it before the intent was saved. Before requesting a
generation start, the worker persists the task and lease as an intent using a
synced atomic replacement. Only a matching,
unambiguous dispatch grant permits one model call. A restart with an intent
never starts or generates again on that lease. After generation, the worker
persists the submission ID and result before sending them. A restart replays
that exact saved result before polling; no model call is repeated.

A filesystem must support exclusive advisory locks, atomic replacement,
file and directory fsync, and durable writes for this guarantee. The state
directory must remain writable and survive container restarts for the same
worker identity. An appropriately configured pod-local volume can meet that
minimum but will not survive pod replacement. The image runs as UID 10001, so
the mounted directory must be writable by UID 10001. The current deployed v1 manifest
does not configure the required v2 state volume. Before a v2 rollout, coordinate
a named cluster operator, stop older scalers, upgrade both the API and
coordinator, and leave scaling disabled pending compatible support.

## Run with Ollama

Set `OLLAMA_BASE_URL` and `OLLAMA_MODEL` in your environment. The worker runs on
macOS and Linux. Each generation has a 120-second deadline by default. Set
`OLLAMA_TIMEOUT` to change it, up to the Worker API contract's 180-second limit.

Generate a sample proposal with Ollama before connecting to the Story API.

```sh
python3 -B -m worker --check-ollama
```

Once the Story API is available, set `STORY_API_URL` and a unique `WORKER_ID`
for each running worker process. Start the worker from the repository root.

```sh
python3 -B -m worker
```

In v1, the worker discards a submission after HTTP 409 and resumes polling.
A model error or result failure after the configured v1 retries exits the
process with an error. A response capped by Ollama's output token limit is a
model error even if it contains valid JSON. If a result acknowledgement is
lost, v1 retries the same submission body without rerunning generation. In v2,
restart replays the saved result. The API can reassign a task when its lease
expires.

## Build for cloud3

From the repository root, build a Linux ARM64 image for the standalone worker
and check that its command line starts.

```sh
docker buildx build --platform linux/arm64 --load -t co3219-continuity-worker:local worker
docker run --rm co3219-continuity-worker:local --help
```

For the Ollama smoke test, set `OLLAMA_BASE_URL` and `OLLAMA_MODEL` to values
reachable from the container. The worker image runs as UID 10001.

```sh
docker run --rm -e OLLAMA_BASE_URL -e OLLAMA_MODEL co3219-continuity-worker:local --check-ollama
```

For task polling, also pass `STORY_API_URL` and a unique `WORKER_ID` with
`-e` and omit `--check-ollama`. Coordinate the image transfer and workload
configuration with Jayden before applying it to the shared cluster.
