# Demo operator checklist

Prepared for issue [#21](https://github.com/jm989/co3219-coursework/issues/21); this checklist is not a record of a completed demo. Review the latest [setup log](coursework-setup-log.md), [evidence index](evidence-index.md), and linked issues before execution. Agree a single cluster operator and window with both contributors before deployment, workload, scaling or failure actions. Record timestamps, source/image identities, environment, commands, outcomes and limits; keep credentials and Secret values out of recordings and evidence.

## Prerequisites

- [ ] Confirm cloud3 image receipt, checksum, import and handover with Siji; confirm the shared operator window before applying any manifests. Follow the [worker pilot runbook](../k8s/worker/README.md).
- [ ] Verify the real deployed proposal/review round and its durable commit under [#17](https://github.com/jm989/co3219-coursework/issues/17); distinguish a readiness response and version-zero story from a completed model round.
- [ ] Agree the scenario and evidence collection for recovery and scaling under [#18](https://github.com/jm989/co3219-coursework/issues/18) and [#19](https://github.com/jm989/co3219-coursework/issues/19). Complete [#20](https://github.com/jm989/co3219-coursework/issues/20) as applicable. If unavailable, state the missing evidence.
- [ ] Confirm which interface is connected to the persistent backend. The local prototype at port 8080 was process-backed; its observed demo state does not establish persistent integration.

## Prepared read-only placement checks

On the agreed control-plane host, after confirming the target context and operator window, the operator may run the following commands. They are prepared checks, not results from this checklist:

```sh
sudo k3s kubectl get nodes -o wide
sudo k3s kubectl get pods -n storytelling -o wide
sudo k3s kubectl get deployments -n storytelling
```

Expected: the intended nodes are Ready, the relevant pods are Ready on the intended nodes, and Deployment ready counts match the agreed pilot configuration. Record actual output and investigate discrepancies; these checks alone do not establish application correctness. For scenario-specific commands and acceptance checks use the linked runbooks after prerequisites are met.

## Proposed demonstration order

1. Both contributors identify their own components and the operator. Display node and pod placement and the source/image versions, avoiding environment variables, credentials and private material.
2. Demonstrate a real model-backed proposal and independent review, then show the accepted result and its PostgreSQL version/history evidence. Capture request/round identifiers and actual outcome. Use the agreed runbook and workload window; do not describe fixture output as real generation.
3. If verified, show concurrent users or new state, conflict/retry handling, resource observations, scaling and worker recovery. Record the scenario, settings, observations and limitations. If a prerequisite is missing, say so rather than presenting a simulation as a deployed result. The [evaluation runner](evaluation-runner.md) describes evidence collection and its limits.
4. Explain the implementation's actual deployment and availability limits, and separately identify proposed capacity, replication and redundancy as design rather than measurements.
5. Record a dry run on the final environment. Replay the exported video to check readable evidence, audio, both participants and absence of secrets. Assign one group video uploader and verify the receipt.

Each contributor independently prepares and submits their own report, references, contribution reflection and AI-use acknowledgement. Confirm the current brief's limits, destinations and deadlines, then verify each actual submission receipt. This shared checklist contains factual technical preparation and does not supply assessed prose.
