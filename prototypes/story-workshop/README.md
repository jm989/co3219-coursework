# CO3219 Story Workshop

Local prototype for the storytelling application. Demo mode uses scripted inference and process-local story state. The plot worker deliberately introduces a contradiction so the review and revision path is repeatable. The demo focuses on workflow mechanics, so different prompts can produce the same prose. The prototype code and tests were developed with Codex assistance.

## Run the demo

From this directory, use Python 3.14 and run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python tests/smoke.py
```

To start the interface and all three demo workers together, run `bash run-demo.sh`. Press Ctrl+C to stop the four services. To run the services separately, start each command in its own shell with the virtual environment activated:

```sh
AGENT_ROLE=plot python -m uvicorn storytelling.worker:app --port 8101
AGENT_ROLE=character python -m uvicorn storytelling.worker:app --port 8102
AGENT_ROLE=continuity python -m uvicorn storytelling.worker:app --port 8103
python -m uvicorn storytelling.coordinator:app --port 8080
```

Open [Story Workshop](http://127.0.0.1:8080/?story=demo) in two tabs. Submit a request, open the corresponding round and look for the review requiring a key, the plot revision, and the newly committed story version in both tabs. Open a third tab after the commit to see the latest version. The same origin serves the web interface and coordinator API.

## How a round works

The coordinator enqueues the request and reads the latest story and version when the round starts. Each worker receives a task with its role, the story snapshot, the user prompt and any proposals or feedback needed for that phase. Workers validate structured output before returning it. Independent reviewers can reject a contribution and request a revision. When several contributions pass, a worker combines them and a different worker reviews the result. Failure to obtain an approved candidate leaves the story unchanged. Only the coordinator submits a conditional commit, and a stale version triggers one full regeneration against the latest state. The UI polls the story and activity independently through separate API endpoints.

One consumer dispatches worker requests serially to accommodate the single inference host. Up to eight rounds can wait in the queue. Worker health endpoints allow process checks, and task events show assignment, completion and failure. Duplicate request results are cached per worker process for the most recent 32 tasks. The demo coordinator restarts with an empty queue and the seed story.

## Live inference and backend

After confirming Ollama's current address and installed model from cloud3, set `INFERENCE_MODE=ollama`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` and optionally `OLLAMA_TIMEOUT` on the three workers. The settings in [.env.example](.env.example) can be exported by a shell or injected by the deployment. If Ollama reports that structured output is unavailable, the client includes the schema in the prompt and still validates the returned JSON. Each model call has a bounded deadline and can retry once on connection, timeout, or selected transient HTTP errors. The worker limits inference to one active request per process. Keep one coordinator when using the current design. The mock remains the default.

[Integration requirements](integration.md) lists the details needed to wire Jayden's backend and run the cluster demo. The existing application factory accepts a `StoryBackend` implementation.

## Scaling and evaluation

Additional stateless worker replicas can improve scheduling availability. With one serial dispatcher and one model host, replicas alone cannot raise inference throughput. At higher load, use a durable task queue with leased jobs and idempotent results, and scale workers and inference servers based on queue depth and generation latency. Preserve conditional commits in PostgreSQL and use a stable round ID to distinguish an already-applied update from a stale one. Replicated PostgreSQL with controlled failover, replicated storage and an HA control plane address separate infrastructure failure modes.

The local smoke test exercised two requests on separate client connections and four HTTP processes. Its timings use scripted inference. Cluster testing needs pod placement and replacement observations, cloud3 connectivity, latency percentiles and throughput under concurrency, resource use, and a comparison of one versus multiple workers with the same Ollama capacity.
