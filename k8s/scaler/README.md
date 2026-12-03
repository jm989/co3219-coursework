# Bounded worker scaling — issue #19

A Linux ARM64 image containing the scaler and evaluator was built and smoke-tested
locally from source bbca058; see `docs/evidence/2026-12-03/scaler-evaluator-image.json`.
Kubernetes server validation, RBAC apply, live replica changes and performance
measurements remain pending. Keep #19 open until its live acceptance is evidenced.
The existing deployed API/coordinator image is unchanged.

## V2 compatibility and rollout gate

Before applying migration 005 or enabling v2 round creation, a coordinated
operator must stop any older scaler and keep it disabled. Older images do not
recognise v2 work and can scale down workers during a v2 round. The updated
scaler refuses replica changes whenever the v2 schema exists, even with no
active v2 rounds; observe mode remains available. This guard does not protect
an older running binary. Scaling v2 requires separate compatible implementation,
review and a coordinated rollout; issue #19 live acceptance remains open.

## Scope and policy

`python -m story_api.scaler` reads the PostgreSQL task queue and controls one
explicit, homogeneous worker Deployment. It uses the existing `propose`/`review`
protocol and does not modify worker code or expose a scaling API to browsers.
Both task phases count. Only active rounds with current matching story versions,
valid snapshots and an unexpired 15-minute deadline contribute demand. Completed,
cancelled, failed and obsolete tasks are excluded. Expired leases are pending
work; unexpired leases are busy workers. A review must reference a saved proposal.

The policy uses pending plus leased tasks divided by tasks-per-worker. Old queued
work can request another replica; pending independent review keeps a floor of two
identities. Configured min/max bounds always apply, with a hard maximum of eight.
An unready/unsettled target prevents growth. Downscaling happens only after both
the eligible queue and active leases have remained empty for a full cooldown.
The cooldown also separates successful changes and starts afresh on restart or
an observed manual replica change. Default observation settings are 1..2 replicas,
one task per worker, a 10-second sample interval, 60-second cooldown and a
30-second age threshold. These defaults are a small-pool example, not a measured
capacity allocation or the application's required total agent count.

Exactly one scaler runs initially (one replica, Recreate strategy). A session
advisory lock permits one active scaler per namespace/database, including an
accidentally started controller for another target. Losing the DB connection
stops writes; reacquisition starts a fresh cooldown. Each scale PATCH tests the
observed Kubernetes resourceVersion and replica count atomically; the Deployment
and Scale GETs must also share a resourceVersion so identity/resource validation
cannot use an older template than the subsequent PATCH. A conflict is
left for a fresh sample rather than overwriting an operator's change. An
in-flight request remains subject to Kubernetes's optimistic concurrency; this
is not a distributed fencing/consensus service. Idle checks are sampled, not a
worker-drain handshake: work arriving between the final observation and a
scale-down can still lose a worker. Its durable task must recover through the
existing lease timeout; demonstrate that separately in the live failure tests.

## Agree the worker target with Siji

Before enabling this controller, agree the worker Deployment name, placement,
capacity budget and min/max. It is not installed until #16/#17 provide a working
worker/real-round baseline and a named shared operator window is reserved.
No worker Deployment name is assumed. Only the current pool advertising both
`propose` and `review` is supported; future phase/role pools need an agreed demand
allocation before using this controller. Two independently controlled overlapping
pools would count the same work and are deliberately excluded from this slice.

Every worker process must have a distinct identity. The controller requires one
explicit worker identity per pod, sourced from the Kubernetes pod UID:

```yaml
env:
  - name: WORKER_ID
    valueFrom:
      fieldRef:
        fieldPath: metadata.uid
```

This is a proposed worker-deployment prerequisite for Siji, not a change applied
to his files. A literal/shared WORKER_ID is rejected. All regular containers in
the target must declare positive CPU/memory requests and limits. The operator
must budget for the maximum replicas, rollout surge, existing workloads and VM
headroom. Kubernetes scheduling and the unready-capacity guard limit growth, but
the scaler does not measure free host RAM or infer a safe capacity automatically.
Use conservative bounds for cloud3 on Siji's 8GB Mac.

Keep at least three agent instances across the full application for the
coursework demonstration. If this is the only worker pool, choose a minimum of
at least three and a maximum that verified resources can support. The 1..2 example
is appropriate only for a subpool when other workers preserve that fleet minimum.
Apply mode and the renderer require explicitly supplied min/max values.

## Local verification

From the repository root, using Python 3.14 and PostgreSQL 17:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r story_api/requirements-dev.txt
.venv/bin/python -m pytest -q tests/api/test_scaling.py -p no:cacheprovider
.venv/bin/python -m scripts.demo_scaling
```

Tests exercise isolated real PostgreSQL queue filtering/read-only transactions,
exclusive advisory leadership, simulated Kubernetes transport/preconditions,
policy bounds, cooldown/idle stabilization and manifest/RBAC preparation. The
demo simulates queue samples and successful replica changes (1 -> 2 -> 1).
It makes no Kubernetes/database/model requests. These are not live scaling or
latency/throughput measurements.

## Build and render without applying

Use the existing backend Dockerfile from the reviewed scaler commit: its Python
module copy includes the controller. Build a new ARM64 image with that commit's
tag, test it and import it on cloud1 using the backend runbook. The already
deployed `git-7def0f4` image does not contain this scaler. Do not replace the
running API/coordinator merely to add the separate scaler Deployment.

Set `image`, `worker_deployment`, `min_workers` and `max_workers` to the actual
built image and agreed pool settings. Render outside Git:

```bash
render_dir=$(mktemp -d /tmp/co3219-scaler.XXXXXX)
.venv/bin/python -m scripts.render_scaler --image "$image" \
  --target "$worker_deployment" --min-replicas "$min_workers" \
  --max-replicas "$max_workers" --output "$render_dir"
```

The renderer rejects unbuilt/latest images, protected backend targets and
nonempty output directories. It writes only a ServiceAccount, namespace Role,
RoleBinding and observe-only scaler Deployment. The Role permits `get` on that
named Deployment and `get,patch` on only its scale subresource. No wildcard,
Secret-reading, pod mutation, node or cluster-admin permissions are granted.
The pod uses the existing private runtime Secret, not admin credentials. Its SQL
transactions are read-only, but the shared story_app credential still has its
normal application grants; a dedicated read-only DB login is a future hardening
option, not claimed here.

## Coordinated rollout and enablement

On cloud1 in the agreed window, first capture target manifest/image/revision,
replica count, resource allocations and node/pod health privately. Verify unique
WORKER_ID wiring and the full-fleet minimum with Siji. The target is not changed
by the renderer. Server-validate the rendered resources and verify authorization
before applying them:

```bash
sudo k3s kubectl apply --dry-run=server -f "$render_dir/scaler.yaml"
sudo k3s kubectl apply -f "$render_dir/scaler.yaml"
sudo k3s kubectl auth can-i patch deployment/"$worker_deployment" \
  --subresource=scale -n storytelling \
  --as=system:serviceaccount:storytelling:story-worker-scaler
sudo k3s kubectl logs -n storytelling deployment/story-worker-scaler
```

Observe mode is the default. Check samples, target, queue eligibility, requested
versus available capacity, and the startup cooldown first. The DB readiness probe
only checks schema/login; a Ready pod does not prove successful Kubernetes access
or scaling progress. Inspect its JSON samples for `unavailable`, `conflict` or
`standby` before proceeding.

To enable mutations, deliberately add `--apply` to the rendered scaler container's
args, retaining explicit min/max and all other settings. Review that one change
and reapply in the same coordinated window. Do not run an HPA or another scaler
against the target. Workers and browser clients receive no scaling permissions.
Each sample logs UTC time, eligible pending/leased work, pending reviews, oldest
age, current/available/desired replicas, reason, mode and whether a PATCH succeeded.
No task text, model prompts, passwords or bearer tokens are logged. Unavailable
samples include an error class and, for Kubernetes HTTP errors, its status code,
without returning driver diagnostics or response bodies.

## Live measurements and rollback

After a successful real round, submit a controlled set of separate story rounds
through the real API; same-story serialization is intentional. Record workload,
source/image digests, worker IDs, task/round IDs, version/history counts and start/
finish times. Compare one versus multiple workers with the same model settings
and inference capacity. Collect scaler samples and resource observations:

```bash
sudo k3s kubectl get deployments,pods -n storytelling -o wide
sudo k3s kubectl top nodes
sudo k3s kubectl top pods -n storytelling --containers
sudo k3s kubectl logs -n storytelling deployment/story-worker-scaler
```

Use equivalent model warm/cold conditions and measure queue wait, round latency,
completed rounds/second, CPU and RAM before/during/after the workload. Show bounded
scale-up, no duplicate commit/claim, and cooldown scale-down. If metrics-server
is unavailable, record that limitation rather than inventing measurements. The
single model host with OLLAMA_NUM_PARALLEL=1 can limit inference throughput;
adding workers does not imply faster generation. Distinguish fixture mechanics
from real inference and measured capacity from theoretical scale.

To stop control, scale only story-worker-scaler to zero and wait for its pod to
terminate/release the DB lock. Then the named operator can restore the recorded
worker replica count in agreement with Siji and check health. Do not scale/delete
PostgreSQL, the API or coordinator as a scaler rollback. Keep the named Role and
ServiceAccount restricted; remove these scaler resources later only if agreed.

References: [Kubernetes scale subresources](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/update-api-object-kubectl-patch/),
[resource versions](https://kubernetes.io/docs/reference/using-api/api-concepts/#resource-versions),
[resource names in RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources).
