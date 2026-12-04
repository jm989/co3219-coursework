# Workload evaluation runner (Jayden, issues #18/#19)

`python -m story_api.evaluate` submits one round per fresh, labelled story.
The default workflow is the v1 proposal/review slice. It measures concurrent API workloads without claiming tasks,
calling Ollama, controlling workers or changing Kubernetes resources. It uses the
existing API and coordinator. An independent reviewer must be available: declare
at least two distinct total workers for the current workflow.

## Three-role v2 option

Use `--workflow three-role-v2` explicitly for a v2 workload; omitting it retains
v1. Declare at least three total workers with `--workers` for v2 and confirm the
actual role/capability configuration independently. The option adds the workflow
to each round request, including retries, and records it as operator-declared
context. It does not select or deploy workers. With `--verify-db`, the evaluator
checks persisted workflow, bounded tasks/leases/starts, stored contribution and
candidate lineage, independent reviews, canonical history and the selected
approved candidate. Starts are server records, not independent proof of the
number of model calls. Rejected and failed cases may have partial stage records;
all terminal cases must have no active tasks. Without `--verify-db`, database
integrity is reported as not requested rather than inferred from HTTP.

This local tooling change does not perform a live workload. The coordinated
window, v2 rollout and verified worker capabilities remain prerequisites. The
standalone evaluator can be copied into the API pod as described below after
checking the exact merged source hash; copying/running it requires the agreed
operator window and does not upgrade the deployed application image.

## Verified scope

The committed `docs/evidence/2026-12-03/evaluation-local-fixture.json` is a local
measurement against disposable PostgreSQL, actual HTTP API/coordinator processes,
and two fixed-response worker threads. It is **fixture evidence**, not a K3s or
real-model performance result. Reproduce with the test command below. The source
hash in each artifact identifies the runner; `--application-commit`, `--workers`,
`--model`, environment and inference type are operator declarations. The runner
does not independently establish the deployed code, actual agent count or model
used. Kubernetes snapshots can supplement these declarations.

Live workloads remain dependent on #16/#17 and an agreed operator/window. They
write labelled stories to the real application. Tell Siji the intended workload
and agree whether other users, deployments and the scaler should remain active.
Do not apply a worker/scaler or inject a failure through this runner.

## Local validation on the Mac

From a clone with the development dependencies installed:

```bash
.venv/bin/python -m pytest -q tests/api/test_evaluate.py
```

The fixtures create a private temporary PostgreSQL cluster with all migrations
and `story_app`, launch a localhost API, and remove their database afterward.
They do not connect to shared K3s or Ollama. The optional environment variable
`EVALUATION_FIXTURE_OUTPUT=/absolute/path/to/new-fixture.json` exports the successful
three-case fixture from that test. Keep its provenance with the file.

For an already running **local** API, coordinator and two fixture workers:

```bash
.venv/bin/python -m story_api.evaluate \
  --api http://127.0.0.1:8000 \
  --environment local --inference fixture --label local-baseline \
  --stories 4 --concurrency 2 --workers 2 \
  --timeout 120 --output /tmp/co3219-local-baseline.json
```

This command does not start those services. `--stories` sets the number of fresh
stories (1..100); `--concurrency` bounds concurrent cases (1..16). Each case gets a
fresh deadline when its execution starts, rather than while waiting in the
executor queue. The default deadline is 600 seconds, poll interval 1 second, and
HTTP timeout 5 seconds. `--poll-interval` and `--http-timeout` permit explicit
adjustments. Keep those settings identical when comparing runs.

## Live execution procedure (prepared; not executed)

1. Agree the window and confirm #17 completed one real round. Record deployed
   image/source, worker IDs/replicas/nodes and model configuration. Confirm the
   API and authoritative PostgreSQL are healthy. Use a quiet baseline first.
2. Use an execution environment that can reach the private ClusterIP and, for
   SQL checks, has the existing runtime `PG*` environment plus psycopg. The
   cloud1 VM shell does not inherit the API pod's database environment. Avoid
   copying credentials into Git, CLI arguments or handover text.
3. The original deployed backend image (7def0f4) lacks this new module. After
   fetching merged main, copy the single module to `/tmp/co3219-evaluate.py`
   inside the **API** pod, which already has Python, psycopg, `story_app` and
   private service access. `/tmp` is the manifest's writable temporary volume.
   This file is a temporary evaluation tool; it does not replace application
   code. Coordinate this copy and run with the operator. Check `/tmp` space first.

For example, on **cloud1**, after transferring the verified merged module from
`story_api/evaluate.py` on the Mac to `~/co3219-evaluate.py`:

```bash
sudo k3s kubectl cp "$HOME/co3219-evaluate.py" \
  storytelling/ACTUAL_API_POD_NAME:/tmp/co3219-evaluate.py

sudo k3s kubectl exec -n storytelling ACTUAL_API_POD_NAME -- \
  python /tmp/co3219-evaluate.py \
    --api http://story-api.storytelling.svc.cluster.local:8000 \
    --environment k3s --inference real --label baseline-two-workers \
    --stories 4 --concurrency 2 --workers 2 --model qwen3.8:27b \
    --application-commit ACTUAL_DEPLOYED_SOURCE_COMMIT \
    --verify-db --output /tmp/evaluation-baseline-two-workers.json
```

Replace the pod name and source commit with observed values, not `main` by
assumption. Check the source file's SHA256 before and after copying. The example
uses two total pilot workers and does not represent the final three-role fleet.
`kubectl cp` requires tar in the container. If unavailable, use `kubectl exec -i`
and Python file writing through stdin with a new exclusive destination; do not
paste credentials. Never rerun an uncertain workload merely because SSH closed.

Copy the JSON evidence back out before the pod is replaced (the temporary
volume is not durable), inspect the file, and check the final canonical versions
using its recorded IDs. Keep the output private until reviewed for repository
publication. A pod restart can lose this temporary file; for a fault scenario
that replaces the API pod, run the driver in a separate prepared environment,
not in the pod being replaced. This runner does not provide a resumed workload.

## SQL and resource evidence

`--verify-db` uses libpq `PG*` configuration and **requires `story_app`**. It runs
read-only REPEATABLE READ checks, with connection/statement/lock timeouts. It
verifies canonical API/SQL agreement, initial/final history content and facts,
exactly one accepted round commit, independent author/reviewer submissions and
no active tasks after a terminal round. It records task/submission/lease IDs,
attempt counts and initial task queue wait (first lease creation minus task
creation). Negative waits are flagged as a clock anomaly and excluded from
latency aggregates. Queue wait is not model latency or lease-recovery duration.
The runner makes fresh controlled stories; concurrent manual edits to these
stories will fail its expected one-round integrity checks. SQL verification is
optional; API-only output explicitly says `database.status=not_requested`.

`--metrics kubectl` uses the current kubectl context; `--metrics k3s` uses
`sudo -n k3s kubectl`. Use these only where the binary, context and read access
already exist. The API pod deliberately lacks those privileges and should run
without this option. For pod-based evaluation, collect separate timestamped
`kubectl get pods,deployments -n storytelling` and `kubectl top` evidence on
cloud1 before/during/after the agreed run. Do not grant cluster credentials to
the API container just to collect metrics.

When available, the optional collector runs only `get pods,deployments`,
`top pods --containers` and `top nodes`. It strips env, args and annotations;
retains node placement, images, readiness, replicas and CPU/memory requests/limits;
and captures CPU/RAM text before, periodically during and after a run. Missing
metrics, denied access and timeouts are recorded as unavailable, without stderr
or fabricated zeroes. Each command is bounded to six seconds. Top output is
capped at 8 KiB per check; all resource samples have a 4 MiB budget with explicit
truncation flags. Collection adds measurement overhead and may affect small
runs. These are sampled resource values, not a continuous peak or model/GPU
profile. Check timestamps for actual overlap with the workload.

## Reading the output

The JSON file is created exclusively, mode 600, before sending HTTP requests.
It is atomically checkpointed after IDs and case transitions, and at completion.
It includes UTC timestamps, monotonic elapsed times, per-case IDs/idempotency
keys, event identifiers, final version/content hash, HTTP status counts,
outcome/integrity counts and optional SQL/resource evidence. It omits story text,
credentials, upstream error bodies and database driver diagnostics. Hard process
termination can leave a partial file with `summary=null`; HTTP counters reflect
the last saved checkpoint. Inspect each case rather than treating it as a full
run. Never overwrite an earlier artifact.

- `completed_rounds` counts observed completed statuses. `successful_rounds`
  also requires all requested API/SQL integrity checks to pass. Rejections,
  stale/failed rounds, request failures, timeouts and interrupted cases remain
  in the denominator and outcome counts.
- Throughput is rounds per full concurrent workload wall second, including
  HTTP polling and integrity checks. It does not divide by summed latencies.
  Pre/postflight readiness and before/after metric capture are outside this
  interval; ongoing metric collection/checkpointing can add overhead.
- Observed round latency starts with round submission and ends at the first
  terminal response. It includes retry/poll delay. Server round duration uses
  persisted created/finished timestamps. Neither isolates model generation.
- Latency p50/p95 use nearest-rank values for successful verified cases only,
  with a sample count. Always report outcome counts beside these values;
  failures are not fast successful rounds. Missing measurements are null.
- CLI exit 0 means every requested case completed and passed its requested
  integrity checks; 1 means the run was partial/failed, 130 means interrupted.
  Check `postflight_api` and resource availability separately from this exit
  code. Configuration/output reservation errors exit 2 before workload writes.

Story creation is sent **once** because the endpoint has no idempotency key. A
lost response records `write_outcome_unknown`; reconcile the unique run-prefix
story title before creating a replacement. Round creation can retry up to three
times, only for transport/408/429/5xx failures, using the exact same recorded key
and prompt. Polling retries transient failures within its deadline. Permanent
4xx and invalid responses remain failures. Uncertain malformed write responses
also need reconciliation; the flag cannot prove a request was rolled back.

Timeouts and Ctrl-C/SIGTERM do **not** cancel server work. Recorded story/round
IDs remain the reconciliation keys; pending rounds can still commit after the
runner stops. In-flight requests, bounded SQL checks and resource commands can
delay exit. Do not inject outages using this CLI. Deliberate worker loss,
authority failure, node outage and recovery measurements remain separate,
coordinated issue #18 experiments using the existing failure tests as guidance.

For scaling comparisons, use equal story count, concurrency, prompt/model,
context limits, warm/cold conditions and background activity. Record repeats,
CPU/RAM, queue wait and throughput. Compare two versus more total workers only
after agreeing capacity and image availability. A single total worker cannot
complete this independent-review workflow. All agents share the Mac model
service, which may be the bottleneck; more worker replicas need not increase
inference throughput. This runner does not establish theoretical 1000-agent
capacity, narrative quality, high availability or the full three-role workflow.
