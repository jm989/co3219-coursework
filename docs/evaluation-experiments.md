# Coordinated evaluation experiments — preparation

This is a plan for issues #18/#19, not evidence of an executed experiment.
`docs/evaluation-runner.md` defines the existing bounded workload, its options,
limitations and private-output handling. The local fixture evidence uses fixed
worker responses and disposable services; it does not establish K3s, real-model
performance or recovery. Real experiments depend on #16/#17, a successful first
real round, an agreed workload and a named operator/window with Siji. No command
here authorises a shared mutation or outage.

## Common preparation and evidence

Agree the operator, start/end and stop criteria, workloads and concurrent users,
worker target/capacity, placement, recovery and communications. Record actual
source/image identities, nodes, worker identities/replicas, model/configuration,
resource requests/limits, API/DB health and clock sources before each run.
Preserve the original configuration and agree a tested restoration path. Ensure
an independent evidence collector and private output storage survive replacement
of the component under test. Do not store credentials or unreviewed story text
in Git. Capture UTC timestamps for correlation and monotonic elapsed time on the
same host for durations; note clock skew and missing samples.

Use fresh labelled stories and the existing evaluator with fixed stories,
concurrency, deadlines and polling settings across comparisons. Retain every
case, error, timeout, uncertain write and actual observed final state. Preserve
round/task/lease/submission IDs, story base/final versions, history counts and
pre/post readiness. Verify terminal canonical and audit state with read-only SQL
where available. The runner never retries ambiguous story creation; round retries
reuse its recorded key and prompt. A client timeout does not cancel server work:
inspect any recorded IDs and wait for a terminal state before considering another
run. If an ambiguous creation has no returned ID, preserve the partial output and
reconcile through the agreed operator using labels and authoritative records; if
the outcome cannot be identified, mark it unresolved and do not blindly retry.
Missing telemetry is unavailable, not zero. Runner metadata about model,
source and worker count is operator-declared; corroborate independently.

## Experiment matrix

| Scenario | Procedure after agreement | Measurements and acceptance oracle |
| --- | --- | --- |
| Baseline and concurrent load | Run a quiet baseline then repeat with chosen bounded concurrency; keep configuration and total work fixed. | Per-case outcomes, end-to-end latency, completed rounds per full wall time, queue/lease counts and pod CPU/RAM where available. Each accepted round has one version increment and matching history; rejected/failed work does not append. Retain all failures in denominator and report workload size. |
| Worker loss during active lease | Identify an active task and record its lease/worker, then the operator replaces only the agreed worker pod. Keep authority and other workers healthy. | Record loss, lease expiry, new lease/worker and terminal times; measure expiry-to-reclaim and loss-to-terminal. The old lease cannot submit a new result; the task completes at most once and accepted passage/history occurs once. A pod replacement is not a node failure. |
| API or coordinator restart | With a tracked active round, restart one agreed component at a time; retain collector outside the restarted pod. | Record outage/readiness and round recovery or explicit bounded failure. Check durable task/results and canonical history; a lost response or restart must not duplicate a submission or commit. Inspect uncertain writes before retrying. |
| Authority unavailable | In a separately agreed safe method, temporarily make the authoritative DB or API unavailable to the selected test clients; avoid destructive disk, PVC or VM actions. | Record outage/recovery and failed requests, then verify no conflicting committed versions and one latest canonical state. Application unavailability is expected; this does not establish database high availability. |
| Scaling | After agreed #19 prerequisites and observe-only verification, compare identical workload/settings at agreed fixed worker counts, then separately test bounded policy scale-up/down in its operator window. | Record desired/ready replicas, eligible/pending/leased tasks, queue age, CPU/RAM, latency and full-wall-time throughput, plus timing of changes and cooldown. Verify bounds and successful work; observations alone do not prove safe drain or increased throughput. |
| Node outage | Only after explicit separate approval of a controlled node disconnect and recovery plan. Protect cloud1/database and preserve console access. | Record node/pod readiness, placement, availability and recovered tasks with timestamps and pre/post state. A worker-pod deletion is not a node outage; neither proves physical disk-loss recovery. |
| Application backup | After accepted real versions exist, take an agreed private backup and restore into an isolated, new database using the existing backup instructions. | Record source/backup identity and checksums, restore commands and compare selected canonical story, facts, versions and audit counts. Never restore over live data. This verifies that backup/restore instance, not automatic failover. |

For each scenario define the exact target and a case-specific stop condition
before starting. For the authority-unavailable scenario, agree an outage duration and scope limit
in advance; abort if either is exceeded. Abort on unexpected shared impact,
unplanned authority loss, missing collector, inability to restore, inconsistent
versions or operator request.
Stop new workload, preserve partial evidence, and restore the agreed prior
replicas/configuration or connectivity through the named operator; verify
readiness and canonical state before declaring the window closed. Do not infer
success from pod readiness alone. No destructive disk/VM/PVC deletion is part
of this plan. Report unexecuted, failed and inconclusive cases explicitly.
