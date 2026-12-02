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

The polling worker still claims `propose` and `review` and defaults to continuity.
Its result builder accepts a role as a Python argument for local tests and
integration. API task fields and scheduling for additional roles and phases
remain under joint review in [issue #7](https://github.com/jm989/co3219-coursework/issues/7).

For the coordinator follow-up, assign each candidate to an independent worker
for review. Start with one revision per candidate, carry `revisions_used`
forward, and assign a fresh independent review whenever refinement returns
`needs_review`. Pass only `accepted` passages to the commit step. If every
candidate reaches `failed`, record a failed round and retain the base version.
The Python handler computes one step from the supplied review. The coordinator
owns role assignment, durable counters and story commits.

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

The worker discards a submission after HTTP 409 and resumes polling. A model
error or a result failure after the configured retries exits the process with
an error. A response capped by Ollama's output token limit is a model error
even if it contains valid JSON. If a result acknowledgement is lost, the worker
retries the same submission body without rerunning generation. The API can
reassign the task when its lease expires.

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
