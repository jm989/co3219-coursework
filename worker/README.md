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

The handlers in [continuity.py](continuity.py) take the current story text and
a function that returns a model reply for a prompt. The review handler also
takes the proposed continuation. A malformed reply raises `ValueError`.
The proposal fields and the `accept` and `revise` verdicts are provisional
handler values.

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
an error. The API can reassign the task when its lease expires.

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
