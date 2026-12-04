# CO3219 architecture and setup log

Authoritative shared log: `docs/coursework-setup-log.md` in the coursework Git repository. Merged `origin/main` is the shared baseline; branch additions are pending until merged. External copies and ChatGPT Sources are dated snapshots. Read dated entries in order. Earlier setup commands and pending items describe their historical state.

Working technical record for Jayden and Siji. Update confirmed results and retain dated issues as setup progresses. Individual assessment reports must be written independently; acknowledge AI assistance in design and development as required by the brief.

## Agreed architecture

- Three Ubuntu ARM64 VMs connected through an existing Tailscale tailnet.
- cloud1: K3s server, PostgreSQL, story API and coordinator, initial plot agent.
- cloud2: K3s worker, character and dialogue agent, monitoring, second API replica.
- cloud3: K3s worker on Siji's Mac, initially one continuity and refinement agent.
- Jayden's Mac: M3 Max, 36 GB RAM, local language model planned through Ollama.
- Siji's Mac: M3, 8 GB RAM (corrected from an earlier 16 GB estimate). Initial cloud3 allocation proposed: 2 GB RAM and 2 vCPUs; actual allocation requires confirmation.
- PostgreSQL stores authoritative versioned story state, tasks, proposals and reviews. Commit version checks prevent stale proposals from overwriting newer state.
- K3s manages containers; application coordination manages proposal and review rounds.
- Single database, single K3s server and single model service remain failure dependencies. The three VMs occupy two physical computers.

## Node inventory

| Node | Owner | Tailscale IPv4 | Ubuntu username | Role |
| --- | --- | --- | --- | --- |
| cloud1 | Jayden | 100.117.225.32 | jm989 | K3s server |
| cloud2 | Jayden | 100.91.91.40 | jm989 | Planned worker |
| cloud3 | Siji | 100.112.100.107 | To confirm | Planned worker |

## Confirmed progress

- Ubuntu 22.04 ARM64 installed on Jayden's VMs; Siji connected cloud3 to the tailnet.
- Tailscale ping from cloud1 to cloud3 succeeded through the London DERP relay. Direct connectivity was not established during that test.
- K3s installed on cloud1; pasted node output showed Ready and control-plane, but INTERNAL-IP was the UTM address 192.168.64.6.
- Dedicated coursework SSH key copied to cloud1 and cloud2. Automated SSH tests succeeded on 24 November.
- Both nodes require a password for sudo; automated privileged commands are currently unavailable.
- Read-only inspection on 24 November found no /etc/rancher/k3s/config.yaml on cloud1 and no K3s installation on cloud2.
- cloud2 inspection showed approximately 5.8 GiB RAM, a 19 GB root filesystem with 9.3 GB available, and active swap. Its UFW systemd service was active; actual firewall policy still needs checking with sudo ufw status.

## Current configuration issue

24 November: cloud1's intended K3s network configuration was missing. A candidate file was created at /home/jm989/cloud1-k3s-config.yaml with:

```yaml
node-name: cloud1
node-ip: "100.117.225.32"
advertise-address: "100.117.225.32"
flannel-iface: tailscale0
tls-san:
  - "100.117.225.32"
```

The user's latest install command was split at the filename, producing `config.yaml: command not found`. The user subsequently installed the file successfully and confirmed its contents with sudo cat. A restart command returned without output; the immediately following kubectl request to 127.0.0.1:6443 was refused. API readiness and service health need checking before joining workers.

## Next action on cloud1

Run each command separately inside cloud1. Copy commands without the shell prompt.

```bash
sudo mkdir -p /etc/rancher/k3s
```

```bash
sudo install -m 600 /home/jm989/cloud1-k3s-config.yaml /etc/rancher/k3s/config.yaml
```

```bash
sudo cat /etc/rancher/k3s/config.yaml
```

```bash
sudo systemctl restart k3s
```

```bash
sudo k3s kubectl get nodes -o wide
```

Checkpoint: cloud1 reports Ready and INTERNAL-IP 100.117.225.32. If initially NotReady, allow startup time and repeat the check.

## Remaining implementation stages

1. Verify cloud1 network configuration and node address.
2. Inspect worker firewall and swap settings; configure prerequisites and join cloud2 using cloud1's installed K3s version.
3. Prepare and join cloud3; verify all three nodes Ready.
4. Test cross-node pod networking, service discovery and container recovery.
5. Install and benchmark a local model; test VM access to its endpoint.
6. Implement PostgreSQL state, persistent tasks, version-safe commits and API.
7. Implement agent proposals, peer review, bounded revision rounds and coordination.
8. Add the web interface, concurrent-user updates and monitoring.
9. Measure performance, dynamic scaling and failure recovery; record limitations and prepare the group demonstration.

## Record keeping

Append dated outcomes after meaningful checks. Keep proposed configuration separate from verified deployment. Record contributions and AI assistance, and keep passwords, private keys and cluster join tokens out of this document.

## Latest troubleshooting result

24 November: configuration installed and contents verified by user output. The first kubectl check immediately after restarting K3s returned connection refused at 127.0.0.1:6443. This does not yet distinguish startup delay from a service failure. Next: check systemctl status and retry node listing; inspect recent K3s journal if the API remains unavailable.

## Cloud1 network checkpoint passed

24 November, approximately 17:17 UTC: user output confirms k3s.service active (running) and cloud1 Ready with INTERNAL-IP 100.117.225.32. The earlier API connection refusal cleared after startup. Logs show the Kubernetes service endpoint changing to the Tailscale address and an old tunnel to 192.168.64.6 closing. Metrics-server endpoint errors occurred during startup; current pod health has not yet been checked. Next: inspect system pods and cloud2 firewall/swap settings before worker installation.

## Cloud2 prerequisite checks

24 November: user confirmed `sudo ufw status` reports inactive. `swapon --show` reports /swap.img, 3.9 GB, 0 B used. Proposed next action: disable active swap and comment its /etc/fstab entry after backing up that file; completion remains pending. User requested explanations alongside all setup commands.

## Ghostty terminal compatibility

24 November: nano on cloud2 failed with `Error opening terminal: xterm-ghostty`. Proposed workaround: `sudo env TERM=xterm-256color nano /etc/fstab`, which selects a compatible terminal description for that editor process. Swap and fstab changes remain awaiting verification.

## Cloud2 swap preparation reported complete

24 November: user reported completing the swap preparation after the Nano terminal workaround. Verification output has not been supplied. Next planned stage: install cloud2 as a K3s agent with Tailscale node IP/interface and the same version observed on cloud1 (v1.37.2+k3s1). Join token must remain outside chat and documentation.

## Cloud2 joined successfully

24 November: user supplied kubectl get nodes -o wide confirming cloud1 and cloud2 Ready. Both run v1.37.2+k3s1. cloud1 is control-plane with INTERNAL-IP 100.117.225.32; cloud2 is a worker with INTERNAL-IP 100.91.91.40. The worker ROLES field displays <none>, which does not indicate a failure. Installation guidance used a root-restricted config.yaml with server address, agent join token, explicit node name/IP and flannel-iface tailscale0. Token values are excluded from this log. Next: join cloud3 using its own Tailscale IP, then test cross-node pod networking and service discovery; node readiness alone does not verify those paths.

## Cloud3 setup handoff prepared

24 November: created docs/siji-cloud3-setup.txt with command explanations, prerequisite checks, worker configuration and pinned installation version, plus server-side verification. The file contains a token placeholder only. Cloud3 installation and join remain pending confirmation.

## Shared status chat reviewed on 26 November

Reviewed ChatGPT chat Project Status Summary (6b05d630-7d68-83ed-9e76-91c213c262f5). User reported cloud3 successfully registered with K3s, then confirmed its VM was off when it appeared NotReady. Latest supplied system pod output showed CoreDNS, local-path-provisioner, metrics-server and Traefik ready/running on cloud1, service load balancer pods on cloud1/cloud2, and completed install jobs. A reported Running pod on offline cloud3 does not verify current availability. Latest assistant instructions proposed BusyBox HTTP test pods net-cloud1 and net-cloud2, fixed to their respective nodes. No subsequent pod creation output or cross-node HTTP result was present. Next: inspect those test pods before creating duplicates; then test HTTP both ways, DNS/service discovery and recovery. Repeat across physical computers when cloud3 returns. These observations derive from the shared chat, not a live machine inspection.

## First cross-node HTTP test passed

26 November: user confirmed net-cloud1 and net-cloud2 Running on their respective nodes. An HTTP request executed inside net-cloud1 to net-cloud2 pod IP on port 8080 returned net-cloud2. This verifies cloud1-to-cloud2 pod HTTP connectivity across two VMs on Jayden's Mac. Reverse direction, DNS/service routing and connectivity involving Siji's physical computer remain unverified.

## Reverse cross-node HTTP test passed

26 November: user confirmed an HTTP request executed inside net-cloud2 to net-cloud1 pod IP on port 8080 returned net-cloud1. Both HTTP directions between cloud1 and cloud2 now passed. Next: create a ClusterIP service targeting net-cloud2 and request it by DNS name from net-cloud1. Service/DNS results and connectivity to cloud3 remain pending.

## Private cloud requirements clarification sent

26 November, 17:32 Europe/London: at Jayden's explicit request, sent an email through university Outlook web to Dr Wil Ward, subject "CO3219 coursework: clarification of private cloud infrastructure requirements". Explained manually provisioned UTM VMs across two Macs, private Tailscale connectivity, K3s server/two workers, confirmed HTTP tests between cloud1/cloud2, and planned state/agent/scaling components. Asked whether this meets Tasks 1 and 2 or requires an infrastructure platform such as OpenStack, and requested minimum scope if needed. Verified the message in Sent Items. Lecturer response pending; no architecture approval has been received. DNS service test remains pending confirmation.

## Infrastructure contingency prepared

26 November: created infrastructure-contingency-plan.txt. Branches cover existing UTM acceptance, cloud-managed VM migration if approved, explicit OpenStack requirements, and delayed clarification. Current cluster retained; no new services, paid resources or messages created. Plan includes migration/storage/architecture constraints, portable application work, provisional workload split and dated delivery gates through 4 December noon.

## Original infrastructure direction confirmed

28 November: Jayden confirmed the original UTM/Tailscale/K3s direction is acceptable and instructed continuation. Wil Ward's supplied reply emphasises evidence of scalability, consistency and fault tolerance, a theoretical design that could scale to tens/hundreds/thousands of agents with additional resources, and explicit implementation limitations. Retain existing architecture; infrastructure migration contingency is inactive unless requirements change. Latest confirmed networking evidence remains bidirectional direct pod-IP HTTP between cloud1 and cloud2. Service-name/DNS test, cloud3 cross-host pod networking, recovery and application implementation have no new confirmed result in this chat.

## Service discovery and routing passed

28 November: user confirmed both test pods Running and services kubernetes and net-cloud2-service present. HTTP request executed in net-cloud1 to http://net-cloud2-service:8080 returned net-cloud2 as expected. This verifies in-cluster service DNS resolution and HTTP service routing from cloud1 to cloud2. Next planned test uses a separate Deployment to demonstrate replacement after deleting a managed pod; existing standalone test pods do not have a controller that recreates deleted pods. Recovery result remains pending.

## Deployment replacement test passed

28 November: supplied terminal transcript shows recovery-test-7f857bbfb5-p97r4 Running on cloud3 (10.42.2.3), deleted with kubectl delete pod -l app=recovery-test. Its replacement recovery-test-7f857bbfb5-67gl2 was Running on cloud2 (10.42.1.4), age 39 seconds at inspection. This confirms controller-driven pod replacement and scheduling on a different node after deliberate deletion, not recovery from a node failure or preservation of application tasks/state. The original test pod running on cloud3 shows it could execute a workload at that point; latest node Ready status needs checking. Older cloud3 describe output in the transcript reported 4 vCPUs and 4004652 KiB RAM (about 3.8 GiB), superseding the unverified proposed 2 GB/2 vCPU allocation for that observation. Next priority: verify cloud3 readiness and bidirectional HTTP across the two physical Macs.

## Cross Mac pod networking passed

28 November: user confirmed cloud3 Ready, creation/readiness of net-cloud3, and expected HTTP results in both directions: net-cloud1 to net-cloud3 returned net-cloud3; net-cloud3 to net-cloud1 returned net-cloud1. This verifies bidirectional pod HTTP traffic across Jayden's and Siji's physical Macs. cloud2-to-cloud3 paths and service-name routing involving cloud3 have not been separately tested. Next proposed check: scale the existing recovery-test Deployment from one to three replicas and verify all replicas Ready. This is manual horizontal pod scaling, not automatic workload-based scaling or proof of throughput improvement.

## Manual replica scaling passed

28 November: user confirmed recovery-test scaled to three replicas, rollout completed and pods were running. Exact node placement and rollout timing were not supplied. This confirms manual horizontal pod scaling, not automatic scaling or measured application throughput gains. Infrastructure checks completed so far: two-way cloud1/cloud2 pod HTTP, service DNS/routing cloud1 to cloud2, Deployment pod replacement, two-way cloud1/cloud3 pod HTTP and manual replica scaling. Next: save test evidence, remove temporary test resources, then establish and benchmark local model generation on Jayden's Mac. Model installation and selection remain unverified.

## Local model service available

28 November: user supplied Ollama client version 0.40.18; initially could not reach server, then opened Ollama macOS app. ollama list succeeded and showed qwen3.8:27b, 18 GB on disk. User also reports prior use of LM Studio / LM Studio Bionic with Gemma 4 26B A4B MLX. Neither model has yet been benchmarked for this coursework with VMs active. Disk size does not establish runtime memory, and low active-parameter count does not establish total model residency. Next: single short generation with VMs running, collect timing and memory pressure before concurrency or model selection.

## Initial local model measurement

28 November: user reported ollama run qwen3.8:27b elapsed 1:12.69 (72.69 s). The displayed timing command omits a prompt, so whether this measures a single noninteractive request or interactive session time requires clarification. ollama ps reports 18 GB, 100% GPU, context 4096, runner mlx. Activity Monitor screenshot shows green pressure, 36 GB physical RAM, 31.21 GB used, 14.09 GB swap used, 3.16 GB compressed, Ollama process 18.32 GB and two QEMULauncher processes showing 10.72 GB and 7.79 GB. Per-process columns do not establish VM configured RAM or a sum of unique physical memory. No pre-run swap baseline provided; swap growth during inference cannot be inferred. Story content and adherence not supplied. Runtime feasibility for concurrent agent requests remains unverified. Next: clarify timing method, verify actual VM memory allocations, and obtain a bounded single-request measurement before model choice.

## Model timing clarified from full transcript

28 November: full user transcript confirms both commands supplied a prompt directly, so times are noninteractive end-to-end command latency: first 107.52 s, second 72.69 s. Second request followed an ollama ps report showing model loaded, making it a warm-request observation. Both generated a scene after substantial thinking output including repeated word-count attempts. Timing includes reasoning, output, and request overhead; first may include loading. No server-level token timings supplied. Scene outputs include two named people, station setting and a retrieval goal; explicit student identification and exact word count were not verified. Next proposed optimisation is disabling thinking if supported by this model/runtime before switching models.

## No thinking API baseline

28 November: user supplied successful /api/generate response for qwen3.8:27b, think=false, stream=false, num_ctx=4096, num_predict=350. Client wall time 10.852 s; server total_duration 10.765121292 s; load_duration 0.002259375 s; prompt evaluation 0.323994542 s (40 tokens, 33 reported cached); generation 235 tokens in 10.436219083 s, approximately 22.5 tokens/s. done_reason=stop, so the token cap did not truncate this response. Scene explicitly identifies history students and a hard-drive retrieval goal; output exceeds requested 150 words. No thinking field returned. Model was warm based on negligible load time. Earlier CLI measurements 107.52 s and 72.69 s included thinking output; first pre-request load state unknown. This request was about 6.7 times faster than the 72.69 s run, but different output lengths, token cap and cached prompt prevent attributing the full difference to one setting. Memory-pressure/swap delta for this request and concurrent-load performance not supplied. Provisional baseline: same model with thinking disabled, bounded output and context; selection subject to application tests. Next: privately expose endpoint to coursework VMs and verify pod-to-model API reachability before adding agent concurrency.

## Shared checklist snapshot refreshed

28 November: reconciled shared-project-handover.txt with latest cluster tests and model benchmark, and created current-status-and-checklists.md containing completed evidence, separate proposed Jayden/Siji responsibilities, joint work and current uncertainties. Local files are prepared for upload; shared web project sources and Project Status Summary visual chat have not been modified.

## Model network endpoint preparation

28 November: user confirmed Mac Tailscale IPv4 100.98.95.52. ollama ps returned an empty table, meaning service reachable locally but no model currently loaded. Next instructed step: quit Ollama app, set OLLAMA_HOST to 100.98.95.52:11434 through launchctl, reopen app, and test /api/tags from cloud1. This proposed binding restricts listening to the Mac Tailscale address rather than all interfaces; actual access depends on tailnet policy and host firewall. Configuration and VM reachability remain unconfirmed. CLI clients will need OLLAMA_HOST set to this address after a Tailscale-only bind.

## Ollama binding mismatch diagnosed

28 November: cloud1 /api/tags requests to 100.98.95.52:11434 failed with connection refused. Mac launchctl getenv OLLAMA_HOST reports the intended Tailscale address, but lsof shows Ollama listening only at 127.0.0.1:11434. Current process did not apply the intended binding; cause of launch/environment mismatch not yet determined. Next instructed workaround: quit Ollama app, run a foreground server with explicit OLLAMA_HOST=100.98.95.52:11434, verify listener, then retry cloud1 /api/tags. No firewall changes made.

## VM to model endpoint passed

28 November: after explicit foreground Ollama binding, user confirmed cloud1 GET http://100.98.95.52:11434/api/tags returned models JSON including qwen3.8:27b. This verifies VM-to-Mac API reachability over Tailscale, not generation from pods. Foreground server must remain running. Next: temporary BusyBox pod on cloud2 to test /api/tags from the pod network, followed by a bounded generation request. Temporary earlier test cleanup remains unconfirmed, so use a distinct test name.

## Pod to model discovery passed

28 November: user confirmed model-access-test on cloud2 returned Ollama models JSON from GET http://100.98.95.52:11434/api/tags. This verifies pod network access to the Mac model service. /api/tags lists downloaded models, not loaded residency. Actual generation from a pod is next and remains unverified.

## Pod generation passed

29 November: user supplied successful /api/generate response executed through kubectl exec model-access-test on cloud2 to Mac Tailscale endpoint 100.98.95.52:11434. qwen3.8:27b with think=false, num_ctx=4096, num_predict=200 returned a scene, done=true, done_reason=stop. Server timing: total 13.788474 s; loading 7.222258750 s; prompt evaluation 1.961207375 s (40 tokens, none cached); generation 4.600412292 s for 117 tokens (~25.4 tokens/s). These are server timings, not measured full client/network latency. Confirms actual inference across pod-to-Mac path, not multi-agent collaboration or shared state. Earlier model-access-test termination showed Unknown/255; cause unconfirmed, SSH closure does not explain Kubernetes pod termination. User restored foreground Ollama after endpoint refusal. Background startup remains outstanding, and foreground server terminal must stay open. PostgreSQL/API/agents implementation still pending verified results.

## Background model endpoint configured

29 November: installed user LaunchAgent ~/Library/LaunchAgents/com.jayden.co3219.ollama.plist, validated with plutil, bootstrapped gui/501 and confirmed running. Uses /opt/homebrew/bin/ollama serve, OLLAMA_HOST=100.98.95.52:11434 and OLLAMA_NUM_PARALLEL=1. Replaced the foreground Tailscale-bound server after checking its listener; localhost application server remains separate. Verified /api/tags on Tailscale endpoint and listener process. LaunchAgent starts at user login and restarts process failures; it requires Mac awake, user session and Tailscale available. Restart-after-login and crash recovery not experimentally tested. Logs at ~/Library/Logs/CO3219/ollama.log and ollama-error.log. No additional planning document created.

## PostgreSQL deployment preparation

29 November: user confirmed cloud1 /api/tags access after background Ollama service replacement. Prepared k8s/postgres.yaml: PostgreSQL 17 official bookworm image, single StatefulSet replica on cloud1, two internal Services, local-path 2 Gi PVC, startup/readiness probes, resource requests/limits and password from a separately created Secret. Namespace/Secret creation and deployment remain pending. Initial postgres superuser is for bootstrap; application must use a separate least-privilege role before integration. Node-local persistence is not replication or node-failure availability. Next: verify storage class and available cloud1 disk before applying. No schema or agent API contract is implemented by this manifest.

## PostgreSQL storage prerequisites confirmed

30 November: user supplied default local-path StorageClass (rancher.io/local-path, Delete reclaim policy, WaitForFirstConsumer, no volume expansion) and cloud1 root filesystem 19 GB total, 8.6 GB used, 8.6 GB available, 50% use. Suitable starting capacity for a small coursework database; 2 Gi claim is not a hard quota with local-path and disk growth must be monitored. Database deployment still pending. Next: transfer prepared manifest, create storytelling namespace and random password Secret, apply StatefulSet and verify pod/PVC readiness.

## Implementation workspace corrected

30 November: at Jayden's request moved the PostgreSQL manifest unchanged from the ChatGPT context folder to /Users/jayden/Repos/co3219-coursework/k8s/postgres.yaml. Verified contents preserved and source removed. Removed the now-empty context k8s directory. Keep implementation code, manifests and scripts under the Repos coursework folder; retain project context and documentation in their existing folder. Directory creation does not initialise Git. Deployment remains unconfirmed.

## PostgreSQL resource creation evidence

30 November: user supplied screenshots confirming the following steps:

- Transferred /Users/jayden/Repos/co3219-coursework/k8s/postgres.yaml to jm989@100.117.225.32:~/postgres.yaml using scp and the coursework SSH key. The cloud1 listing confirms /home/jm989/postgres.yaml exists (2317 bytes).
- Confirmed default local-path StorageClass, Delete reclaim policy, WaitForFirstConsumer and no volume expansion. Root disk showed 19 GB total and 8.6 GB available.
- Created namespace storytelling and Secret postgres-credentials using a generated random POSTGRES_PASSWORD. No actual password appears in the supplied screenshots.
- Applied postgres.yaml successfully: service/postgres-headless, service/postgres and statefulset.apps/postgres created.

PostgreSQL deployment evidence:

![PostgreSQL manifest transfer](evidence/2026-11-30/postgres-manifest-transfer.png)

![Storage checks and PostgreSQL resource creation](evidence/2026-11-30/postgres-resource-creation.png)

These images establish resource creation, not a Ready database, Bound PVC, successful SQL access or persistence after pod replacement. Next: rollout status and pods/PVC/services inspection. For a shared ChatGPT project, upload the images separately if needed; uploading this Markdown file alone does not guarantee its relative images are included.

## PostgreSQL readiness and storage verified

30 November: screenshot confirms StatefulSet rollout completed and postgres-0 was 1/1 Running with zero restarts on cloud1, pod IP 10.42.0.28. PVC data-postgres-0 was Bound, requested capacity 2 Gi, access mode RWO, StorageClass local-path, volume mode Filesystem. Internal Service postgres had ClusterIP 10.43.84.13 on 5432/TCP, selector app=postgres; postgres-headless had no cluster IP and the same port/selector. These are observed addresses, not application configuration constants; clients should use service DNS. SQL access, data persistence after pod replacement and backup/restore remain unverified.

![PostgreSQL rollout, running pod, bound storage and internal Services](evidence/2026-11-30/postgres-readiness-and-storage.png)

## PostgreSQL SQL and pod replacement persistence passed

30 November: supplied screenshot confirms psql access to storytelling database inside postgres-0, creation of persistence_check(id integer primary key, note text), insertion of id 1 with note "saved before pod replacement", and successful SELECT. After kubectl delete pod postgres-0 -n storytelling completed, a new exec/SELECT through the recreated postgres-0 returned the same row. This verifies database data survived pod replacement using retained storage. Explicit wait output, replacement UID and recovery duration were not captured. This is not node/disk loss recovery, replicated database HA, application consistency or remote password-authenticated client access. Next: application schema and least-privilege role, then API/coordinator integration; backup/restore remains pending.

![PostgreSQL row retained after database pod replacement](evidence/2026-11-30/postgres-pod-replacement-persistence.png)

## Local backend schema work and shared status review

1 December: reviewed shared chat Branch · Project Status Summary. It reports Siji's local prototype, scripted collaboration/concurrency tests and a separate continuity-worker workspace; source not available in this clone. GitHub checks (remote heads and all PRs) found only main and no PRs. Retain these as reported local results, not verified deployed integration. Local worker contract remains proposed; agreement reported in shared chat needs reconciliation with exact examples/code.

On jayden/story-api, added migrations/001_initial.sql for stories, versions, rounds, task leases, submissions, proposals and reviews. Added local disposable PostgreSQL test runner and SQL checks; updated README. Installed PostgreSQL 17.12 locally via Homebrew for isolated testing, without enabling its background service. Tests passed: migration apply/replay, one active round constraint, required lease fields, conditional stale-version update rejection, and rollback of test data. This is not evidence of API implementation, concurrent request safety, application-role permissions or a completed round. Shared K3s database unchanged. Worker API contract, earlier README edits and current work remain uncommitted/unpushed. Next: reconcile worker compatibility and implement persistent API/coordination transactions with fake-worker integration tests; reuse compatible Siji code when available.

## Backend foundation pushed for review

1 December: at Jayden's explicit request committed and pushed branch jayden/story-api to origin, commit 185a2ed (Add initial story schema and proposed worker contract). Includes worker API proposal, initial migration, local database tests, README and repository log updates. Re-ran local PostgreSQL tests, JSON validation and whitespace checks successfully. Remote push succeeded; main and shared K3s database were not changed. No pull request created in this step.

## Backend foundation merged into main

2 December: at Jayden's request created and merged PR #2 (https://github.com/jm989/co3219-coursework/pull/2), merge commit 843625bf8a82b73db2b9c8294f8de5d749f478b1. Re-ran isolated migration tests and whitespace checks successfully before merging; GitHub reported clean/mergeable with no required checks listed. Local main and jayden/story-api advanced to merged main. Worker contract remains proposed, no API/coordinator implemented or K3s database migrations applied by this merge. Remote now also contains Siji's agent-worker and story-workshop-prototype branches; neither was merged or modified in this operation.

## Remote branch merge review

2 December: GitHub and git fetch confirmed four branches total: main and jayden/story-api both 843625b (already merged), siji/agent-worker 2743ff5 and siji/story-workshop-prototype 2fc677d. Reviewed both unmerged branches in temporary worktrees. Worker: 20 offline unittest cases passed. Prototype: 12 pytest cases passed, and four-process mock smoke test passed (two concurrent submissions, three clients agreeing at v3). Combined temporary merge with current main succeeded without conflicts; repeated worker, prototype, smoke and migration checks passed. Temporary merge aborted and worktrees removed after review; no branches merged or modified.

Assessment: worker ready to merge as a continuity worker building block; prototype ready to merge as an explicitly isolated local/mock prototype. Not ready to claim a deployed integrated application. Prototype uses push POST /tasks and process-local queue/story backend; worker uses pull /v1/tasks/claim and /result. Authoritative PostgreSQL backend, task persistence, execution-path integration, real model and Kubernetes application validation remain outstanding. Prototype PR #1 reports clean/mergeable. No worker PR exists at review time. No merge-blocking defect found within their documented scope; container builds and live cluster/inference were not run in this review.

## Siji branches merged

2 December: at Jayden's explicit request merged reviewed siji/agent-worker through PR #3 (merge b5974eff014dfd896cf532638a66eee3de9a3514) and siji/story-workshop-prototype through PR #1 (merge cf324a5b8d9461e1a029ea99816011a2b8997e55). PR #1 was a draft; marked it ready before merging. Exact reviewed head commits were required in merge commands. Both GitHub PR states verified MERGED. Local main and jayden/story-api synchronised to cf324a5; remote jayden/story-api advanced too, clean working tree. Siji branches retained. Review test results were already obtained on these exact heads combined with the same main baseline. No K3s changes or end-to-end backend integration performed.

## 2026-12-02 04:36 UTC - Jayden with Codex - Shared log workflow established

Workflow change: designated the repository log as authoritative and reconciled four entries previously present only in Jayden's external upload copy: backend foundation push, foundation merge, Siji branch review, and Siji branch merges. Existing repository entries were preserved. Updated AGENTS.md and README.md to require branch synchronisation, append-only attributed entries and conflict resolution preserving both contributors' evidence. Added scripts/export_setup_log.py to export merged origin/main with a source commit/timestamp and refuse silent replacement of edited or unrecognised snapshots.

Scope: documentation workflow only; no application code, database, Kubernetes configuration or running services changed. Exporting and uploading remain separate operations. Siji's clone obtains the workflow after fetching and merging the relevant main commit. This entry records configuration work, not new infrastructure test results.

Validation: five exporter tests passed for merged-main export/provenance, repeat export, legacy-file protection with explicit replacement, local-edit protection and refusal to overwrite repository files. Whitespace checks passed. No new infrastructure experiments were run.

## 2026-12-02 12:50 UTC - Siji - Standalone worker live Ollama checks

- Environment: Siji’s ARM64 Mac, checkout fast-forwarded to `d7096b8` on `siji/agent-worker`. Main already includes the standalone worker from PR #3 and the prototype from PR #1. All 20 worker tests and five setup-log exporter tests passed. An export to a temporary file matched the fetched `origin/main` log and carried its commit ID.
- Verified result: Ollama’s model-list endpoint responded over Tailscale. With `OLLAMA_MODEL=qwen3.8:27b`, `python3 -B -m worker --check-ollama` produced a validated continuation and rationale. A second request using `worker.task_result.build_task_result` rejected a fixture that introduced a second archive key. The worker returned `decision: reject` with the original proposal ID and rationale in 3.0 seconds.
- Limitations: Both requests originated on the Mac and exercised the standalone worker. The review used a fixture task and did not submit to a running Story API. Cloud3 answered SSH over Tailscale, but batch authentication was rejected. Current cloud3 runtime, K3s deployment and PostgreSQL-backed round remain unverified.
- Contract status: Siji previously reported agreement with Jayden on API and task formats. The version in `docs/worker-api-proposal.md` still carries a proposal label. Joint confirmation of the exact revision remains pending.

## 2026-12-02 12:52 UTC - Siji - ARM64 continuity worker image built and exercised

- Change: added `worker/Dockerfile` and build/run instructions in `worker/README.md`. The image uses Python 3.14 slim, copies the worker runtime modules and runs under UID/GID 10001.
- Environment and evidence: isolated ARM64 Ubuntu VM on Siji’s Mac, using Lima with rootless containerd, nerdctl 2.4.2 and BuildKit. `nerdctl build --platform linux/arm64 -t co3219-continuity-worker:local worker` succeeded (image manifest `sha256:05eea19f2408c5db8d88b30bb22708cb1bfecdc731fabf8baec2d122a3268267`). Image inspection reported `linux/arm64 user=10001:10001` and the image entry point displayed worker help.
- Verified result: the packaged worker ran as UID 10001 in Linux and completed a task claim, proposal generation and result POST against local HTTP fixtures. The mock acknowledged the result and the worker logged `Recorded result for task arm64-smoke-task`. The smoke test ran with container networking disabled and used loopback inside the container.
- Limitations: this build covers the standalone continuity worker. Image distribution, cloud3 and pod-network validation, and running against Jayden’s live Story API and PostgreSQL remain pending.

## 2026-12-02 13:23 GMT - Jayden with Codex - Technical GitHub issue checklist created

At Jayden's request reconciled shared chat Branch · Project Status Summary (1 December) against fetched main 118e6df and merged PRs #1–#5. Newer Siji entries confirm standalone live-model proposal/rejection and ARM64 local container test; these remain distinct from deployed PostgreSQL-backed integration. No existing issues were present. Created tracker #6 and 15 assigned task issues #7–#21 with priorities, owner/category/status labels, explicit dependencies, baseline files, scope/exclusions, acceptance checks and validation/evidence instructions. Milestone is 4 December 2026 noon GMT. Verified all task bodies, assignees, labels, milestone and tracker links through GitHub read-back.

Immediate independent tasks: #8 Jayden database-role/migration preparation; #13 Siji reuse/adapt three roles and bounded refinement. #7 is joint exact-contract confirmation. Subsequent issues cover story API, leased queue/idempotency, atomic coordinator, worker/UI adaptation, coordinated deployments, real cross-node round, consistency/recovery, queue-based scaling, narrative/multi-user evaluation and final delivery. Completed infrastructure/packaging was retained as baseline rather than re-opened without need.

Prepared AGENTS.md/README links and issue-claim/PR/handoff workflow on jayden/technical-checklist. Repository implementation and shared K3s were not changed. GitHub Projects access was unavailable because the current token lacks read:project/project scopes; created an issue-based tracker/filter workflow with existing permissions instead. No additional permissions requested, no chat/email messages sent.

## 2026-12-02 13:37 GMT - Jayden with Codex - Issue 8 runtime role and isolated restore verification

Read updated shared chat Branch · Project Status Summary (2 December 13:19), fetched main bda8cdc, tracker #6, and issue #8 including comments (unclaimed). Claimed #8 on jayden/database-role-8 in a separate worktree, changed label to in-progress, and preserved the existing jayden/story-api worktree. Exact API agreement remains pending #7; no public contract changes made.

Implemented scripts/bootstrap_runtime_role.sql: fixed story_app LOGIN without superuser, DB/role creation, replication, BYPASSRLS, inheritance or ownership. Bootstrap refuses unexpected privileged existing role/membership/ownership, restricts the storytelling schema, grants SELECT/INSERT/UPDATE only on mutable stories/rounds/tasks and SELECT/INSERT on version/submission/proposal/review audit tables. No runtime migration-table, DELETE/TRUNCATE or persistent DDL grants; future tables fail closed. Password provisioning is separate via psql password prompt; bootstrap replay preserves credentials. Added README local/admin/runtime/Secret naming and trusted backup/restore instructions. Existing admin Secret unchanged.

Validation: python3 tests/database/run_local.py passed on disposable local PostgreSQL 17.12. Applies/replays initial migration and bootstrap while preserving legacy public.persistence_check; authenticates real story_app connection with generated ephemeral SCRAM password; rejects wrong password; tests inserts/updates for stories, tasks, proposal/review and version records; rejects durable DDL, role creation, history/audit edits, destructive table operations, migration/unrelated/future table access (SQLSTATE 42501). Failed transaction rolls back preceding version update. pg_dump custom archive restored to a separately named local database with pg_restore --single-transaction --no-owner; compared all schema-table contents and legacy row, checked restored runtime login and history protection. Ephemeral PostgreSQL stopped and test data removed by runner. Whitespace check passed.

Scope and limitations: local preparation/test evidence only. No API/task-claim/coordinator implementation, no real model calls, no cloud1/K3s migration, Secret or role changes, no production backup/restore and no node-loss/HA claims. Issue #8 is ready for peer review, not closed until its PR merges. #9 still depends on exact contract confirmation #7 and merged role preparation.

## 2026-12-02 13:41 UTC - Siji - Three role handlers and bounded refinement for issue #13

- Baseline: reviewed the 1 December shared Branch · Project Status Summary and reconciled it with fetched main `bda8cdc`, PR #22 and issues #6, #7, #12 and #13. The prototype, standalone worker and ARM64 Dockerfile are already merged. The PostgreSQL-backed round remains open. The issue #13 claim names `siji/agent-worker`; Jayden leads the joint API contract in #7. [Issue #13](https://github.com/jm989/co3219-coursework/issues/13)
- Change: reused the prototype’s plot, character/dialogue and continuity prompts in the standalone worker’s Python result builder. The refinement handler uses peer feedback, produces at most one revision per call and returns an explicit failed result with no candidate when the budget is exhausted. A revised passage requires independent re-review. The polling path retains its existing propose/review message shapes and default continuity role.
- Mac verification: before editing, `python3 -B -m unittest discover -s worker -q` passed 20 tests. From `prototypes/story-workshop` with the existing project virtualenv, `python -B -m pytest -q -p no:cacheprovider` passed 12 tests with 13 dependency deprecation warnings, and `python -B tests/smoke.py` passed with four local services, two concurrent requests and three clients at version 3. After the change, `python3 -B -W error::ResourceWarning -m unittest discover -s worker -v` passed 26 tests; `python3 -B -m worker.demo` also passed. Fixed model fixtures covered distinct role output, independent rejection and approval after feedback, rejection at the revision limit, malformed/truncated JSON and unsupported roles/task types.
- ARM64 container verification: rebuilt `worker/Dockerfile` after the runtime change in the isolated Ubuntu/Lima VM with `nerdctl build --platform linux/arm64`. The image ran as UID 10001, claimed a task from a local HTTP fixture, obtained a fixed proposal and received a recorded acknowledgement. This test used the container loopback interface. Image manifest was `sha256:841945e128dfa9954b6ef5ee6cad864206454ce9c55e521bac4077ccb7c99758`.
- Contract checks and limits: parsed the seven JSON examples in `docs/worker-api-proposal.md`; the example proposal and review claims generated the illustrated result bodies with UUIDv4 submission IDs. A separate local mock dropped a result acknowledgement after receiving the request; the worker retried the identical bytes without rerunning generation, discarded a simulated stale 409 and handled the next empty claim. This is preparation for #12. Exact contract and role/phase scheduling require joint review in #7; the fixtures do not establish durable scheduling, a persistent commit or live K3s deployment. [Worker-side contract review](https://github.com/jm989/co3219-coursework/issues/7#issuecomment-7347245073)

## 2026-12-02 13:51 GMT - Jayden with Codex - PR 24 conflict resolution verified

At Jayden's explicit request merged current main d9e6bbe into reviewed Siji worker head 569d2f2 in an isolated worktree. The sole conflict was append-only setup-log history; retained all baseline history plus both Jayden's issue #8 entry and Siji's issue #13 entry. No worker logic changed during conflict resolution. Validation passed: 26 worker tests with ResourceWarning treated as error, isolated PostgreSQL migration/runtime-role/backup-restore tests, 5 exporter tests and whitespace checks. Prepared resolution for push to siji/agent-worker and authorised PR #24 merge. No K3s, database or real-model test was performed. Role/phase production scheduling still depends on joint contract #7.

## 2026-12-02 17:15 UTC - Siji - Worker recovery checks for issue #12

- Scope: independent mock preparation on `siji/worker-recovery-12`, based on `ae0c927`. Submitted the [PR #25 change request](https://github.com/jm989/co3219-coursework/pull/25#pullrequestreview-6155601371) against `1d734e6` and linked it in joint issue #7. Exact contract approval remains pending.
- Verified on Siji’s ARM64 Mac: a loopback server dropped the acknowledgement after receiving a result. The worker replayed the byte-identical request with the same submission ID and one model call. An additional regression check showed that previously the worker could submit a result when Ollama returned parseable JSON with `done_reason: length`. The adapter now rejects such a reply as a model error before result submission.
- Evidence: `python3 -B -W error::ResourceWarning -m unittest discover -s worker -v` passed all 28 tests. `python3 -B -m worker.demo` and `git diff --check` passed.
- ARM64 verification: rebuilt the existing worker Dockerfile in an isolated Ubuntu/Lima VM using `nerdctl build --platform linux/arm64`. Image `sha256:6e4f6e5e5be10fca541aab4fda4b399a54f581babdffd93f39e8c198e2b90546` ran as UID 10001. Container loopback fixtures verified a normal claim and recorded result, plus an error exit and zero result requests after a capped Ollama response.
- Limits: worker API routes and payloads are unchanged. Approved fixtures, Jayden’s durable queue, live-cluster validation and restart recovery are still pending under #7, #10, #12 and #16.

## 2026-12-02 14:04 GMT - Jayden - Provisional persistent story and round HTTP API for issue 9

Baseline: reconciled shared Branch · Project Status Summary with main ae0c927, tracker #6, issue #9 and Siji's contract feedback in #7. Claimed preparation on jayden/story-http-9 in a separate worktree, preserving other sessions. #8 is merged; exact joint contract #7 remains open. This entry and implementation are branch evidence pending review/merge, not a contract freeze.

Implemented story_api as the authoritative PostgreSQL backend foundation: create/get canonical stories with immutable seed history in the same transaction; create/get/list rounds; stored prompt, base version, timestamps and SQL outcome; runtime story_app login only; standard PG* configuration; health and database/schema readiness; sanitized errors. Migration 002 adds durable per-story round request keys/payloads and uniqueness, retaining nullable identity for preexisting rounds. Same key plus normalized prompt replays the original 202 receipt even after progress; changed payload returns 409 idempotency_conflict. Different keys during an active round return 409 story_busy. Story row locks coordinate independent API processes. No process-local canonical story state or demo fallback. Published proposed revision 2026-12-02-story-round-v1, exact story/round examples and UUID worker fixtures for Siji's review. Retained /api story path family; explicit pending->queued and committed->completed mapping. Worker routes/shapes are unchanged; existing illustrative persisted IDs are now valid UUID examples.

Validation: 15 integration/contract tests passed using FastAPI 0.115.12, psycopg 3.3.9 and disposable PostgreSQL 17 on Jayden's Mac. Tests launch actual loopback HTTP server processes under the restricted SCRAM login: seed history, process restart, original receipt after simulated progress, replay/conflict/busy/key scoping, concurrent same-key and different-key requests across two API processes, rollback on failed history insert, sanitized DB outage/wrong-password/admin-login and missing-schema readiness failures, input validation, newest-eight/status mapping, published HTTP examples and existing worker result-builder compatibility. Captured API logs were checked for runtime credential leakage. Migration runner now applies/replays all numbered migrations; isolated schema/permissions/backup-restore suite passed, preserving legacy row and runtime grants. Existing 26 worker tests and 5 exporter tests passed. Whitespace checks passed. Tests use synthetic data and remove temporary clusters; no model calls.

Limits and next work: #9 remains blocked for completion/integration until #7 exact review. Story creation has no idempotency guarantee; round request idempotency is documented. Round events/error fields are empty/null until durable coordinator diagnostics. Queued rounds do not execute yet: task claims/results #10 and coordinator #11 remain next. UI adapter #14, packaging/deployment #15, shared migrations/runtime Secret provisioning and distributed real-model validation are pending. No K3s, cloud1 database, worker files or prototype runtime changes were applied. The external ChatGPT log snapshot was not independently edited.

## 2026-12-02 17:56 GMT - Jayden - PR 25 review findings corrected

Addressed Siji's requested changes on head 1d734e6: story title/content/fact strings and round prompts reject NUL during request validation with 422 invalid_request, retaining existing whitespace/length/type checks. Round created_at/finished_at are explicitly converted to UTC before serialization. Story create/get examples now use the same version-zero seed text and facts as both worker claim examples.

Validation: reproduced all six regression cases against the reviewed implementation (four NUL inputs, non-UTC runtime role timestamps and inconsistent seed fixtures). After corrections, all 21 PostgreSQL-backed HTTP/contract tests passed on the same isolated local environment. Tests check no rows are added for rejected input, readiness remains healthy, both list/detail timestamps are UTC with story_app's actual database timezone set to Asia/Kolkata, and shared fixtures agree on story ID/base version/text/facts/round. A first validator composition was caught by the existing whitespace test and corrected before commit; the full suite passes. Whitespace check passed. No migrations, worker files, shared infrastructure or real model calls changed. Exact approval in #7 and PR 25 re-review remain pending; the prior review is retained.

## 2026-12-02 18:07 GMT - Jayden - Provisional durable task claims and results for issue 10

Preparation is stacked on corrected PR 25 head 96876d3 on jayden/task-http-10, in a separate worktree. Rechecked the shared summary (still 13:19 and older than recent PR evidence), current main, tracker #6 and issue #10 (unclaimed), and recorded a claim. Siji is separately working on worker recovery #12/PR 26. #7/#9 exact contract and merge dependencies remain open. The exact contract document and shared fixtures from PR 25 are unchanged by this branch.

Implemented POST /v1/tasks/claim and /v1/tasks/{task_id}/result in the same persistent API. Claims serialize stable worker identity across processes and lock story before round/task; SKIP LOCKED allows other stories to progress. Repeat active claims return the same lease without renewal, expired work gets a new UUID and increments attempts, and one leased task per worker remains enforced. Migration 003 adds immutable task_leases audit history with explicit SELECT/INSERT-only runtime grants to distinguish superseded leases from wrong identities. Results serialize globally unique submission IDs, check accepted replay first, and atomically save request/acknowledgement, proposal/review and task completion. Changed submission payload or competing result ID conflicts. Reviews exclude the proposal author. Canonically stale work is cancelled and cancellation commits before returning stale_version; a wrong submitted base alone leaves a healthy round intact. Shared NUL validation/errors are reused. No worker inference code was duplicated.

Validation: 41 actual-HTTP/isolated-PostgreSQL tests passed (21 existing story/contract/regression tests and 20 new task tests). Includes races across two API processes; original claim replay; one active task per worker; locked-story skipping; expired lease reassignment and old-holder rejection; global submission uniqueness; exact duplicate replay after expiry/story advancement including JSON key reordering; conflicting result bytes; type/identity/proposal/base checks; self-review rejection; durable stale cancellation; transaction rollback on proposal insertion failure; process restart; database outage; and original worker transport through a loopback proxy that drops the first acknowledgement after the API commits. That last case generated once, retried identical bytes and stored exactly one proposal/submission. Admin-seeded review tasks stand in for future coordinator scheduling; an approval receipt does not commit a story version.

Isolated PostgreSQL 17.12 migration/runtime-role/backup-restore suite passed with all three migrations replayed and nonempty lease audit restored, preserving legacy row and explicit runtime protection. 26 existing worker tests passed with ResourceWarning treated as error; 5 exporter tests and whitespace checks passed. Environment remains Python 3.14.6/FastAPI 0.115.12/psycopg 3.3.9 on Jayden's ARM64 Mac. Temporary clusters stopped/removed. Setup and curl/test instructions updated in the existing READMEs; no external snapshot edited.

Limits: local provisional implementation pending peer review and #7/#9. No coordinator task creation, approval-to-story commit, model calls, container build or K3s/shared database/Secret changes. One story is serialized during each short task transaction; 204 may reflect contention or cleanup, so workers continue polling. Worker IDs/leases are internal coordination fields, not full authentication. Next backend step is durable coordinator #11 and then coordinated packaging/deployment #15, followed by a real cross-node round.

## 2026-12-02 18:30 GMT - Jayden - PR 27 capability replay and legacy lease corrections

Reproduced both Siji review cases against 9abd456 and corrected them. An unexpired lease now replays only when its task type matches the newly advertised capabilities; incompatible claims return empty 204 and leave the existing lease/expiry/attempt count unchanged, so a subsequent compatible claim replays the original assignment. Migration 003 backfills schema-002 leased rows, including expired ones, preserving lease ID/worker/exact expiry before reassignment. Legacy issue times were not stored; created_at is conservatively derived from task creation or expiry minus 300 seconds. Duplicate legacy IDs fail migration instead of silently losing identities.

Validation: both regression tests failed before fixes, then all 43 real-HTTP/PostgreSQL tests passed. Upgrade test recreates schema 002 with active and expired issued leases, applies migration/bootstrap, confirms active identity replay and expired-holder lease_expired both before/after replacement, then replays migration without duplicate history. The capability test confirms 204 plus unchanged lease/attempt/audit count and later exact compatible replay. Isolated migration/runtime-role/backup-restore suite and whitespace checks passed. No shared resources changed.

PR 25 was already merged as 5a3fef6; PR 26 was independently reviewed/tested, reconciled with main preserving both log histories and merged as 1ab9953 during this session. PR 27 is retargeted to main. Preparing corrected head for Siji re-review; its prior change request remains in the record. Task API acceptance and live coordinator/deployment remain pending. Existing external documentation snapshots were not edited.
## 2026-12-02 18:28 GMT - Jayden - PR 26 worker recovery reviewed with merged story API

Verified PR 25 was already merged as 5a3fef6 when this session began; synced the local checkout without repeating the merge. Reviewed Siji's PR 26 at 056b07d: capped Ollama generations are rejected before result submission, and lost-acknowledgement coverage proves identical payload retry without second generation. No actionable code findings within its stated independent-worker scope. Merged current main into a separate review worktree; the only conflict was append-only setup-log history, resolved preserving both contributors' entries. Worker logic was unchanged during resolution.

Validation on combined tree: 28 worker tests passed with ResourceWarning treated as error, fixed-response worker.demo passed, all 21 story/HTTP/contract tests passed against isolated PostgreSQL 17.12, and whitespace checks passed. ARM64 container evidence remains Siji's recorded PR 26 result; no local container rebuild or real-model/cluster test was performed. Preparing this resolution for the existing PR and review/merge. Issue 12 remains open for agreed fixtures and integrated queue/runtime validation. No shared VM changes.

## 2026-12-02 18:57 GMT - Jayden - Durable coordinator and complete local synthetic round for issue 11

PR 27 was already merged as 86bfc60 at session start; synced the local checkout and claimed #11 on jayden/coordinator-11 in a separate worktree. Confirmed Siji's exact approvals of 96876d3/#25 and b3a43ec/#27 and Jayden's merge authorisation; updated the existing contract/fixture metadata to approved baseline with source reviews. That documentation records prior agreement, not approval of new coordinator code. #7/#9 document/status reconciliation is included for review; #10 is already closed in GitHub. No unseen shared-chat updates or peer completion inferred.

Implemented the coordinator inside the existing story_api package as a separate polling process sharing the same restricted-role database layer. It creates one proposal from immutable version context, schedules a different worker's review, rechecks saved approval/independence/current version, then atomically appends approved text, inserts immutable version history and completes the round. Rejection/stale state leaves canonical text intact. Replayed terminal steps cannot append twice. Durable last_checked_at provides fair bounded scans; story->round/task locks match API transactions, and no model calls run under locks. A 15-minute round deadline releases unfinished leases and records failure. Shared terminal transitions preserve existing completed outcomes against late results.

Migration 004 adds round outcome/scan metadata and append-only round_events, with explicit SELECT/INSERT-only runtime grants. Round GET/list expose UTC event timestamps, audit IDs and sanitized terminal error strings using their existing top-level fields. Runtime readiness checks the new objects. Existing task routes/result fields are retained; task-stale cleanup now records a durable event. Core baseline remains approved; this event population, coordinator policy and code await independent review. Full three-role scheduling, synthesis/refinement runtime and live deployment remain open.

Verified: 58 API/coordinator/contract tests passed against disposable PostgreSQL 17.12 and actual HTTP/server/coordinator processes. Includes fixed worker proposal->independent approval->one version/history increment; rejection; restarts between stages; concurrent coordinators producing one task per phase and one commit; saved result/commit replay after lost response; pre-commit DB backend termination after canonical UPDATE but before history INSERT, with complete rollback and successful single-commit restart; concurrent version advancement protection; snapshot mismatch and invalid/self-review failure; bounded scan fairness; second-round context; late task protection; and pending/leased round deadlines. The continuous coordinator plus shared-fixture CLI completed the full round through the existing worker transport with no admin task insertion. Added story_api.fake_round as the reusable fixture entry point.

Synthetic evidence (ephemeral local data, not a shared-cluster record): docs/evidence/2026-12-02/local-synthetic-round.json records story 6b2b75e4-4045-47db-bc21-6cc990dca635, round b422d0a0-7c10-470f-8295-c5d8b8ccfec6, completed version 1 and 5 persisted audit events. Run: python -m pytest -q -s tests/api/test_coordinator.py -k continuous_coordinator -p no:cacheprovider. The JSON includes its local scope and exact fixture command; temporary DB was removed after verification.

Other validation: all four migrations apply/replay; isolated runtime allow/deny/rollback and backup/restore suite passed including nonempty event audit and preserved legacy row. 28 worker tests passed with ResourceWarning as error; five exporter tests and whitespace/JSON checks passed. Environment Python 3.14.6/FastAPI 0.115.12/psycopg 3.3.9 on Jayden's ARM64 Mac. Transaction context handling checked against official Psycopg docs (closest indexed 3.3.8 to installed 3.3.9). No real-model calls, container build, K3s/shared database/Secret changes or high-availability claim. Existing setup log/READMEs updated; external ChatGPT snapshots remain unchanged. Next: Siji reviews #11, then coordinated #15 packaging/deployment and #13/#14 role/UI integration before a real cross-node round.

## 2026-12-02 19:12 GMT - Jayden - PR 28 scan and response snapshot findings corrected

Reproduced Siji's two concurrency findings as three failing regressions at 2620c2e. Coordinator selection now locks/skips stories before consuming each batch slot and retains that lock through processing; a per-batch visited set avoids repeat work. Round detail/list use read-only REPEATABLE READ set before the first query, so round metadata, committed version and event list describe one snapshot. Existing writes retain their transaction semantics.

Validation: all 61 API/coordinator tests passed, including a locked oldest story with two batch-size-one runs advancing an unrelated story, plus real coordinator commits forced between metadata and audit SELECTs for both detail/list routes. The current response remains coherently pre-commit and the next read sees completed/version 1. All 28 worker tests and whitespace checks passed. New TestClient cases emit known dependency deprecation warnings; no test failed. No schema or shared-resource changes. Preparing corrected head for Siji re-review under standing merge permission; approval is still required before merging.

## 2026-12-02 19:50 GMT - Jayden - Independent backend deployment preparation for issue 15

Preparation branch jayden/backend-deployment-15 is stacked on corrected coordinator PR 28 head d25399e, still awaiting re-review. Added a nonroot backend Dockerfile, binary-only Python 3.14/Linux ARM64 dependency lock with hashes, narrow build context, one-API/one-coordinator cloud1 Deployments, ClusterIP Service, resource/security/probe settings, separate PostgreSQL-17 admin migration Job, nonsecret local renderer and the operator build/import/backup/migrate/rollout/rollback runbook in k8s/backend/README.md. The application/runtime pods receive only story_app credentials; the one-shot Job alone receives admin credentials. The existing PostgreSQL/namespace/PVC manifests are unchanged. API and coordinator readiness share the restricted-role/schema check. Coordinator process exits are supervised, and DB outages retry without a DB-driven liveness restart loop.

The migration shell script applies ordered replay-safe SQL and bootstrap, provisions a missing runtime password using quoted psql environment interpolation inside an advisory-locked transaction, preserves an existing password, and fails runtime auth if the supplied Secret disagrees. No password is placed in argv or printed. Renderer emits only public SQL/ConfigMaps/manifests, requires a concrete tag/digest, refuses nonempty output directories and writes outside Git; it never connects/applies. Image tags remain explicitly unbuilt in source templates until rendering.

Local validation: five targeted packaging/readiness/migration/policy tests passed. Actual isolated PostgreSQL 17 tests exercised the Job shell script, quoted password provisioning, replay without rotation, wrong existing password failure and runtime readiness/outage sanitization. YAML policy checks cover nonroot/read-only security, separate Secret references, private Service, resource/probe configuration, and no PVC mutation. The first policy test incorrectly indexed same-named Service and Deployment as one object; fixed its kind-aware lookup before publication. Linux ARM64 dependency resolution succeeded; no image execution/build is inferred. Shell syntax and whitespace checks passed. Final full local suite after the readiness refactor: all 66 API/coordinator/packaging tests and 28 worker tests passed. Known dependency deprecation warnings remain; no test failed in the final run.

Observed access/build limits: default, explicit project-key and macOS-keychain BatchMode SSH attempts to cloud1 were rejected with publickey/password. No Docker, Podman, Apple container, Lima or BuildKit builder was found locally. No passwords were requested/read from chat, no builder/VM was installed, and no shared K3s/database/Secret mutation occurred. Actual ARM64 build/import, Kubernetes schema/server dry-run, backup/migration and rollout acceptance remain unverified and #15 stays open. Proposed manual image import and a single named operator/window must be agreed with Siji before deployment; migration tooling is locally tested preparation, not deployment evidence.

## 2026-12-02 20:14 GMT - Jayden - Independent agent review and explicit image references

At Jayden's request used a separate review agent (/root/review_current_prs) for implementation review, retaining the standing permission to merge ready changes. AGENTS.md now records that documented independent agent review may satisfy code review, the user need not relay requests, shared-interface agreement remains joint, and shared deployment still needs its named operator/window. Prior Siji review history is preserved.

The reviewer inspected PR 28 at d25399e and independently passed all 18 coordinator tests, including the locked-scan and response-snapshot fixes, with no remaining actionable finding. Recorded the report on PR 28 and merged the exact verified head as bb93ca2. The reviewer also inspected PR 29 at 024c170, independently passed all 66 API tests, 28 worker tests, schema/role/backup-restore checks, shell/whitespace checks, and identified one concrete renderer defect: a registry port or empty tag could bypass the explicit version check.

Corrected image validation to require a nonempty tag on the final repository component or a complete sha256 digest. Registry-port-only, empty/invalid tags, short/nonhex digests and whitespace are rejected; legitimate registry-port-plus-tag and digest references are supported. Added 11 regression cases. All 16 deployment tests pass. Preparing the corrected PR 29 head for independent follow-up before merging. These checks certify deployment preparation only; real ARM64 image build, SSH access, backup/shared rollout and pod verification remain unverified under #15. No shared infrastructure changed.

## 2026-12-02 20:17 GMT - Jayden - Reviewed main baseline and status-chat handover

Merged PR 28 at exact independently reviewed d25399e as bb93ca25c44f11a68971c440fdbedeb2afd2ddf1. The independent review agent found no remaining coordinator issue and passed all 18 coordinator tests, including Siji's previously reported scan and snapshot cases. Earlier Siji review comments were retained; no review was dismissed or misrepresented as Siji's approval. Core baseline agreement remains supported by Siji's exact approvals in PRs 25/27. Issues 7/9/10/11 are now closed with merged implementation/contract evidence.

The independent agent found one PR 29 renderer defect at 024c170 (a registry port/empty tag could pass the concrete-image guard). Fixed it with 11 regression cases and reviewed corrected fd298c96c27d6349aad852a683216f6437f883a1. The agent independently passed all 16 deployment tests at that exact head with no remaining actionable finding in preparation scope. Parent full suite passed 77 tests with known dependency deprecation warnings. The earlier independent baseline also passed all 66 tests, 28 worker tests and database migration/role/backup-restore checks. Merged exact corrected PR 29 as 39938d5b7ea0f3011144d790c118ae81b0af76aa. Current main includes coordinator, recorded approved contract, synthetic evidence and deployment preparation. Standing implementation merge permission and independent-agent review workflow are recorded in AGENTS.md; shared interface decisions and deployment windows remain coordinated with Siji.

Scope at handover: code and local/fixed-response verification only. Actual ARM64 image build/runtime, Kubernetes server validation, private shared backup/migrations, application rollout and real-model cross-node round remain unverified. SSH batch authentication to cloud1 is rejected, and no local builder was available. Full three-role scheduling/synthesis/refinement and UI integration also remain open. Issue 15 stays open; packaging preparation is not deployment completion. No shared VM, database, Secret or PVC change occurred during these merges. Existing README status labels have been reconciled; history above remains intact. Export the merged setup log using scripts/export_setup_log.py to refresh the existing external snapshot for the status chat; uploads remain a separate manual action.

## 2026-12-03 00:51 UTC - Jayden - Reported cluster preflight and verified local ARM64 backend image

Jayden supplied interactive cloud1 output: cloud1/cloud2/cloud3 Ready on K3s v1.37.2+k3s1; postgres-0 1/1 Running on cloud1, one restart about eight hours earlier; data-postgres-0 Bound with 2Gi local-path storage; postgres and postgres-headless Services present on TCP 5432; root filesystem 19G total, 9.3G used, 7.8G available (55% used). This is user-reported current infrastructure evidence. It establishes interactive SSH access for Jayden, not successful agent BatchMode authentication, backend deployment or database migration. Existing PostgreSQL data/storage were not changed by the agent.

Jayden selected a builder on his Mac. Installed Colima 0.10.3, Lima 2.3.0, Docker CLI 29.10.1 and Buildx 0.39.1 with Homebrew. Created build-only profile co3219-build using aarch64, 2 CPUs, 2GiB RAM, a 20GiB data disk, Apple Virtualization.Framework and Docker runtime; disabled Mac filesystem mounts, SSH-config modification and automatic Docker-context activation. No Kubernetes or login auto-start service was enabled. Explicit context: colima-co3219-build. ARM64 hello-world ran successfully. Ollama had no loaded model at the pre-build check.

Built clean reviewed source 7def0f48c09c6404eae48973f03b653e3a602c9a with `docker --context colima-co3219-build buildx build --platform linux/arm64 --load --provenance=false --build-arg PYTHON_IMAGE=python:3.14-slim@sha256:4106fd2b23bc61f5822ee27318c96fd6f1c0696c79ef0f5e2bcc9034bf159e59 -f story_api/Dockerfile -t co3219-story-api:git-7def0f48c09c6404eae48973f03b653e3a602c9a .`. Locked binary dependencies installed with hash verification. Observed image ID/manifest sha256:3c34320a69e18b95aa29a2d05fe7cbaffb8897ec419f1168d5ced5b09163a78d; platform linux/arm64; configured user 10001:10001 and actual process UID 10001.

Local container verification used a disposable PostgreSQL 17 container, random private test credentials and a separate temporary Docker network. Applied all four migrations and the existing bootstrap/migration script, verified restricted story_app authentication, then ran the actual image as separate API/coordinator containers with read-only roots, /tmp tmpfs, no added capabilities and no-new-privileges. PostgreSQL had no published port; API was published on Mac loopback only. /health returned ok, /ready returned ready, coordinator readiness succeeded. The existing `story_api.fake_round` drove fixed proposal/review responses through the container API and committed version 1 with five audit events. Evidence: docs/evidence/2026-12-03/local-container-check.json and local-container-round.json. An initial test-harness attempt used an internal Docker network that did not publish the requested host port; corrected only the local harness network configuration and reran successfully. No application code correction was needed. All temporary test containers, tmpfs database data, network and private credential files were removed.

Saved image archive outside Git at /Users/jayden/Repos/co3219-build-artifacts/7def0f48c09c6404eae48973f03b653e3a602c9a/co3219-story-api.tar, SHA256 92e9d8c468df9d1693471466c4baf1270a9d74cf5d74a7fdca20458d1225077d. Rendered the matching nonsecret manifests into the rendered subdirectory beside that archive. The source tag intentionally remains pinned to reviewed 7def0f4; subsequent documentation changes do not change the built source. Stopped the builder after export to release RAM. Updated k8s/backend/README.md with explicit-context start/build/export/stop instructions.

Limits: these are verified local ARM64 image/runtime results with fixed model responses, not real Ollama inference or K3s application rollout. Issue 15 remains open/in-progress. Manual image distribution and a single named shared deployment window still need coordination with Siji. Next: verified private cloud1 backup and isolated restore check, image transfer/checksum/import, runtime Secret provisioning, server dry-run, migrations and API/coordinator rollout. No shared cluster mutation occurred in this checkpoint.

## 2026-12-03 01:24 UTC - Jayden - Reported cloud1 backup creation and archive catalog check

Jayden supplied terminal output showing `pg_dump -U postgres -d storytelling --format=custom` executed through `sudo k3s kubectl exec -n storytelling postgres-0`, redirected into a private cloud1 file. The subsequent `pg_restore --list` through the same PostgreSQL container completed successfully and the conditional file listing ran. Reported archive: /home/jm989/co3219-private-backups/storytelling-20261203-012404.dump, 1.8K, owner jm989, permissions 600. Folder creation used umask 077 and directory mode 700. The dump and catalog commands read the existing database/archive; no restore, schema migration or application rollout was performed.

This is user-reported backup creation and catalog-readability evidence, not an independently inspected archive or full restore verification. The small archive size alone does not establish which rows are present. Off-VM copy, checksum comparison, isolated restore and data comparison remain pending before shared migrations. Codex prepared /Users/jayden/co3219-private-backups on the Mac with mode 700 for the next transfer; no backup file has yet been copied there. This entry is on the ongoing jayden/backend-rollout-15 branch and remains pending main merge.

## 2026-12-03 01:29 UTC - Jayden - Copied cloud1 backup restored and migrations rehearsed locally

Jayden supplied successful Mac archive-list/checksum output. Codex independently inspected /Users/jayden/co3219-private-backups/storytelling-20261203-012404.dump: 1816 bytes, permissions 600, SHA256 e57222986f9c25b3d4bf26d513042dac3417e94d1d48a53e9382b491ef56524b, matching Jayden's Mac output. The cloud1 checksum has not been supplied or independently checked, so source-to-copy checksum agreement remains pending.

Using PostgreSQL 17.12, started a new temporary local cluster with a mode-700 Unix-socket directory and no TCP listener. Created a separate co3219_restore_check database and restored this actual archive using `pg_restore --exit-on-error --single-transaction --no-owner --dbname=co3219_restore_check`. Restore succeeded. Its only user table was public.persistence_check with the single expected row (id 1, note saved before pod replacement), matching the previously recorded persistence checkpoint. The small archive is therefore consistent with the restored test data; no application story tables were present in the archive. This is not a fresh comparison against the current live cloud1 database.

Rehearsed all four existing migrations and bootstrap_runtime_role.sql from main e439fc4 on that isolated restored database. All succeeded, four migration records were present, and the legacy persistence row remained identical before/after. This rehearsal applied grants but did not provision or verify a new runtime password. Stopped the temporary PostgreSQL server and removed its socket/data directory; preserved the original copied backup unchanged. Nonsecret evidence: docs/evidence/2026-12-03/copied-backup-restore-check.json. No shared cluster/database/Secret mutation occurred. Remaining before shared rollout: source checksum comparison, agreed distribution/operator window, image transfer/import, shared runtime credentials, server dry-run, migration Job and runtime readiness checks. This log update remains on the ongoing deployment branch pending main merge.

## 2026-12-03 01:31 UTC - Jayden - Reported cloud1 backup checksum matches Mac copy

Jayden supplied cloud1 SHA256 e57222986f9c25b3d4bf26d513042dac3417e94d1d48a53e9382b491ef56524b for /home/jm989/co3219-private-backups/storytelling-20261203-012404.dump. It matches the independently computed Mac-copy checksum and supersedes the source-checksum pending status above. The source checksum remains user-reported; the copied archive, isolated restore and local migration rehearsal were independently checked. Updated copied-backup-restore-check.json accordingly. Backup copying and checksum verification are complete for this checkpoint; no shared migration or runtime deployment occurred. Next: transfer the verified backend image/archive and matching rendered manifests, verify the received image checksum, then coordinate the shared image import/Secret/migration/rollout window with Siji.

## 2026-12-03 01:35 UTC - Jayden - Reported backend transfer complete; deployment window awaiting coordination

Jayden supplied a completed Mac SCP screenshot showing the 52MB image archive and all three rendered YAML files transferred to /home/jm989/co3219-backend-7def0f4 on cloud1. The cloud1 screenshot reports archive SHA256 92e9d8c468df9d1693471466c4baf1270a9d74cf5d74a7fdca20458d1225077d, matching the independently checked local artifact, and lists migration-configmaps.yaml (13K), migration-job.yaml (2.3K), runtime.yaml (4.4K). Transfer completion/checksum on cloud1 are user-provided screenshot evidence; manifest presence/sizes are shown but their remote contents/checksums have not been independently compared. Saved screenshots at docs/evidence/2026-12-03/backend-transfer-mac.png and backend-transfer-cloud1.png.

When asked whether the single-operator window was agreed, Jayden explicitly answered that he still needs to coordinate it with Siji. Therefore image import, shared Secret provisioning, server migration Job/runtime applies and rollout commands remain pending coordination. Proposed operator: Jayden, assisted by Codex instructions, cloud1 initial placement only; image archive import method and source 7def0f4 are prepared. Backup exists on cloud1 and Mac and its copy passed isolated restore/migration rehearsal. Intended first-rollout rollback is to scale only the new API/coordinator to zero while retaining PostgreSQL, namespace, credentials and PVC; database restore is a separate incident procedure. No shared mutation has been performed or authorized by a claimed window at this checkpoint. Issue 15 remains open/in-progress for preparation and awaits the agreed window for rollout.

## 2026-12-03 13:14 UTC - Jayden - Siji confirmed sole-operator backend deployment window

Jayden relayed Siji's explicit confirmation that Jayden's sole-operator window starts now and lasts until Jayden gives the all-clear. Siji has paused shared Kubernetes changes; independent coding and read-only checks can continue. This supersedes the pending-window status above. Recorded confirmation/scope in issue 15. Operator is Jayden on cloud1, assisted by Codex instructions. Scope remains the reviewed archive import, separate runtime credential, server validation, migration Job and initial one-API/one-coordinator cloud1 deployment; existing PostgreSQL/PVC/admin credentials are preserved. First-rollout rollback scales only the new runtime Deployments to zero. No completion or release of the window is inferred until explicitly reported.

Current health must be refreshed before applying because the earlier preflight/backup checkpoint was overnight. Import, new Secret, live migrations, runtime rollout and readiness remain pending execution/results at this entry. The temporary rollout worktree directory was absent after the overnight gap; restored the existing branch at its pushed 5241ea7 checkpoint into /Users/jayden/Repos/co3219-worktrees/backend-rollout-15. Source and prior evidence were recovered from Git without changing the root working branch. Future rollout log entries continue on that persistent worktree/draft PR 32.

## 2026-12-03 14:03 UTC - Jayden - Reported backend image available in cloud1 Kubernetes image store

Jayden supplied successful `sudo k3s ctr -n k8s.io images list` output containing docker.io/library/co3219-story-api:git-7def0f48c09c6404eae48973f03b653e3a602c9a, digest sha256:3c34320a69e18b95aa29a2d05fe7cbaffb8897ec419f1168d5ced5b09163a78d, size 51.5MiB, platform linux/arm64 and io.cri-containerd.image=managed. The tag/digest/platform match the locally verified backend image. This is user-reported image-store evidence; the preceding filtered lookup returned no match, so success is recorded only at this later checkpoint. No running backend pod is inferred from image availability. Siji's sole-operator window remains active until explicit all-clear. Next: check existing story-api-database Secret metadata and story_app role presence before provisioning any new credential; then server validation, migration Job and API/coordinator rollout. Shared runtime credentials, schema and workloads remain unverified/pending.

## 2026-12-03 14:05 UTC - Jayden - Reported runtime Secret and database login absent

Jayden supplied cloud1 output: `kubectl get secret story-api-database -n storytelling --ignore-not-found` returned no resource, and the read-only pg_roles query for story_app returned zero rows. Initial runtime Secret/account provisioning is therefore the next guided step. The proposed password is generated only on cloud1 into a private file outside Git, with exclusive creation to preserve any existing file, then loaded using --from-file=PGPASSWORD. No password is printed or requested in chat. The Secret creation and database login are still pending verified output; the reviewed migration Job creates the role, grants and initial password later. Existing PostgreSQL admin credentials remain unchanged, and the sole-operator window is still active.

## 2026-12-03 14:08 UTC - Jayden - Reported runtime password file and Kubernetes Secret created

Jayden supplied successful output from exclusive private password-file creation on cloud1, followed by `secret/story-api-database created` using --from-file=PGPASSWORD with /home/jm989/co3219-private/story-api-password. Secret metadata shows type Opaque and one data entry. No password was displayed, read by Codex or committed. This is user-reported provisioning evidence; runtime authentication is not yet verified and story_app creation/password assignment remains the migration Job's responsibility. Admin credentials were not rotated. Next: verify existing postgres-credentials metadata and perform all three server dry-runs before shared ConfigMap/Job applies. The coordinated sole-operator window remains active; migration Job and runtime workloads are still pending.

## 2026-12-03 14:11 UTC - Jayden - Reported admin Secret present and partial server validation passed

User screenshot confirms postgres-credentials present as Opaque with one data entry. Server dry-run of migration-job.yaml succeeded twice; runtime.yaml dry-run succeeded for story-api-config, story-api Deployment, story-coordinator Deployment and story-api Service. The screenshot does not show a migration-configmaps.yaml dry-run; the Job was checked twice instead. Therefore migration ConfigMap server validation remains outstanding and no complete three-file validation or actual workload creation is inferred. Saved screenshot: docs/evidence/2026-12-03/backend-server-dryrun-partial.png. Next guided action is only the missing ConfigMap dry-run. Live migration execution and runtime rollout remain pending within the existing coordinated window.

## 2026-12-03 14:13 UTC - Jayden - Confirmed remaining ConfigMap dry-run; migration execution next

Jayden confirmed the requested migration-configmaps.yaml server dry-run passed; raw output was not supplied for this final check. This completes user-reported server validation of all three deployment files, supplementing the previous screenshot. The next guided phase applies only the migration ConfigMaps and one-shot story-api-migrate Job, waits for successful completion and inspects its logs before any runtime apply. The reviewed script applies four migrations/bootstrap, provisions the initial story_app password from the private runtime Secret and verifies actual restricted-role authentication. Those live outcomes remain pending until execution output is supplied. API/coordinator Deployments have not yet been reported applied. Sole-operator window remains active.

## 2026-12-03 14:16 UTC - Jayden - Reported live migration Job completed and restricted login passed

Jayden supplied `job.batch/story-api-migrate condition met` and the migration Job logs. The output shows the four migration transactions committing, bootstrap REVOKE/GRANT operations committing, initial ALTER ROLE/password transaction committing, and final `story_app` from the script's actual password-authenticated runtime login check. No errors or password values were shown. These are user-reported live Job/authentication results on the shared cloud1 database, superseding the prior local-only migration status. A separate live SELECT count from schema_migrations and legacy persistence row verification are the next checks; they have not yet been reported. API/coordinator runtime rollout, service/readiness and image-ID/revision verification remain pending. Existing single-operator window stays active.

## 2026-12-03 14:22 UTC - Jayden - Reported API/coordinator rollout ready and legacy data preserved

Jayden supplied live SQL results: storytelling.schema_migrations contains four records; public.persistence_check retains id 1 and note saved before pod replacement. Applying runtime.yaml reported creation of story-api-config, story-api and story-coordinator Deployments, and story-api Service. Both rollout-status commands returned successfully rolled out. Reported pods: story-api-65b588775d-fxt9c and story-coordinator-86cfc7f6d7-xb8wn each 1/1 Running on cloud1 with zero restarts, at 10.42.0.43 and 10.42.0.44 respectively; migration pod Completed. PostgreSQL remains 1/1 Running on cloud1 at 10.42.0.40 with two recorded restarts (latest about 21 minutes earlier); this output does not establish the restart cause. API Service is private ClusterIP 10.43.207.148 on TCP 8000; clients should use story-api.storytelling.svc.cluster.local, not these observed pod addresses.

This is user-reported successful shared backend rollout and preserved legacy data, not a completed storytelling round. Post-rollout private Service/DNS checks, explicit API runtime DB user, running image IDs/revisions and functional story read/write remain to be verified before issue 15 closure. Real-model/cross-node collaboration stays under issue 17. Sole-operator window remains active; no deployment-complete/all-clear has yet been reported.

## 2026-12-03 14:25 UTC - Jayden - Reported private API readiness, runtime role and image identities verified

Jayden supplied a request executed inside story-coordinator to http://story-api.storytelling.svc.cluster.local:8000/ready returning status ready. This verifies reported coordinator-pod-to-API-Service DNS/HTTP/database readiness within cloud1, not cross-node worker/model access. A separate SQL current_user query inside the API container returned story_app. Both runtime pods report cloud1 placement, imageID sha256:a5fc463799ae44d6cc628a61f93da9889725162c028258712c5a101fcd63656f and Deployment revision 1.

Codex independently opened the saved local image archive: imported manifest sha256:3c34320a69e18b95aa29a2d05fe7cbaffb8897ec419f1168d5ced5b09163a78d references configuration digest sha256:a5fc463799ae44d6cc628a61f93da9889725162c028258712c5a101fcd63656f. Configuration is linux/arm64, user 10001:10001. The reported pod imageID is the matching configuration digest, not a different image. This clarifies the earlier engine image ID/manifest terminology without altering the recorded digest values. Nonsecret identity evidence: docs/evidence/2026-12-03/deployed-backend-identity.json.

Remaining backend functional check: create/read a labelled smoke-test story through the private API and independently check its canonical row plus version-zero history under runtime credentials. No real inference, proposal/review completion or worker deployment is inferred from these readiness checks. Sole-operator window remains active until the remaining verification and explicit all-clear.

## 2026-12-03 14:28 UTC - Jayden - Reported deployed story persistence test passed; backend handover prepared

Jayden ran the provided smoke script from the deployed coordinator container against the private story-api Service. Reported story 6e503bc5-1cf6-4b7e-b1ed-216a9bb5a5c2 at version 0, api_readback_matches true, database_row_matches true, history_rows 1. The script created one labelled fixed-text test story, retrieved it through HTTP and directly checked its PostgreSQL canonical row and initial version history using runtime credentials. These are user-reported deployed functional results; no model call, round request or proposal/review was part of this test. Evidence: docs/evidence/2026-12-03/deployed-story-persistence.json.

The initial cloud1 backend build, backup/restore preparation, shared schema/runtime credential provisioning, rollout/readiness, image/revision identity and initial story persistence checkpoint is complete. Updated existing READMEs to reflect these results. Issue 15 stays open for its remaining live task-claim/model-reachability validation; worker deployment and the first real distributed round remain under issues 16/17. Full three-role orchestration, frontend integration, scaling and failure experiments remain separate unfinished work. No extra capacity or high availability is inferred.

Prepared an all-clear handover for Jayden to relay to Siji, including private in-cluster API base URL http://story-api.storytelling.svc.cluster.local:8000. Codex has not sent an external message and has not assumed the release was relayed. No further shared mutations are planned in this checkpoint; subsequent worker/shared tests require coordinated operators. Draft PR 32 consolidates the accumulated factual deployment evidence for independent review and main merge; the existing external setup-log snapshot is refreshed only after that merge.

## 2026-12-03 14:45 UTC - Jayden - PR 32 merged and backend deployment evidence on main

Verified GitHub state: [PR #32](https://github.com/jm989/co3219-coursework/pull/32) merged on 3 December at 14:32:50 UTC as commit 8823b2ecf5a92f2d21b8241493e4c2ba0128e715. Its exact source head 498ad899b2edfc62c2e715ecc64410b90bbc6527 passed independent agent review with no actionable findings; the review report is recorded in the PR. The reviewer inspected all ten documentation/evidence files, including the three screenshots, and checked provenance, JSON, preserved history, image manifest/config linkage and absence of credentials. No application code or manifests changed in that PR.

This supersedes the 14:28 entry's draft/review-pending description. Main now includes the backup/restore rehearsal, user-reported coordinated cloud1 migration/rollout, private API/runtime-role/image/revision checks, and successful version-zero story persistence evidence. The root checkout was fast-forwarded and the existing external setup-log snapshot plus evidence assets were refreshed after the merge. The explicit merge outcome was initially recorded only on GitHub/issue comments; this entry corrects that omission in the authoritative log. Export this corrected entry again after its documentation update merges.

Scope remains unchanged: issue 15 is open for live task-claim/model-reachability checks; worker deployment, the real cross-node proposal/review round, full three-role orchestration, UI integration, scaling and failure evaluation remain outstanding. The all-clear message was prepared for Jayden to relay; actual relay is not confirmed in this log.

## 2026-12-03 14:50 UTC - Jayden - Confirmed deployed API pod reaches private Ollama endpoint

Jayden confirmed the requested /api/tags request from the deployed story-api pod to http://100.98.95.52:11434 succeeded. Raw pod JSON was not supplied, so this is user-confirmed endpoint reachability rather than independently inspected response content or generation evidence. Earlier in the same session Codex independently checked the Mac Tailscale address (100.98.95.52), its API listener and /api/tags listing qwen3.8:27b; ollama ps showed no loaded model at that earlier check. No new inference is claimed. Updated issue 15's model-connectivity acceptance point; it remains open for live worker task-claim validation.

Reviewed current main at 630e8751c317101aa427cde21ead0384a25df15c, which is the merged PR 33 correction explicitly recording PR 32's merge. This new checkpoint is on jayden/backend-integration-checks-15 pending main merge, not yet part of the exported Sources snapshot. Shared deployment and version-zero persistence remain verified by the prior user outputs; live worker protocol/model generation and first cross-node round remain pending under issues 12/16/17. Avoid probing task claims with an unmanaged worker that could take other shared work.

Audited existing failure-test source and posted the coverage/gap handover on issue 18: reuse concurrent claims, expiry, duplicate/lost-ack, restarts, stale commit and authority-outage tests; independent preparation may define timing/evidence collection, while live worker/node failure scenarios wait for issue 17 and a coordinated operator. No tests were rerun, new failure evidence claimed or shared resources changed during this source audit. Scaling implementation/preparation under issue 19 can proceed independently; its live acceptance still needs deployed workers and a first real round.

## 2026-12-03 15:08 UTC - Siji - Cloud3 worker pilot prepared and image sent

- Handover: The backend operator reported the cloud1 API/coordinator deployed, migrations applied and story persistence passed, and explicitly released the backend-only operator window. The in-cluster API base is `http://story-api.storytelling.svc.cluster.local:8000`. Claimed the worker pilot in [#16](https://github.com/jm989/co3219-coursework/issues/16#issuecomment-7382443078) on `siji/worker-rollout-16`.
- Environment and verification: `python3 -B -W error::ResourceWarning -m unittest discover -s worker -v` passed 28 tests on Siji's Mac. The proposed Deployment passed an offline Kubernetes v1.34 OpenAPI check and assertions for cloud3 placement, two replicas, pod UID identities, the private API address and the pre-imported-image policy. The committed manifest selects two continuity workers, with one identity per pod for independent review.
- Container evidence: Built `docker.io/library/co3219-continuity-worker:630e875` with the existing Dockerfile and `nerdctl build --platform linux/arm64` in a disposable ARM64 Lima guest. The packaged entry point ran as UID 10001 with a read-only root, no added capabilities and isolated networking. It claimed a proposal task, used a fixed mock Ollama reply and submitted the result through a local mock API. Re-imported the saved archive into a separate containerd namespace and verified the tag, platform and configured user.
- Image evidence: The manifest digest is `sha256:426149f9b163be571650b02305d4327b4d9d5174898c49f784139f4661af2c38` and the configuration digest is `sha256:a8adb4bd2b7eab5d49464367166730b0e1dad2f6cdf9c625a853e4248f50e914`. The archive `co3219-continuity-worker-630e875.tar` matched SHA-256 `001ef0f0fe618e781e7de2c2dcef8bdbf72d02abd9a95cc3b2d8de233c70b876`. Tailscale Taildrop reported successful transfer to the cloud3 inbox for the archive and its checksum file. Receiver checksum and K3s import remain pending. Siji's Mac also reached Ollama's model-list endpoint over Tailscale and verified `qwen3.8:27b` is listed.
- Limits and next checkpoint: cloud3 was online in Tailscale and answered SSH, but rejected non-interactive authentication from Siji's Mac. The Mac has no cluster kubeconfig. A named operator must receive, verify and import on cloud3, then hand over to an authenticated control-plane operator for server dry-run, pilot apply and pod checks. No shared Kubernetes mutation, live worker process, cross-node pod access or real-model round was verified in this checkpoint. Three-role and multi-node deployment acceptance remains open.

## 2026-12-03 15:18 UTC - Jayden - Bounded worker scaler implemented and locally verified for issue 19

Claimed independent implementation preparation on jayden/worker-scaling-19 from merged main 630e875. Added story_api/scaling_policy.py and scaler.py, observe-only manifest renderer/template, synthetic demo and the operator/measurement runbook in k8s/scaler/README.md. No worker files, public API/lease contract, database migrations, running image, shared RBAC, Secret or replica counts changed. Exact worker Deployment and capacity bounds remain for agreement with Siji; enablement requires the working #16/#17 baseline and a coordinated operator window.

The sampler uses short read-only PostgreSQL transactions to count both current propose/review phases, pending/expired leases, active leases and oldest pending age. It excludes terminal/deadline-expired/stale work and invalid story snapshots. The policy bounds requested replicas, reserves independent reviewer capacity, waits for ready/settled capacity before growth, and requires an idle queue/no active leases plus cooldown before shrinking. Startup/reconnect/manual replica changes restart cooldown. A namespace-scoped PostgreSQL session advisory lock prevents competing active scaler instances; actual writes atomically test Kubernetes resourceVersion and replica count before patching only the agreed Deployment's scale subresource. DB/HTTP failures stop writes and produce sanitized JSON samples.

The CLI and renderer observe by default; applying requires explicit min/max, and rendering requires a concrete image and worker target. Runtime guard rejects shared/literal WORKER_ID and missing positive CPU/memory requests/limits. Proposed prerequisite is WORKER_ID from metadata.uid, without modifying Siji's deployment files. Namespace Role allows only get of the named Deployment and get/patch of its scale subresource. One nonroot/read-only-root scaler is proposed on cloud1; the current deployed git-7def0f4 image lacks these new modules, so a separate reviewed build/import is still required. The runbook preserves a minimum three-agent fleet for the coursework, covers resource budgeting, enablement/rollback and queue/latency/throughput/CPU/RAM measurements. Idle observations are not a drain handshake; concurrent arrivals can still require normal lease recovery after scale-down. The shared runtime DB credential retains application grants, despite the scaler's read-only sampling transactions; no dedicated read-only DB role or HA/fencing system is claimed.

Validation on Jayden's Mac using Python 3.14.6 and disposable PostgreSQL 17: all 32 scaler tests passed, including actual queue filtering, read-only transactions and exclusive/released leadership; fake Kubernetes transport tests cover token rotation, TLS configuration, atomic preconditions, conflicts, permission errors, response bounds and no patch on DB loss. Full API/export suite passed 114 tests (includes the 32 scaler tests and five exporter tests), with existing dependency deprecation warnings; all 28 worker tests passed with ResourceWarning as error. CLI help and whitespace checks passed. Captured scripts.demo_scaling output in docs/evidence/2026-12-03/scaling-policy-demo.json: simulated 1-to-2 scale-up, held during work/cooldown, then 2-to-1 after sustained idle. This uses synthetic samples/clock and simulated successful replica changes, not live Kubernetes or performance evidence. A later sanitized error-class/HTTP-status diagnostic change passed the targeted 32-test rerun; final independent review is pending before merge.

Issue 19 remains open/in-progress for implementation review and later real replica/resource/throughput verification. No shared scaler rollout or real inference was performed. PR 34 independently tracks the recent user-confirmed deployed-pod model reachability; it is not merged by this preparation. Existing external Sources snapshots are refreshed only from merged main, not this unreviewed branch.

## 2026-12-03 15:22 UTC - Jayden - Scaler concurrency review finding corrected

Independent reviewer inspected PR 36 at 16dd000 and passed all 32 scoped tests, identifying one P2 race: Deployment template validation could use an older snapshot than the subsequent Scale GET. Corrected at 1fb42af by requiring equal Deployment/Scale resourceVersions in addition to UID/replicas. Added a regression proving the mixed snapshots conflict before queue sampling or a PATCH. Self-review also found that restoring a configured minimum bypassed the existing-ready-capacity guard; now it holds when existing replicas are unready, while still permitting a zero-replica pool to start. All 33 targeted scaler tests passed after corrections. The earlier final baseline full run passed 114 API/export tests; the corrected full suite is being rerun before merge. Independent corrected-head follow-up is pending.

Read-only compatibility check of Siji's separate pilot PR 35 at 3b7383b: its proposed story-worker-pilot target uses two cloud3 replicas, pod-UID WORKER_ID and positive CPU/memory requests/limits, matching the scaler's worker prerequisites. This is source compatibility only, not approval of a live scaling range, merged/deployed worker evidence or a completed round. Siji's files and cluster remain unchanged by this preparation. Agree exact target and full-fleet bounds before any controller enablement.

## 2026-12-03 15:26 UTC - Jayden - Corrected scaler independently cleared and final regression passed

The independent reviewer cleared corrected source head 1fb42af11818650dd4ee21065faafd0f00fbf048 with no remaining actionable runtime finding and independently passed all 33 scaler tests. This supersedes the corrected-review-pending status at 15:22. The mixed-resourceVersion regression proves no PATCH is attempted, and the minimum-capacity guard is covered. Parent final full run passed 115 API/export tests (33 scaler, five exporter included) with the existing dependency deprecation warnings; the 28 worker tests also passed during this preparation. No source changes followed the cleared runtime head; subsequent edits record only these review/results. The documentation-only review of 1166a45 requested that this completed review be reflected explicitly, addressed by this entry. PR 36 contains the implementation and review history; live acceptance remains pending under issue 19. No shared resources changed.

## 2026-12-03 15:26 UTC - Jayden - PR 36 merged; scaler preparation on main

Verified [PR #36](https://github.com/jm989/co3219-coursework/pull/36) merged at 15:25:40 UTC as 56dbe4174760add1f21b42b879b6c57da73921f7 after independent exact-final-head clearance of b3ee6b46f6c4c60b7ebd82206593cb9002a8f3af. Main contains the bounded scaler, policy, renderer/template, runbook, 33 scoped tests and synthetic demo. Root checkout was fast-forwarded. Issue 19 remains open for agreed worker target/capacity, scaler image/server validation and measured live scale-up/down/performance after issues 16/17; the implementation is not enabled in K3s.

Reconciled the separate model-connectivity checkpoint branch with this main, preserving both append-only setup-log histories. The 14:50 model reachability entry is included with its original user-confirmed provenance; issue 15 still needs live task-claim verification. Siji's pilot PR 35 remains a separate review/deployment checkpoint. This documentation handover makes no shared cluster change, model inference claim or worker-window release assumption. Refresh the existing external log/evidence snapshot from merged main after this documentation update merges.

## 2026-12-03 15:39 UTC - Jayden - Worker pilot PR 35 reviewed and merged

Reviewed Siji's PR 35 source head 3b7383b7a9a7f2de3c0d21567195fd5f6087445b against current main c615876. Independently passed all 28 worker tests on Python 3.14.6 with ResourceWarning as error, official Kubernetes v1.37.2 offline Deployment OpenAPI validation and targeted checks for cloud3 placement, two replicas, unique pod-UID worker IDs, private endpoints, explicit imported image, nonroot/read-only security and resource bounds. No blocking runtime/security finding in the two-worker pilot scope. This does not establish live API-server validation, receiver-side image availability or real inference; Siji's container/archive/Taildrop evidence remains contributor-reported.

The only merge blocker was the append-only setup-log conflict. Merged current main into the pilot, preserved both contributors' entries in timestamp order, and verified worker source/manifest/runbook were byte-identical to reviewed 3b7383b. Approved exact integration head 20b80ef91c16c3a0f7a0d1ca9c4b863a23b0302f in the GitHub review, then merged [PR #35](https://github.com/jm989/co3219-coursework/pull/35) at 15:39:30 UTC as b45f81ae39d1f54a632d3bd7f582701c8c206c37 under standing merge authorization. This explicitly records the merge outcome. The prior model/scaler documentation PR 34 is also merged as c615876ba3a78bacdb05c1a7fbe00ea32e8b4b61. Root checkout was fast-forwarded; export the existing snapshot after this checkpoint merges.

Siji's now-merged 15:08 handover reports that the backend operator released the backend-only window. This is peer-reported confirmation of that handover, superseding the earlier log's unconfirmed-relay status; Codex did not send an external all-clear itself. The proposed worker sequence is Siji receiving/verifying/importing on cloud3, then an explicitly handed-over Jayden control-plane window for server dry-run/apply and pod checks. No such import/apply or new window start is inferred from merging. Issues 16/17 remain open: two continuity workers on cloud3 are only a first proposal/review pilot, not the final three-role/multi-node application. No shared resource changed during review.

## 2026-12-03 16:15 UTC - Jayden - Local workload evaluation runner preparation

Continued independent issue #18 preparation on jayden/evaluation-runner-18 from merged main 154da3a. Added story_api/evaluate.py and docs/evaluation-runner.md, linked from story_api/README.md. The bounded driver creates fresh labelled stories, submits one idempotent round per story and records per-case IDs, timings, outcomes and integrity checks. Optional read-only story_app verification checks canonical/history content and facts, one accepted commit, independent author/reviewer and terminal task/lease/submission evidence. Optional bounded Kubernetes get/top sampling strips env/args/annotations, reports unavailable metrics and does not mutate the cluster. Outputs are exclusive mode-600 JSON with atomic checkpoints, sanitized errors, context declarations, source hash and full-wall-time throughput. Timeouts do not cancel server work. Story creation never retries; round retries preserve their key/prompt.

Actual local validation on macOS/Python 3.14.6/PostgreSQL 17: the first full regression passed 130 API/export tests (15 initial evaluator cases included), with existing dependency deprecation warnings. Independent review then identified malformed-write uncertainty and terminal-status loss on integrity timeout; corrected both and added regression coverage. Corrected targeted evaluator suite passed 19 tests, and existing worker suite passed 28. The runner tests use actual temporary PostgreSQL/API/coordinator processes and two fixed-response worker threads; no shared K3s or model endpoint is used. docs/evidence/2026-12-03/evaluation-local-fixture.json is an actual three-story concurrent fixture run with three completed/SQL-verified rounds, six task leases and six history rows. Its timestamps/latencies/throughput are local fixture measurements, not real inference capacity. The source hash identifies the tested runner; operator-declared environment/model/worker/source metadata is explicitly not independently verified.

The runbook describes execution hosts, optional SQL credentials already in the API pod, copying the single evaluator into writable /tmp because deployed 7def0f4 lacks it, durable evidence export and measurement limits. No image rebuild, worker change, shared workload, outage, scaling or deployment occurred. Issues 16/17 still gate real-model evaluation; issue 18 remains open for coordinated recovery/authority/node experiments and accepted-application backup evidence. Issue 19 still needs live scaling/performance evidence. Independent final corrected-head review and final regression checkpoint follow before merge.

## 2026-12-03 16:17 UTC - Jayden - Evaluation runner corrected and independently cleared

The reviewer independently cleared exact source/evidence head 1d94d03d863548056b3f49e9bf8604c1e0538ef8 with no remaining actionable findings and passed all 20 evaluator tests. In addition to malformed acknowledgements and integrity timeouts, the final regression preserves uncertainty when an earlier round request may have committed and its retry returns a permanent 403; a later error cannot prove the first write failed. Per-attempt counts/uncertainty are checkpointed, and a valid receipt clears uncertainty. Resource/recorder writes are synchronized, and the collector is joined before postflight metadata changes.

Parent final regression at that source head passed 135 API/export tests (20 evaluator tests included) with the existing 28 dependency deprecation warnings; 28 worker tests passed. CLI help and whitespace checks passed. Regenerated the three-case fixture and verified its runner source SHA256 matches story_api/evaluate.py. Its measured throughput is only local fixed-response evidence. PR 38 contains the implementation, runbook, tests and review corrections. This entry supersedes the prior pending-final-review/test status; merge outcome follows separately. No shared cluster change or live inference/failure result is claimed.

## 2026-12-03 16:18 UTC - Jayden - Evaluation runner PR 38 merged

Verified [PR #38](https://github.com/jm989/co3219-coursework/pull/38) merged at 16:18:23 UTC as 8f214154ef746ae7467eb2355c20e33de0cb1b2d after independent exact-final-head clearance of 159670713ddcae53a15f13ae31447e7dc69f4e26. This supersedes the prior merge-outcome-pending status. Main now includes the evaluator, 20 scoped tests, local fixture evidence, runbook and validation log. Final validation remains 135 API/export tests plus 28 worker tests; no implementation changed after source head 1d94d03. Root checkout and external upload snapshot are to be refreshed from merged main after this handover entry merges.

Rechecked the issue board: issue 16 still records receiver-side cloud3 image verification/import and an explicit handover for cloud1 pilot apply as pending; issue 17 remains open with no real-round completion evidence. The evaluator is ready for use after that first integrated round and an agreed workload window. Issues 18/19 remain open for live failure/scaling evidence, rather than being closed on local preparation. No shared workload, cluster change, model inference or external all-clear message occurred during this work.

## 2026-12-03 16:47 GMT - Jayden - Local scaler and evaluator ARM64 image

Built the existing backend Dockerfile from clean source bbca0580c31a0922539ecb017a83b8359124974a using the dedicated Colima co3219-build profile and pinned Python ARM64 base digest. The locked dependency file was installed with hash verification. Image tag, exact build command, base and lock identities, versions and nonsecret checks are recorded in docs/evidence/2026-12-03/scaler-evaluator-image.json. Manifest digest is sha256:fa3ca78cf1a66a928b8eecb3ab5cbb7eadf980a938b3d352c02a6fa04b3391fb; its configuration digest is sha256:21ce804a3a01b3cd45798240545f5e6b005dfe5633bccbe005a7b3083fe6a945.

Actual containers imported API, coordinator, scaler and evaluator and ran the three available CLI help paths with no network, read-only roots, bounded tmpfs/resources and process UID 10001. Saved the archive outside Git; SHA256 3572ec35d35227b53ec2aac9f9ac6d5f0c67a7e9acac4bcc3ad9dc8fcbc28913. A reload into the same builder retained both identities; the original image was already present. Prior source validation was 135 API/export and 28 worker tests, as recorded above.

This is local packaging evidence. No image was imported into K3s, no shared workload, database or model was contacted, and no controller was started. Issue 19 live scaling, resource and performance acceptance remains open after issues 16/17 and a coordinated operator window.

## 2026-12-03 16:48 UTC - Jayden - ARM64 tools image PR 41 merged and UI identity checked

Verified PR #41 merged at 16:48:46 UTC as b94784be3e069ba6e403276dd13ba27e025a55bd after independent GPT-6.1 Terra review cleared exact head eb64556a9e7ba7d8f95c90aa7be7be90f0e5e6d2. A separate GPT-6.1 Terra tester passed actual isolated container checks; the implementation, review and testing roles were restarted on that model at Jayden's request, retaining earlier build artifacts. Parent independently confirmed co3219-build is stopped. This records the merge outcome and completed local packaging checkpoint for #40; the manifest/config/archive identities and same-store reload limitation are in scaler-evaluator-image.json. Live #19 scaling/performance acceptance remains open. No shared import, apply or backend replacement occurred.

Jayden confirmed the visible UI URL is http://127.0.0.1:8080 and that Siji has not yet confirmed cloud3 import/handover. Read-only test-agent inspection identified the prototype process/source and served HTML, matching prototypes/story-workshop with create_app(DemoBackend()). Parent separately verified GET /api/stories/demo returns id demo/version 3 and the local OpenAPI has no /ready path. These checks establish the running prototype's availability, not persistent UI integration or PostgreSQL storage. Posted the finding on #14; preserve the working prototype while Siji implements the persistent adapter. No story POST, generation or shared workload was used for this identity check.


## 2026-12-03 16:57 UTC - Jayden - Independent planning, proposal and evidence preparation merged

GPT-6.1 Terra planning split remaining independent preparation between implementation, testing and review agents, with separate worktrees and parent-owned log/integration. PR #44 merged at 16:55:27 UTC as 62b91ba4c812c4f1f019098ff30d87f9de681cad after corrected-head 20ae4f187efb9fcad85ec7be5a7ba37fd2610244 cleared independent review. Added docs/evidence-index.md and docs/demo-checklist.md, distinguishing local fixtures, operator-reported deployed results, actual container checks and missing live proof. Fixed the initial synthetic-round provenance wording to identify the actual coordinator and fixture workers accurately. No demo or submission is claimed completed.

PR #45 merged at 2026-12-03T16:57:17Z as 4293232fbdd9cc93819c9c3075004725c85742b1 after independent tester and reviewer cleared exact head 483970168a1ff0c3b1bc98722f5766cb4123755f. Added docs/proposals/three-role-refinement.md and docs/evaluation-experiments.md. Five illustrative JSON records parse and candidate/review lineage is consistent; source claims and whitespace checked. Corrections clarify unverified pilot deployment, expected authority outages versus unexpected shared impact, missing-ID write reconciliation and assignment-dependent capacity. No unchanged runtime suite was rerun for these documentation-only additions.

The role workflow is PROPOSED/UNAPPROVED: three contributions, synthesis, independent candidate review and at most one feedback revision/re-review, with a proposed seven-result/two-lease-per-task budget whose actual model-call bound depends on compliant workers. Minimum independence compares candidate author and reviewer; contributor bias and optional stricter separation are explicit. Existing v1 stays unchanged. Siji must agree the new workflow, eligibility, capabilities, protocol/migration and budgets before runtime implementation; publication is not agreement. Issue #43 tracks that decision. Evaluation scenarios and demo commands are prepared, not executed. No shared Kubernetes/model/workload operation occurred; #16/#17 and the operator handover still gate live work. Individual reports remain independently authored.

## 2026-12-03 17:12 UTC - Siji - Verified cloud3 worker image import and handed over to Jayden

- Environment and provenance: Siji ran the import on the ARM64 Ubuntu K3s worker `cloud3` from Siji's Mac over Tailscale SSH during the [named sole-operator window](https://github.com/jm989/co3219-coursework/issues/16#issuecomment-7385804919) opened at 17:00 UTC. Siji supplied console output showing both receiver-side SHA-256 checks returned `co3219-continuity-worker-630e875.tar: OK`. The approved archive SHA-256 is `001ef0f0fe618e781e7de2c2dcef8bdbf72d02abd9a95cc3b2d8de233c70b876`.
- Verified result: `sudo k3s ctr -n k8s.io images import co3219-continuity-worker-630e875.tar` reported the expected OCI manifest. The helper's final lookup then failed because its awk variable name was reserved. A separate read-only `sudo k3s ctr -n k8s.io images list | grep -F "docker.io/library/co3219-continuity-worker:630e875"` returned the installed tag, manifest digest `sha256:426149f9b163be571650b02305d4327b4d9d5174898c49f784139f4661af2c38`, `linux/arm64`, 41.8 MiB and `io.cri-containerd.image=managed`. The digest matches the prepared worker image in PR #35. The import was performed once.
- Handoff and limits: Siji released the import window and [handed the next sole-operator window to Jayden](https://github.com/jm989/co3219-coursework/issues/16#issuecomment-7386149633). Jayden is to record the cloud1 start before running the server dry-run, applying the worker pilot from merged main and checking both pods on cloud3. This checkpoint confirms the receiver-side image in K3s containerd. Cloud1 apply, live worker polling, pod-to-API/Ollama checks and the first real-model round in #17 are pending. Issues #16 and #17 remain open.


## 2026-12-03 17:27 UTC - Jayden - Worker pilot preflight passed; operator window active

Jayden supplied cloud1 terminal output showing cloud1/cloud2/cloud3 Ready, API and coordinator successful rollouts and each at 1/1 readiness on cloud1 with the existing git-7def0f4 image. PostgreSQL remains 1/1 Running, with two historical restarts; no cause is inferred. Migration pod Completed. No worker Deployment or worker pod is present in the supplied listing. These are user-reported preflight results, not worker launch, fresh database query or real-model round evidence.

PR #47 is merged as 8847170284a1c91efb6d4785d177c5136bf8d839, recording Siji's receiver-side image verification and explicit release. Jayden recorded the new worker-only window in issue16 comment7386498541 at17:25:58UTC. Scope is reviewed pilot validation/apply and pod connectivity checks; competing shared changes remain held. Codex verified the Mac source /Users/jayden/Repos/co3219-coursework/k8s/worker/cloud3-pilot.yaml (1504bytes) SHA256 5ce0fd62b3fab09ddc1c87bbb83baf5d3d14f4dbf14a19a65329aa08538a1a90. Transfer to cloud1, server validation and worker apply remain pending. This branch entry is unmerged until the deployment checkpoint PR is reviewed.


## 2026-12-03 17:31 UTC - Jayden - Worker manifest transfer and server validation passed

Jayden supplied successful Mac-to-cloud1 scp output for the reviewed pilot, followed by cloud1 sha256sum --check reporting /home/jm989/cloud3-pilot-8847170.yaml: OK against SHA256 5ce0fd62b3fab09ddc1c87bbb83baf5d3d14f4dbf14a19a65329aa08538a1a90. The subsequent sudo k3s kubectl apply --dry-run=server -f command reported deployment.apps/story-worker-pilot created (server dry run). The earlier attempt to run the Mac-source scp command inside cloud1 failed with source not found; the successful transfer was rerun from the Mac. These are user-reported successful transfer/integrity/API-server validation results. No worker launch is inferred from dry-run; real apply, rollout, cloud3 placement and connectivity checks remain next in the active worker-only operator window.


## 2026-12-03 17:33 UTC - Jayden - Two-worker cloud3 pilot rolled out

Jayden supplied cloud1 output showing the real apply created deployment/story-worker-pilot and rollout status succeeded. The subsequent labelled pod listing showed story-worker-pilot-77f84d786d-4t2tx at 10.42.2.7 and story-worker-pilot-77f84d786d-r5fb8 at 10.42.2.8, both cloud3, 1/1 Running, zero restarts, age38s. These are user-reported live rollout/placement results; no generation, completed task or accepted story round is inferred. Per-pod identity/API/model-list connectivity and running image identities remain to be recorded. The two continuity replicas are a first proposal/review pilot, not final three-role/multi-node agent acceptance. The existing worker-only operator window remains active until its checks and explicit release.


## 2026-12-03 17:36 UTC - Jayden - Both worker identities and private connectivity verified

Jayden supplied live cloud1 kubectl identity output for the two cloud3 pods. Pod4t2tx UID/WORKER_ID is 74c0067c-a7bb-488d-a9e2-e45ed87bca3d; podr5fb8 UID/WORKER_ID is e7cf5054-e315-4ded-9289-be3b42cd120b. Both imageIDs are sha256:a8adb4bd2b7eab5d49464367166730b0e1dad2f6cdf9c625a853e4248f50e914, matching the prepared worker configuration identity (distinct from manifest426149f9...). Per-pod Python HTTP checks returned API ready and found qwen3.8:27b in Ollama's model list. Worker IDs are distinct and match actual pod UIDs. These are user-reported successful per-pod private connectivity/identity checks; model-list availability does not establish loaded model, generation, task claims or committed round. Worker deployment checks passed; next is the separately recorded single-story real proposal/review checkpoint under #17. Full three-role/multi-node worker acceptance remains outstanding.


## 2026-12-03 17:41 UTC - Jayden - First live proposal/review round reported completed with SQL verification

Jayden supplied the evaluator installation/checksum confirmation and actual command/output from the deployed API pod. The single-story real-inference run df1b6144-32a1-4820-8d15-1e9a82b27f19 reports run_error null, outcomes completed1, integrity passed1, successful_rounds1 and sql_verified_cases1. Workload wall time35.464819754s; observed round latency35.378561523s; persisted server round duration35.329997s. Two initial task queue waits were recorded, 0.13249s and1.311021s. These are one-sample live timings, not a load/scalability or percentile estimate. The evaluator uses deployed backend source7def0f4, two declared cloud3 workers and qwen3.8:27b, with no fixture worker or fallback introduced.

User-reported result establishes a completed existing-v1 round with the requested SQL integrity checks passed. The extracted terminal summary is docs/evidence/2026-12-03/first-live-round-summary.json. The user also copied /tmp/first-real-round-20261203.json from the API pod to /home/jm989/first-real-round-20261203.json on cloud1 with private umask. Full-file retrieval/inspection for story, round, task/submission/lease/worker IDs and history counts remains pending; do not invent these values from the summary. A separate-client read and API/pod-restart persistence check remain outstanding for #17, as do final three-role/multi-node acceptance, live scaling and failure experiments. No API restart, extra round or automatic scaling was performed in this checkpoint. The same-operator test hold remains until explicit release.


## 2026-12-03 17:44 UTC - Jayden - Full first-live-round artifact inspected

Codex independently read the Mac copy of the operator-generated artifact, SHA256 fda2a9306c5192b575dd3bbb118c8f98befa4b878a0ed266188a1763aeab7804, now preserved byte-for-byte as docs/evidence/2026-12-03/first-live-round.json. It agrees with the terminal summary and exact reviewed runner source hash. Story d0254b6b-8b82-49ee-8d35-fe0ec5eab961, round722f24d6-b2ff-4979-a209-75fee87d3da5, finalversion1; SQL checks recorded history_rows2 (seed+accepted), round_commit_rows1, one proposal/review and two completed tasks with one attempt each. Proposal task4b23ffdc-6c7c-45cf-9e14-81e3848224a0 submitted by cloud3 UID74c0067c-a7bb-488d-a9e2-e45ed87bca3d; review task3eb1faa5-f307-47ca-a234-484c89abf2e0 submitted by distinct UIDe7cf5054-e315-4ded-9289-be3b42cd120b. Both match the operator-reported deployed pod identities. Five lifecycle events include one round_committed. Saved content SHA25652377fe17978d4b298d31b72265819fd20d3be5368efe9272485101f3108ec3b. Pre/post API readiness passed; no resource samples collected.

Artifact inspection establishes internal agreement/provenance and the evaluator's recorded SQL outcome; Codex did not independently query VMs or rerun generation. Model/source/worker-count context retains its declared-context flag, corroborated by earlier deployment/connectivity checkpoints. This supersedes full-artifact-inspection-pending. Separate-client read and restart-persistence check remain next; #17 is not closed yet.


## 2026-12-03 17:50 UTC - Jayden - Separate-client read matches accepted live story

Jayden supplied output from the independent coordinator-pod HTTP client: story d0254b6b-8b82-49ee-8d35-fe0ec5eab961, version1, separate_client_content_matches true. The command asserted accepted content SHA25652377fe17978d4b298d31b72265819fd20d3be5368efe9272485101f3108ec3b against the copied evaluator artifact. This is user-reported successful read through a new process in the coordinator pod, separate from the original API-pod evaluator. First-round evidence PR #49 is merged as7a71d9c22f90e75023538fe8cb8181dd37944bbf. Backend issue #15 closed after its remaining live claim criterion passed; #17 still needs restart persistence.

Next planned check extends the same named-operator hold for one story-api Deployment restart only, guarded by zero active rounds and zero pending/leased tasks. Recreate strategy implies a brief API interruption; worker exit/restart observations will be recorded rather than assumed absent. Database, coordinator, worker/scaler configuration and stored story remain outside the mutation scope. No restart or persistence result is claimed in this entry.


## 2026-12-03 17:52 UTC - Jayden - API restart passed idle guard; workers observed in Error

Jayden supplied idle guard output active_rounds0/active_tasks0, followed by deployment/story-api restarted and successful rollout. New API pod story-api-868d8c568-pn2x4 is1/1 Running oncloud1 at10.42.0.45; prior observed API pod was story-api-65b588775d-fxt9c. PostgreSQL remains same pod/IP with two historical restarts and coordinator remains1/1 Running/zero restarts. The immediate post-rollout listing shows both existing cloud3 worker pods0/1 Error with one restart each (13-14s earlier). This is an observed availability consequence coincident with the API interruption; previous-container logs and subsequent recovery remain to be checked before attributing cause. No successful post-restart story/history read or complete worker recovery is claimed yet. Same operator hold continues; do not close #17 or declare completion from API rollout alone.


## 2026-12-03 17:53 UTC - Jayden - Previous worker containers logged HTTP timeouts

Jayden supplied previous-container logs for both cloud3 workers, each showing ERROR <urlopen error timed out>. This confirms timeout errors for the containers that exited during the API-restart observation; logs do not identify the URL or establish current recovery. The source polling/entrypoint exits on uncaught transport failure and relies on Kubernetes restart. Current rollout status and post-restart story/history verification remain pending.


## 2026-12-03 17:54 UTC - Jayden - Both worker pods recovered automatically after API interruption

Jayden supplied successful story-worker-pilot rollout status and a current labelled listing: original cloud3 pods4t2tx/r5fb8 are each1/1 Running, restart count2, last restart2m55s earlier, same IPs10.42.2.7/10.42.2.8. This is user-reported automatic container recovery inside the same pods after the API restart, not new worker pods or fresh task/generation proof. The earlier previous-container logs record HTTP timeouts; preserve both the temporary unavailability and recovery instead of describing an uninterrupted worker service. Post-restart API/SQL checks of the accepted story/history remain pending.


## 2026-12-03 17:56 UTC - Jayden - Accepted story and history survived API replacement

Jayden supplied the final coordinator-pod API/SQL verification: story d0254b6b-8b82-49ee-8d35-fe0ec5eab961 version1, content_preserved true, api_database_match true, history_rows2, round_commit_rows1, survived_api_restart true. The executed check asserted the original accepted content hash, completed round/version and canonical row/facts agreement. This supersedes post-restart-read-pending: original live story persisted across the observed API-pod replacement, with no duplicate accepted passage/history. Preserved structured operator-reported evidence in docs/evidence/2026-12-03/first-live-round-api-restart.json, including the separate client, idle guard, worker timeout/errors and automatic recovery with two restarts each. No worker generation after recovery, database/node outage, uninterrupted availability, full three-role or live scaling claim is made.

The first-v1 cross-node round and specified API-restart persistence checks under #17 now have recorded evidence, subject to exact-head review/merge. Worker timeout/restart behavior remains visible under #12; the broader #18/#19/#20 evaluations and #16 final role/multi-node worker acceptance remain outstanding. Jayden's worker/first-round/restart operator hold is being explicitly released in #16/#17 following these completed checks; subsequent shared changes require their own named window. Existing v1 and proposed #43 remain separate.

The issue17 validation also asks both contributors to confirm which part each observed. Siji has recorded his image-import observation in issue16; Jayden supplied the deployment, real-round and restart results here. Keep that provenance explicit and obtain any remaining joint acknowledgment before final issue closure. Technical checks alone do not imply Siji personally observed the live round.

Jayden's release is now posted explicitly in issue16 https://github.com/jm989/co3219-coursework/issues/16#issuecomment-7387371092 and issue17 (see their latest comments); the shared hold is released. Issue17 is in review for remaining contributor acknowledgment rather than further technical execution. Subsequent shared changes require a new named operator window.

## 2026-12-03 18:29 UTC - Siji - Persistent Story Workshop adapter verified locally

- Scope: [Issue #14](https://github.com/jm989/co3219-coursework/issues/14), branch `siji/persistent-ui-14`. Added an opt-in Workshop entry point that serves the existing interface and proxies only story creation, story reads and round submission/listing to the configured private v1 API. Browser state displays committed version/text and persisted round activity. An uncertain round POST retains its prompt and idempotency key across reloads of the submitting tab. The demo entry point still starts with its original process-local backend.
- Validation: On macOS with Python 3.14, `python -B -m pytest -q` from `prototypes/story-workshop` passed 20 tests with Playwright and headless Brave enabled. The browser test used fixed API replies and three isolated sessions. It verified version/text agreement, exact-key replay after an accepted POST lost its response, rejected activity without a version change, plain-text rendering and recovery of the view after a simulated API outage. Proxy tests verified v1 forwarding and no forwarding of credentials or worker task routes. Existing dependency deprecation warnings were present.
- Limits: This is local browser and HTTP evidence against fixed responses. Live deployed browser sessions, a GUI-driven real inference round and reload across a real API replacement remain to be verified in a named operator window. No shared Kubernetes, inference or database changes were made by this checkpoint.


## 2026-12-03 19:00 UTC - Jayden - Persistent UI PR 52 independently reviewed, tested and merged

Confirmed Siji published PR #52 on siji/persistent-ui-14; this supersedes the prior no-visible-UI-PR observation. Reviewed exact source head344866126bf6d8d69d1296fe54b19f5d3c0b9d40 and merged at2026-12-03T18:59:52Z asdb60b72451571fc21464bff77f309154487b2f9b under standing authorization. A GPT-6.1 Terra code reviewer found no actionable issue in the opt-in persistent proxy, approved-v1 paths/shapes, configured private origin, per-tab prompt/key recovery, errors and safe text rendering. Separate GPT-6.1 Terra tester independently passed20 tests from prototypes/story-workshop using Python3.14 and WORKSHOP_BROWSER_EXECUTABLE=/Applications/Google Chrome.app/Contents/MacOS/Google Chrome; Brave was unavailable. The suite includes actual Playwright browser sessions against fixed v1 replies. It genuinely tests lost acceptance response/reload/same-key+prompt/single round, multiple sessions, fresh-client state, literal markup, rejection and simulated outage; busy409 is covered at proxy TestClient level. Existing dependencies produced34 deprecation warnings; whitespace check passed. No unchanged backend suite rerun.

Siji's UI implementation is now on main. Live multi-client observation against the deployed persistent API, prompt-driven generation through this UI and browser behaviour across API restart remain unverified, so #14 stays open. Existing localhost8080 prototype process was not replaced or reconfigured. The persistent entrypoint can be run separately on8081 with a reachable private API origin after the connection path is established; a future real browser workload/restart needs its own named window. No shared cluster mutation or inference occurred during review/tests.

The preceding first-round issue #17 is now closed after Siji's explicit observation-scope acknowledgment in comment7387523589, in addition to the reviewed PR49/50 evidence. His direct observation was cloud3 import; Jayden observed deployment, real round and restart. Full three-role/refinement and broader evaluation remain outstanding.


## 2026-12-03 19:14 UTC - Jayden - Persistent UI live requests include accepted and rejected rounds

Jayden reports three browser submissions through the persistent UI. Codex independently fetched story and rounds via the live localhost8081 proxy: rounds e979de5a-7cae-4128-bdc1-60018053dfbf and a24ab347-529e-4ca3-9d60-782f002a7418 completed, advancing the existing story fromversion1 to2 to3. Roundfe9be741-062b-4e16-afa2-44e89679cb2b atbaseversion3 was rejected with a recorded review decision reject, null committed version, round_rejected event and no round_committed event. Canonical story currentlyversion3, hash524bc87eabccc90de4823e62950630a3aa3469aec9f268b5a79afa25419ad3c1. Preserved metadata only in live-ui-round-observation.json; no prompt or passage text copied. This is real API observation plus user-reported browser use; no specific review rationale is inferred from the generic API error.

The persistent UI connection is now live for this single-client path, superseding the earlier backend-connection-pending checkpoint. Current v1 rejects a failed review without automatic refinement. #14 still requires actual multiple/fresh browser sessions and UI observation across API recovery; #20 still requires broader narrative/multi-user/full-role evaluation. No new test workload, model call or shared configuration mutation was initiated by this read-only inspection.


## 2026-12-03 19:21 UTC - Jayden - Three fresh live browser sessions agree with API

Independent GPT-6.1 Terra test agent used three fresh browser sessions on persistent8081 around19:20UTC, including a reload of one session. Each showed the persistent marker, version4 and displayed text hash71145a510f14299950a4bcec9bd12536f7825322e792b99885fa0ec91b0fa0f9; all five round cards included committed/rejected activity. Subsequent direct read-only API GET through18000 returned same version/hash. Version advanced from earlier3 before first browser observation; no cause is inferred. Agent submitted no requests, invoked no model and changed no shared service; sessionsclosedafterchecks. Saved metadata in live-ui-round-observation.json. This verifies live fresh-client/reload agreement, not controlled concurrent submissions or browser observation during API restart.


## 2026-12-03 19:26 UTC - Jayden - Rejection rationale retained as evaluation trade-off; exact v2 fixture proposal merged

Jayden supplied the persisted model rationale for review545c2aa3-3405-4150-aecd-53724625963f: it objected to introducing Kwaku without prior establishment. Jayden considers the rejection reasonable and wants this evaluated as a limitation/trade-off. Record actual continuity-versus-flexibility behavior without declaring a defect or changing prompts; the full candidate was not independently assessed. The first possible over-restriction interpretation is only a hypothesis, not proof the decision was wrong. Updated #20 accordingly. No raw prompt/passage or full personal-name rationale is stored in this metadata log.

In parallel, exact proposed v2 payloads/protocol in PR #54 merged at2026-12-03T19:25:36Z asd12a56c23e3b6d2152a41f1f94bbaaedb7445be5. Independent GPT-6.1 Terra tester and reviewer cleared corrected source0716ed29660095316224b7e51fc9dd24cbb3214f. Tester found the original prompt absent from stage claims; author added immutable original prompt to all seven examples and both agents rechecked. JSON parsing and stage/UUID/lease/lineage/reviewer consistency, v1/v2 exclusion, durable one-shot generation-start/replay, valid final lease/deadline and exact saved receipt semantics were reviewed; no runtime/cluster/model work performed. Sourcefiles docs/contracts/three-role-v2-proposed.json and docs/proposals/three-role-v2-wire.md are explicitly PROPOSED pending Siji's exact agreement under #43. Workflow approval in principle is not exact protocol approval; #51/#13 runtime changes remain gated.


## 2026-12-03 19:40 UTC - Jayden - Live concurrent browser submissions and fresh-client agreement passed

Under the recorded #14 test window, GPT-6.1 Terra test agent created one isolated UI test story b6647d44-56ad-4c7e-931c-4ceb4d203ed4 once. Test title contains an inaccurate19:45 label; use persisted server round times as authoritative. Two independent browser sessions each deliberately submitted once near-concurrently: A showed accepted round2389098a-10d7-4341-ad52-50ac12f3f8db, B showed story busy. Resource timing records202 and409 respectively (methods/key values were not directly captured; intentional clicks and messages identify submission context). After first terminal completion, B made exactly one new distinct request, accepted asf43fcd2d-5717-4458-8796-ba2be012631a. Both rounds completed with one review and one commit event each; server created_at19:37:01.232948 and19:39:15.661044 UTC. No ambiguous creation retry, hidden fixture, existing-user-story change or shared configuration mutation was made by the agent.

At19:39:46UTC all three independent browsers, with reload observations, displayed version2, hashce55bae83f9ce396e980115dbfb36fffb3d00017df591e4152daddad1b74a820 and two committed rounds/review activity, matching API. Parent independently read current service via18000 and proxy round list via8081, confirming version/hash, exact two round IDs and one commit event per round. Sanitized agent metadata is docs/evidence/2026-12-03/live-ui-concurrent-sessions.json. No SQL query or independent model-identity check was performed in this test; request keys remain covered by earlier fixtures, not claimed captured live. Browser sessions were closed after test.

Together with earlier live accepted/rejected activity, three fresh observers/reload and reviewed source/fixture tests, these cover live UI submission/busy handling and state agreement. Earlier #17 API-replacement persistence plus subsequent UI reads of retained original story/activity support the retention criterion cumulatively; no browser was held open across that actual API replacement. Preserve that boundary rather than claiming a new UI outage test. Final #14 acceptance is subject to evidence review/merge; #20 full narrative/three-role evaluation remains separate. The UI-only test operator hold is being explicitly released; any later shared operation requires a new named window.

The completed UI test window release is explicitly posted at https://github.com/jm989/co3219-coursework/issues/14#issuecomment-7390116009. No shared operator hold remains from this test.


## 2026-12-03 20:05 UTC - Jayden - Siji's exact contract findings corrected in proposed v2 fixtures

Siji's #43 comment7390378398 requested two explicit semantics before runtime implementation: worker start intent persisted before network dispatch across same-identity container restart, including undelivered/rolled-back start; and coordinator deadline outcome after commit locks even when approval was saved earlier. GPT-6.1 Terra implementation/test/review agents corrected the proposed fixture/protocol. PR #57 merged at2026-12-03T20:04:43Z as9de52eaa3fd5c98ed1bacd8ebd01a89e3a282ea4 after both independent checks cleared exact566e5c5968974b79bfb461d6701e357f5834f17e. Reviewer/tester found an initial deadline fixture reused a lease expiring before its claimed approval; corrected to a distinct valid second lease/receipt before clearance. JSON/fixture consistency and whitespace checks passed; no runtime tests or shared operations performed.

The corrected proposal requires atomic durable intent keyed(worker/task/lease) before firstPOST; failure or uncertain persistence prevents start. Same-identity restart replays a saved result or otherwise makes no start/model call on that lease and waits for expiry, including when the first request never committed. Future v2 needs writable state surviving container restart; an appropriate per-pod volume meets that minimum but does not establish pod/node/disk durability. Pilot v1 remains untouched. Coordinator reads fresh clock_timestamp after both commit locks, with that check as the deadline decision instant; at/after deadline yields round_expired and zero append/history despite predeadline approval, while exact saved receipt replay remains200. Common round/lease cutoff prioritizesround_expired. This does not claim the physical transaction COMMIT cannot cross the deadline after an earlier successful decision check.

Linked corrected exact fixtures and Jayden-side acceptance of the requested semantics back to #43 for Siji's exact sign-off. Until that response, protocol remains PROPOSED and #51 coordinator/#13 worker runtime changes remain gated. This supersedes the previous uncorrected PR54 fixture clearance; it does not rewrite deployed v1 behavior.


## 2026-12-03 20:22 UTC - Jayden - Exact v2 agreement verified; parallel implementation started

Verified Siji's explicit approval of exact566e5c5968974b79bfb461d6701e357f5834f17e/9de52ea and closure of #43 in comment7390824019 at20:10:11UTC. Together with Jayden's exact-revision agreement comment7390682885, the protocol gate is met. Preserved pinned fixture files unchanged and recorded approval/hashes in docs/contracts/three-role-v2-approval.md to avoid confusing historical PROPOSED labels with current approval status.

Started independent #51 backend work with GPT-6.1 Terra implementation/test/review agents: one author owns coupled forward migration, API and coordinator; tester owns new isolated-PostgreSQL/HTTP/fixture tests; reviewer audits invariants independently. Siji may implement #13 worker against the same approved contract in parallel. Current deployed v1 remains untouched; no new model, shared migration or cluster operation follows from this start. Implementation and test results will be recorded when actually observed.


## 2026-12-03 20:30 UTC - Jayden - Local v2 backend implemented and tested; final contract clarification pending

PR #59 implements #51 on jayden/coordinator-v2-51. GPT-6.1 Terra implementation/test/review agents produced forward migration005, opt-in round creation, versioned claims, one-shot generation starts, durable stage results/audit, three role contributions, synthesis, independent review and at most one revision/re-review, then a single conditional canonical append. V1 remains the default; historical request/receipt behaviour is preserved. Shared worker identities use the existing cross-version lease index and advisory locking. Runtime role receives SELECT/INSERT only on new append-only audit/results/start tables.

Observed local validation reported by implementation/testing agents: 150 API/export tests passed at reviewed runtime4535e94 (subsequent changes were test/docs only); 15 independent fixed-worker v2 tests passed, including 5/7-stage paths, second rejection, concurrent claims/commits, one-shot starts, exact saved receipt replay, stale state and a coordinator actually blocked until after the round deadline. A separate disposable pre-005 database test passed after seeding committed v1 history/receipt and an active lease, applying005 twice, bootstrapping grants and verifying old receipt replay over real HTTP plus new default-v1 creation. Local migration/security/backup checks and28 existing worker tests passed. Environment: Python3.14 and PostgreSQL17, private disposable Unix socket databases and local HTTP processes. Tests use fixed worker results; no model was invoked.

Independent review of exact0e28a8dbf09ed47516a1b89ad90e51e5e79e9420 found no additional actionable code issue, with one jointly clarified contract boundary still pending: repeated already-consumed generation-start after lease expiry currently returns409lease_expired; after round deadline409round_expired; while valid409generation_already_started. All deny another grant. Approved wording unambiguously specifies denial but does not unequivocally settle error precedence after expiry. Jayden requested exact clarification from Siji via the user; keep #51 open and do not claim unqualified exact contract acceptance until recorded.

Review identified that the existing scaler ignores v2 tasks. Updated scaler blocks all writes when v2 schema exists, including with no active v2 round; local scaler tests verify no Kubernetes PATCH. An older running scaler cannot use that guard. Backend/scaler runbooks require stopping every old scaler before migration005 and leaving scaling disabled, then upgrading BOTH API and coordinator before any v2 round. V2-compatible scaling remains separate work under #19.

Source validation is independent of deployment. Current shared K3s, PostgreSQL schema, API/coordinator/worker images and real model remain untouched by this work. Worker #13 remains Siji-owned; final shared migration, coordinated rollout, integrated worker tests and real three-role evidence remain pending. PR59 is pending final response-precedence agreement/review and merge; this entry does not establish deployed v2 behaviour.


## 2026-12-03 20:31 UTC - Jayden - Siji confirms generation-start expiry precedence

Jayden relayed Siji's explicit agreement in the Codex response: "Siji agrees to this precedence" for consumed-start repeats: valid lease409generation_already_started, expired lease409lease_expired, elapsed round409round_expired; every case denies another grant. This resolves the preceding pending contract boundary. Recorded the clarification in docs/contracts/three-role-v2-approval.md without rewriting pinned fixture bytes. Added narrow local regression cases for the two expiry denials, exactly one saved start and unchanged canonical content. Final exact-head review/tests and merged PR evidence follow; no shared deployment is implied.


## 2026-12-03 20:34 UTC - Jayden - Final integrated v2 and historical-upgrade tests passed

At exact43a139c2b0bc9f3437cdeef68712950a7015fc92, parent ran `/Users/jayden/Repos/co3219-worktrees/test-coordinator-v2-51/.venv/bin/python -m pytest -q tests/api/test_v2_integration.py tests/api/test_v2_upgrade.py` from the backend implementation worktree:18 passed in172.22seconds. These are17 fixed-worker v2 API/coordinator cases plus one historical upgrade case, overlapping the earlier150-test full API/export run. This final run includes the agreed consumed-start expiry denials. Prior28 worker tests and local SQL migration/security/backup results remain separate. GPT-6.1 Terra independent reviewer inspected exact43a139c, found no actionable issue and confirmed the clarified agreement; final review confirmation is recorded on PR59 before merge.

Backend #51 source acceptance is ready for merge; this log update is documentation-only. #13 worker adaptation, compatible scaling/evaluation and coordinated live migration/rollout remain outside this local result. No shared operator window is active from these tests.


## 2026-12-03 21:06 GMT - Siji - Three-role v2 polling worker verified locally

Issue #13 on `siji/worker-v2-13` adapts the polling worker to the approved #43 fixtures and the coordinator merged in PR #59. V2 is opt-in. The worker uses the existing role handlers for plot, character/dialogue and continuity contributions, synthesis, independent review and one feedback-based revision. The coordinator owns scheduling, revision bounds and canonical commits. The pinned fixtures retain the hashes in the approval record.

The v2 worker persists its effective identity, claim provenance and generation intent in an exclusively owned writable directory. It calls the model once only after a matching start grant. It saves each result and submission ID before sending and replays byte-identical JSON after a process restart. Unknown grant outcomes, corrupt or missing initialized state and incomplete receipts do not permit another model call on the same lease. A replacement pod needs a separate state directory and identity. Local verification covers process restart and same-volume recovery. The state volume's survival after pod, node or disk loss has not been verified.

On Siji's ARM64 Mac with Python 3.14.3, `python3 -B -W error::ResourceWarning -m unittest discover -s worker -v` passed 41 tests at `f44a126`: 28 existing tests and 13 independently written v2 mock HTTP cases. They cover all pinned stages, lineage, ambiguous claims and starts, bad or missing state, contention over one directory, malformed output or receipts and exact saved-result replay. A separate `python3 -B -m worker` subprocess smoke against loopback API and Ollama fixtures dropped the first result acknowledgement and restarted the process. It saw one generation start, one model request and exact result replay before polling. The smoke also passed with only the runtime files named in the Dockerfile COPY staged on macOS.

With an isolated PostgreSQL 17.12, real loopback API and coordinator, and fixed model responses, `python -m pytest -q -p no:cacheprovider tests/api/test_v2_polling_worker.py` passed 3 tests at `f44a126`. Reject/revise/approve committed exactly one version under competing coordinator ticks, with the rejected draft excluded. A second rejection committed no version. An exact saved receipt replayed after a lost acknowledgement and both expiry boundaries, without another model call. The existing backend suite (`python -m pytest -q -p no:cacheprovider tests/api --ignore=tests/api/test_v2_polling_worker.py`) passed 148 tests in the same isolated environment while the worker branch was in progress. The unchanged prototype baseline from `prototypes/story-workshop` was 19 passed and one browser test skipped.

The image manifest now includes the v2 module. No ARM64 container was built or run in this checkpoint. No real model, image import, shared K3s apply, migration or scaling change was made. #16 and #20 retain live rollout and evaluation; coordinate a named operator, stop old scalers and upgrade both API and coordinator before any shared v2 submissions.


## 2026-12-03 21:14 GMT - Siji - ARM64 v2 worker image and rollout preparation

Prepared the local portion of #16 on `siji/worker-rollout-v2-16` from merged worker source `6c98fa33228e5c80dd7111755b1be9b2e7ce7577`. The renderer creates one Deployment per role with a read-only root, pod UID-derived identity and a writable per-pod emptyDir for restart recovery. The reference render places plot and continuity on cloud3 and character/dialogue on cloud1, subject to the named operator's actual capacity and readiness checks. Existing v1 pilot manifests remain available.

On Siji's Mac, a disposable ARM64 Ubuntu 24.04 Lima VM built the existing worker Dockerfile using `nerdctl build --platform linux/arm64 -t docker.io/library/co3219-story-worker-v2:git-6c98fa3 worker`. BuildKit reported manifest `sha256:8f31549e21a4ec2fd071e8b4d0c802dc278317a49d2b2398a8474990a534a69c` and config `sha256:b2b403129ea306622dd484eeca3acc3b8cd86028fae31e06692ac04e8a04ed75`. Both smoke processes ran inside Linux ARM64 containers as UID 10001 with read-only root, all capabilities dropped and loopback mock services. V1 claimed and recorded a proposal. V2 sent one generation-start and one model request, then replayed byte-identical results before claiming after a worker process restart with the same directory. This exercised process restart inside the test container.

The saved `co3219-story-worker-v2-6c98fa3.tar` re-imported into a separate local containerd namespace with the same tag and configuration. The Mac-side archive verified against SHA-256 `e9046b8978631d78cdcac8c127164fb509c37afab18b708d9a4f78ce80efb1b6`. `python -B -m unittest discover -s tests -p test_v2_worker_rollout.py -v` passed both independent renderer tests. All three rendered Deployments passed offline Kubernetes v1.34 Deployment schema validation. Neither that validation nor the test container establishes real pod scheduling, kubelet volume permissions or a server-side dry-run.

The archive and example render are local artifacts. Live acceptance remains open: reconcile #12, coordinate one named operator, stop old scalers before migration 005 and confirm Jayden's API and coordinator upgrades. Import and verify the image on each selected node within the window, verify real placement and cloud3 generation, and run the separately agreed replacement/obsolete-lease check. This checkpoint made no shared K3s, database or live-model change.

## 2026-12-03 21:19 UTC - Jayden - ARM64 v2 backend built and checked locally

Prepared cloud1 backend independently while Siji owns #16 worker image/manifests. Built clean reviewed main6c98fa33228e5c80dd7111755b1be9b2e7ce7577 with the pinned Python3.14 base in docs/backend-v2-rollout.md, locked binary dependencies and explicit colima-co3219-build context. Image tagco3219-story-api:git-6c98fa33228e5c80dd7111755b1be9b2e7ce7577, observed image/manifestsha256:614e512311d490bb7fb1d47aab2d85cd9b6c8947befba54757e895009eb99ea9, archive configsha256:2f91af84738b980963794d37e60f8c64440a27fcab0fb6a271b7e7e4cce3c40e, linux/arm64, configured and observed UID10001. Archived outside Git at /Users/jayden/Repos/co3219-build-artifacts/6c98fa33228e5c80dd7111755b1be9b2e7ce7577/co3219-story-api.tar, SHA256dc6ae2208f8b719cc9e30e75e9fd39a7a557816b7a01d432ce48a02ed57aa09e,54065152bytes. Source build occurred before adding validation tooling/log changes; the tag remains pinned to that source.

New scripts/check_backend_image.py ran against disposable local PostgreSQL17/API/coordinator ARM64 containers. The real migration entrypoint upgraded001–004 to005 and replayed all five/role bootstrap twice, preserving a pre-upgrade sentinel. Health/readiness passed and runtime connected as story_app. API/coordinator ran with read-only roots, /tmp tmpfs, ALL capabilities dropped and no-new-privileges; PostgreSQL had no published port and API bound only Mac loopback. Seven fixed protocol stages produced reject/revise/approve with version1/one history append; a separate second-rejection path retained seed content/version0 with no append. Duplicate generation-start was denied and exact result replay returned the same receipt. This is backend container evidence with fixed protocol submissions, not a worker-container or real-model test. Reviewer-requested improvements added rejection-content equality and renamed the report's checkout provenance field; the final harness rerun passed.

Sanitised build, final runtime and rendered-checksum evidence is docs/evidence/2026-12-03/backend-v2-*.json. Matching manifests were rendered outside Git with a uniquely named story-api-migrate-v2-6c98fa3 Job (only metadata.name differs), preserving the prior completed Job's evidence. No server dry-run has occurred. Listed temporary Docker resources after the final run: none remained. Temporary credentials were removed; builder stopped after archive export.

Deployment preparation is docs/backend-v2-rollout.md: named operator, drained work/paused submissions, old scaler stopped, fresh verified backup, migration005, BOTH backend components upgraded before v2, then worker/UI activation and real acceptance. Identified current UI only sends{prompt} and defaults to v1; tracked Siji-owned explicit opt-in and safe exact retries in #62 and linked to #16. No shared image import, migration, rollout, live database/model access or deployment window occurred. #16/#18/#19/#20 live/final criteria remain outstanding.


## 2026-12-03 21:28 UTC - Jayden - User-reported idle v2 upgrade preflight

Jayden supplied cloud1 terminal results: all three nodes Ready, API/coordinator1/1 on existing7def0f4 v1 image, pilot2/2 on existing630e875 image, PostgreSQL1/1. SQL reports active pending/running rounds0 and pending/leased tasks0. These are user-reported read-only checks, not agent-authenticated cluster observations or a v2 rollout. Current cloud3 pilot pods are pqx2r and qsxbv, both1/1 Running with13 and10 restarts respectively (latest36minutes before supplied observation); cause was not inspected. Preserve these current counts rather than inferring uninterrupted availability or attributing them to an unverified event.

Prepared local backend archive path/size rechecked:6c98fa3 artefact,54065152bytes. Named operator-window agreement is still awaiting explicit confirmation in available evidence. Next safe step is copying the nonsecret image/render files to a separate cloud1 directory and checking hashes; shared image import, workload changes and migration remain gated. This branch entry is pending until the deployment checkpoint is reviewed and merged.

## 2026-12-03 21:28 UTC - Jayden - Backend sole-operator window confirmed

Latest #16 comment by Siji explicitly confirms Jayden as sole shared operator from21:26GMT until Jayden releases it. Scope: reviewed PR63 backend upgrade, old scaler stopped, drain, fresh verified backup, image import, migration005 and both API/coordinator rollout/verification. Siji pauses shared K3s, worker imports/rollout and model tests; local UI62 code/tests may continue. This supersedes the pending-window statement in the preceding preflight entry. Jayden's acceptance/start is posted in #16. Shared actions below remain user-executed and require observed results before being recorded as completed.

## 2026-12-03 21:30 UTC - Jayden - User-reported v1 workload pause

During the confirmed sole-operator window Jayden reported active rounds/tasks0, created a timestamped private checkpoint directory and redirected existing Deployment YAML there. The initial pasted scale command contained a bracketed-paste control sequence and failed with shell syntax errors. The corrected command returned successful scaling for story-api, story-coordinator and story-worker-pilot. Subsequent output shows all three0/0 with no updated/available replicas; API/worker pods absent, coordinator still Terminating at the captured instant. PostgreSQL remained1/1 Running and the historical migration pod Completed. The optional story-worker-scaler lookup returned no name/output, so no scaler scale was reported. No cause is inferred for the shell paste sequence.

This is user-reported pause/config-checkpoint evidence, not a fresh backup or completed migration. Wait for remaining coordinator termination, then create and verify a new private pre-v2 backup; PostgreSQL/data/PVC/Secrets remain preserved. Old image references are unchanged. Operator window remains held by Jayden.

## 2026-12-03 21:31 GMT - Siji - Persistent UI v2 opt-in verified locally

Issue #62 adds the persistent UI setting `STORY_WORKFLOW=three-role-v2` on `siji/persistent-ui-v2-62`. The default v1 request still contains only the prompt. The browser saves the payload and idempotency key together in session storage before submitting. An uncertain response can be retried after reload or a mode change with the same body and key. Older saved prompt/key records are interpreted as v1; malformed saved state and storage-removal errors block a fresh request until recovery. The existing proxy and approved fixture files are unchanged.

Verified on Siji's ARM64 Mac, Python 3.14.3 and Playwright Chromium. From `prototypes/story-workshop`, `python -m pytest -q --disable-warnings -p no:cacheprovider` passed 29 tests, including nine independent browser/config cases using fixed upstream replies. A reload receiving HTML with the opposite mode in either direction preserved the original bytes and key. The cases also cover legacy v1 retry in v2 mode, invalid configuration, busy handling and unreadable or uncleared saved state. The pre-change suite passed 20 tests.

From the repository root, with `POSTGRES_BIN` pointing to local PostgreSQL 17.12, `python -m pytest -q --disable-warnings -p no:cacheprovider tests/api/test_v2_ui_round.py` passed one browser test. Chromium used the persistent proxy and actual loopback API to create the story and round; PostgreSQL recorded exactly one `three-role-v2` round for that story. This confirms creation, without running model inference or round processing.

Jayden acknowledged the sole-operator cloud1 upgrade window in #16. Siji's work above was local source and tests. The shared UI should opt in only in a coordinated window after the API and coordinator upgrades are verified and v2 worker capacity is ready. Deployment and live narrative acceptance remain #16 and #20.

## 2026-12-03 21:34 UTC - Jayden - Fresh private backup copied and restore rehearsed

User reported fresh cloud1 backup /home/jm989/co3219-private-backups/storytelling-pre-v2-20261203-213107.dump with mode600 and51K listing, then Mac copy and both SHA256 values. Independently inspected Mac file:51290bytes, mode600; computed SHA256ebc465f2b9862b297141b3efcbafc2d106050d8907997bd48e225b6e89e6c165 matches the user-reported cloud1 source. Backup remains private outside Git.

Restored with PostgreSQL17.12 using --exit-on-error --single-transaction --no-owner --no-privileges into a separate database on a disposable Unix-socket-only cluster, with no TCP listener. Restored counts:4 migration records,3 stories,9 history rows,7 rounds,14 submissions,7 proposals,7 reviews,1 persistence sentinel; active rounds/tasks0. Each canonical story version/content/facts matched its history row. Applied migration005, runtime bootstrap grants and replayed005 against that restored snapshot; migration count5 and all restored canonical story rows remained exactly unchanged. Ownership/ACLs were intentionally excluded from restore; local bootstrap verified grants afterward, not original production credentials.

Sanitised evidence: docs/evidence/2026-12-03/pre-v2-backup-restore.json. Disposable server stopped and temporary restored data removed; original private backup retained. This is a restore/upgrade rehearsal of the copied backup, not a restore or migration of shared PostgreSQL. Next: transfer/checksum backend archive/rendered files, then import and server validation within Jayden's existing operator window.

## 2026-12-03 21:35 UTC - Jayden - Backend archive transfer checksum matches

Jayden supplied cloud1 sha256sum for /home/jm989/co3219-backend-6c98fa3/co3219-story-api.tar:dc6ae2208f8b719cc9e30e75e9fd39a7a557816b7a01d432ce48a02ed57aa09e. This matches the locally prepared/reviewed archive checksum from PR63. This is user-reported receiver-side archive integrity evidence; rendered file checksums, K3s image import/identity, server dry-run and migration/rollout remain pending. Jayden's confirmed backend operator window remains active.

## 2026-12-03 21:36 UTC - Jayden - Reported v2 image imported on cloud1

Jayden supplied successful checksum verification for all four rendered files: migration-configmaps.yaml, migration-job-v2.yaml, historical migration-job.yaml and runtime.yaml. Import into K3s containerd namespace k8s.io succeeded. Subsequent image listing confirms exact docker.io/library/co3219-story-api:git-6c98fa33228e5c80dd7111755b1be9b2e7ce7577, manifestsha256:614e512311d490bb7fb1d47aab2d85cd9b6c8947befba54757e895009eb99ea9,51.5MiB,linux/arm64,CRI-managed. Digest/tag/platform match reviewed PR63 local evidence. This is user-reported image-store evidence; it does not establish a running backend or applied migration. Next: existing Secret metadata and server dry-run of ConfigMaps, uniquely named v2 migration Job and runtime manifest. Historical migration-job.yaml is intentionally not selected.

## 2026-12-03 21:38 GMT - Siji - Local v2 collaboration rehearsal and rollout handoff

While Jayden held the shared cloud1 upgrade window, prepared the #20 narrative evaluation scenarios and refreshed the #21 evidence index and demonstration checklist on `siji/narrative-preparation-20`. For #16, rechecked the existing ARM64 archive checksum and rendered the candidate cloud2/cloud3 layout from the merged renderer: character/dialogue on cloud2 and plot and continuity on cloud3. The three resources passed the offline Kubernetes v1.34 Deployment schema check. The separately saved candidate manifest SHA-256 is `59360b1047fa1d215e888508c880e02a8736421e1ad42a7c655ddd80afe213fe`. Actual nodes, capacity and placement still require verification with the rollout operator.

On Siji's ARM64 Mac, Python 3.14.3, Playwright Chromium and disposable PostgreSQL 17.12, `python -m pytest -q --disable-warnings -p no:cacheprovider tests/api/test_v2_ui_collaboration.py tests/api/test_v2_ui_round.py tests/api/test_v2_polling_worker.py` passed five tests. The new connected rehearsal used two independent browsers through the real local proxy and API. One submission received 202, then another received 409 story_busy while the first round was active. The actual coordinator and three polling-worker identities used fixed replies to reject, revise and approve. PostgreSQL recorded one version row for the round; both original browsers and a new third browser displayed the same canonical version 1 and revised text as the API, with the rejected draft excluded.

Browser submissions overlapped the active round; the two clicks were sequential. This is local fixed-response protocol evidence. Real model decisions, actual simultaneous submissions, cloud3 participation, deployed worker replacement, timing and the recorded demonstration remain for their shared checkpoints. The active operator's window was respected, and this work made no shared cluster or model changes.

## 2026-12-03 21:40 UTC - Jayden - UI62 merged; batched backend migration next

Verified #62 closed and PR64 merged as156e8fc086a2bf4278cbbc4aea7312137526104a. Siji records29 prototype tests plus one additional Chromium/local API/PostgreSQL case and independent final-head review. This is source/local acceptance; the running UI has not been opted into v2 by Jayden. Merged current main into the active rollout log branch, preserving both Siji's UI entry and all pending user-reported/backend verification checkpoints. Backend image remains pinned to reviewed6c98fa3; UI-only changes do not require rebuilding its story_api-only image.

Following the user's time concern, remaining guidance is grouped into migration+data verification and backend rollout+readiness batches, each stopping on failed commands. Existing confirmed operator scope/backup/import checks remain valid; no repeated request for permission or new shared mutation is implied by preparation.

## 2026-12-03 21:41 UTC - Jayden - User-reported migration005 completed with unchanged canonical data

Jayden ran the batched migration during the confirmed backend operator window. Existing postgres-credentials and story-api-database Secret metadata each showed one key. Server dry-run accepted both migration ConfigMaps, unique story-api-migrate-v2-6c98fa3 Job and runtime resources. Applied migration ConfigMaps and unique Job; wait reported Complete and final log showed successful story_app login. Verified5 migration records,3 stories and9 history rows. The batch's before/after MD5 fingerprint over ordered complete story/history rows matched, producing MIGRATION VERIFIED: story and history data unchanged. These are user-supplied terminal results, not direct agent cluster access.

This establishes the shared migration checkpoint and retained canonical data. Runtime.yaml was dry-run only; API/coordinator/pilot remain paused from the preceding checkpoint. Next: apply reviewed runtime image to BOTH backend Deployments, verify readiness/private Service, restricted user, expected config identity and canonical/history agreement before handing over. Worker rollout, v2 UI activation and model tests remain outside the current backend checkpoint.

## 2026-12-03 21:43 UTC - Jayden - Backend rollouts and Service ready; verification query corrected

User supplied runtime apply output: config unchanged, API/coordinator configured, Service unchanged; both Deployment rollouts succeeded and coordinator-side private Service /ready returned ready. The verification batch then failed because the parent-authored check queried storytelling.schema_migrations through story_app. That role is intentionally denied metadata-table access by the reviewed bootstrap. This was an incorrect verification query; retain the established restricted grants. The batched set-e stopped before data comparison and running image identity output, so those results remain pending.

Corrected verification reads migration count via the existing postgres admin connection in postgres-0, then checks canonical data/history and HTTP readback through story_app. No permission grant, application patch, migration replay or repeat rollout is needed for this check. Operator window remains held pending completed verification and explicit handover.

## 2026-12-03 21:45 UTC - Jayden - Reported v2 backend rollout verified; worker handover ready

Corrected user-run verification passed: admin metadata query returned5 migrations; runtime connection reported story_app,3 stories,9 history rows and API/SQL content/version/facts agreement for all three stories. Both new pods run on cloud1 with exact reviewed tag6c98fa33228e5c80dd7111755b1be9b2e7ce7577 and runtime image IDsha256:2f91af84738b980963794d37e60f8c64440a27fcab0fb6a271b7e7e4cce3c40e, matching the archive configuration digest. API and coordinator are each1/1 ready/up-to-date/available; old story-worker-pilot remains0/0. Earlier coordinator-to-Service /ready succeeded. No new grants or repeat rollout were needed after correcting the verification query.

Sanitised checkpoint: docs/evidence/2026-12-03/live-v2-backend-upgrade.json, explicitly user-reported terminal evidence. Together with the verified private backup/restore rehearsal, checksum/import, server validation, completed005 Job and unchanged canonical/history fingerprint, this completes Jayden's scoped cloud1 backend upgrade. Shared worker image distribution, actual multi-node role placement, writable pod-state permissions, real v2 round/replacement and UI opt-in remain next-window work under #16/#20. UI62 is merged source/local acceptance, not activated shared UI evidence. Old scaler stays stopped.

Jayden is explicitly releasing the backend window in #16 with these observed limits. Siji may reserve the next named worker rollout window; no two operators act concurrently. The local running UI should remain idle until its v2 configuration and worker fleet are ready. Deployment-log branch evidence remains pending until independent review and merge; shared backend readiness is established by the user outputs, not by a source-only claim.


## 2026-12-03 21:52 GMT - Siji - Worker rollout transfer staged; operator access pending

After Jayden's explicit release and reviewed backend evidence in PR #66, Siji opened the sole-operator window in [#16](https://github.com/jm989/co3219-coursework/issues/16#issuecomment-7393379365). On Siji's Mac, the worker ARM64 archive and the candidate cloud2/cloud3 manifest passed their recorded checksum checks. Tailscale reached cloud1 and cloud2 over relay. `tailscale file cp` returned successfully for the archive and checksum addressed to cloud3. This verifies sender-side staging only; no receiver-side file verification or image import was observed.

Cloud3 rejected non-interactive SSH authentication. Cloud1 SSH stopped before login because the trusted host key is absent on this Mac. Cloud2 was reachable on Tailscale but was absent from this account's Taildrop target list, and no verified operator login was available. Requested an authenticated access path before changes. No role manifests were applied, no shared UI mode or workload was enabled, and none of the live worker acceptance checks was performed. Jayden's evidence is the latest observed pilot/scaler state.


## 2026-12-03 23:09 UTC - Jayden - Worker archive downloaded and verified on Mac

User supplied Siji's temporary private-Tailscale file URL. Parent downloaded archive and checksum file into /Users/jayden/Repos/co3219-build-artifacts/worker-v2-6c98fa3, with partial downloads written under temporary names. Archive43821056bytes; independently computed SHA256e9046b8978631d78cdcac8c127164fb509c37afab18b708d9a4f78ce80efb1b6 matches the downloaded checksum and reviewed PR61 setup-log value. Running shasum -a256 -c from that directory printed co3219-story-worker-v2-6c98fa3.tar:OK. Temporary download URL/token is excluded from Git. Siji can stop the temporary file server after this completed transfer.

Using the reviewed renderer, prepared three worker Deployments with plot/continuity on cloud3 and character_dialogue on cloud2, exact image docker.io/library/co3219-story-worker-v2:git-6c98fa3. Local rendered workers.yaml SHA25659360b1047fa1d215e888508c880e02a8736421e1ad42a7c655ddd80afe213fe. Sanitised local evidence is docs/evidence/2026-12-03/worker-v2-mac-transfer.json. This is local preparation, not a shared apply or cloud2 import.

Verified Siji's #16 handover records cloud3 manifestsha256:8f31549e21a4ec2fd071e8b4d0c802dc278317a49d2b2398a8474990a534a69c,linux/arm64 and explicit release after successful import. Jayden's interactive cloud1/cloud2 SSH/sudo checks were user-confirmed. Reserving Jayden's next window for cloud2 image import/identity only; cloud1 worker apply remains a subsequent checkpoint. Old pilot/scaler remain stopped; shared UI activation and real-model/replacement tests stay gated.


## 2026-12-03 23:28 UTC - Jayden - Reported cloud2 worker image import passed

User initially pasted the cloud2 import block in the Mac terminal; cd failed before checksum/import, establishing no K3s mutation from that attempt. Corrected execution shows jm989@cloud2, receiver-side checksumOK, successful import into k8s.io and exact image listing docker.io/library/co3219-story-worker-v2:git-6c98fa3,manifestsha256:8f31549e21a4ec2fd071e8b4d0c802dc278317a49d2b2398a8474990a534a69c,41.8MiB,linux/arm64,CRI-managed. Identity matches reviewed PR61 and Siji's reported cloud3 import. Sanitised evidence: docs/evidence/2026-12-03/cloud2-worker-v2-import.json.

Cloud2 import checkpoint is complete on user-supplied evidence. Releasing that named window and starting the separately handed-over cloud1 worker-deployment window in #16: exact reviewed-renderer manifest, server dry-run, three role Deployments across cloud2/cloud3, identity/volume/API/model-list verification. Shared UI activation, generation and replacement remain later checkpoints. Pilot/scaler remain stopped. No actual worker Deployment readiness is inferred from image presence.


## 2026-12-03 23:30 UTC - Jayden - Worker deployment manifest and probe reviewed

GPT-6.1 Terra separately reviewed exact generated manifestSHA25659360b1047fa1d215e888508c880e02a8736421e1ad42a7c655ddd80afe213fe with no manifest-level blocker, and confirmed the recorded operator transition in #16 comment7395599976. Added scripts/check_v2_worker_pod.py for post-rollout stdin execution; exact helperSHA256b9ded5a9a052f04d27f71756920235fe4abe395bad0e6e3150c76adc128a1801 compiled and independently reviewed. It reads effective persisted identity/capabilities, verifies UID10001 and state-volume write/fsync using a separate temporary file, then GETs private API readiness and configured model-list availability. It prints no persisted intent/result or story content. This helper does not generate, claim tasks or prove restart durability; its live result remains pending.

Prepared uniquely named Mac-side transfer copies workers-v2-6c98fa3.yaml and check-v2-worker-6c98fa3.py in the verified worker artifact directory. Backend is unchanged; the helper is streamed into already-running pods rather than changing the image. Mac read-only Ollama /api/tags listed qwen3.8:27b during preparation. Next user batch performs live preflight, server validation, three role-worker apply and pod checks in the current cloud1 deployment window.


## 2026-12-03 23:35 UTC - Jayden - Reported three-role worker deployment passed

User-run batch verified exact manifest/helper checksums, all three nodes Ready, both backend rollouts healthy, old pilot/scaler stopped and zero active rounds/tasks. Server dry-run accepted all three role Deployments; apply and each rollout succeeded. Actual pods: character_dialogue ns9x5 oncloud2, continuity4qk25 and plot6nwn2 oncloud3, all1/1 Running with0 restarts at the captured2second age. All three runtime image IDs are sha256:b2b403129ea306622dd484eeca3acc3b8cd86028fae31e06692ac04e8a04ed75, matching PR61 worker config. Full pod/UID/effective-ID mapping is in docs/evidence/2026-12-03/live-v2-workers-deployment.json.

Reviewed helper reported UID10001, writable/fsynced separate state-volume probe, persisted effective worker ID with matching pod UID prefix/capabilities, private API ready and configured qwen3.8:27b listed from each worker. All three effective IDs are distinct. These are user-supplied terminal observations; helper checks no model generation or restart durability. This completes the role deployment/connectivity checkpoint, while real v2 round, controlled replacement and shared UI activation remain pending.

Parent's read-only Mac check found the old persistent UI process still running but localhost18000 API tunnel unavailable. Next checkpoint restores a private loopback SSH/Service tunnel, opts the UI into merged v2 source and runs one fresh isolated story in the recorded operator/test scope. Preserve existing user stories and saved request identities; do not claim the old running page is already configured for v2.


## 2026-12-04 00:42 UTC - Jayden - First real v2 browser round completed with second rejection

Mac API tunnel became ready after user started cloud1 Service port-forward. Parent paused original UI polling during tunnel diagnosis, then started reviewed persistent UI source with STORY_WORKFLOW=three-role-v2 on127.0.0.1:8081; confirmed served page setting. In one fresh named agent-browser session, created isolated storybff931de-ea3e-423e-8149-034206d3f8e5 and clicked Send request exactly once. API roundf8332746-847a-4efe-8961-0517300cf3a1 created2026-12-04T00:30:46.541817+00:00, finished2026-12-04T00:38:22.170854+00:00,elapsed455.629037s,statusrejected. Browser showed rejected and unchangedv0; API seed text/facts/version match baseline. Independently read the three earlier known stories before/after and verified identical versions/content hashes. No second request was submitted to obtain a preferred outcome.

User SQL diagnostics reported all seven stages completed: three contributions, synthesis, first review, revision and second review. review:1 used two leases; other stages one each. Character/dialogue pod ns9x5 showed one container restart, cause pending previous log. Current cloud3 pods64hs5/kszwt and effective IDs differ from initial deployment; no replacement cause is inferred or claimed as a planned outage test. Real worker participation and bounded reject/refine/re-review were observed, while accepted v2 canonical commit, actual start/model-call count, SQL commit-row count and independent review-lineage audit remain unverified. Metadata evidence: docs/evidence/2026-12-04/first-live-v2-round-observation.json. Raw UI/API narrative and screenshot remain private outside Git pending review.

Browser test session closed; v2 UI remains running. Completed bounded one-round scope and releasing the operator/test window in #16 while collecting read-only review/log evidence. Do not force approval or automatically repeat a round. Next: inspect stored review reasons and prior worker log, then agree the next scoped acceptance/replacement checkpoint.

## 2026-12-04 00:45 UTC - Jayden - First v2 reviews and worker-format error inspected

User SQL confirms both saved reviews reject and accepted history rows0 for the first real v2 round. First review explicitly treated the parallel continuity contribution as an established previous step; second alleges an internal spatial/timeline problem. Its merits remain unassessed without candidate text. User previous-container log reports ERROR Model reply must be a JSON object; raw reply was not captured, so do not infer code fences, truncation or transport cause. The later lease completed the review after one observed character-worker restart; actual same-lease model-call counts remain unmeasured.

Source inspection found build_v2_result embeds the entire stage input, including parallel contributions/candidate, inside the legacy handlers' story context. Filed Siji-owned worker correction https://github.com/jm989/co3219-coursework/issues/68: distinguish committed canonical snapshot from uncommitted draft inputs while retaining genuine rejection, exact wire/lineage and all lease/revision safeguards. This is a prompt-boundary correction proposal based on live feedback/source, not permission to weaken review or force approval. Source/local tests and later image/real acceptance are separate. No new live round was submitted, and the operator window remains released while read-only diagnosis/local preparation proceeds. Metadata evidence: docs/evidence/2026-12-04/first-live-v2-round-diagnostics.json.

## 2026-12-04 00:58 GMT - Siji - V2 canonical and draft prompt separation

Issue #68 corrects the worker's internal v2 prompts after the first real seven-stage round and reviewed diagnostic in PR #69. The committed base snapshot and round instruction are labelled separately from uncommitted parallel contributions, candidates and feedback. Synthesis can reconcile or omit suggestions; review still checks actual committed facts and internal spatial/timeline consistency. The public contract, result lineage, v1 handling, one-shot generation and recovery logic are unchanged.

On Siji's ARM64 Mac with Python 3.14.3, `python3 -B -W error::ResourceWarning -m unittest discover -s worker -q` passed 43 tests, including two independently written prompt-capture tests covering all seven approved stages and the panel example. Against disposable PostgreSQL 17.12 and local API/coordinator with fixed responses, `python -m pytest -q --disable-warnings -p no:cacheprovider tests/api/test_v2_polling_worker.py tests/api/test_v2_ui_collaboration.py` passed four tests. These verify input construction and protocol mechanics, not model quality.

The earlier live review's separate `Model reply must be a JSON object` error led to one observed worker restart and a second lease. Its raw model response was unavailable, so this change does not infer the cause or change parser/transport behaviour. The corrected image and real-model outcomes require separate build, coordinated deployment and evidence; no shared operation was performed here.

## 2026-12-04 01:01 GMT - Siji - Corrected v2 worker ARM64 image built locally

Built the merged #68 prompt correction from source `514163b337ff702cc3077279bd69f543ff2c0f63` in the isolated Ubuntu ARM64 Lima builder with `nerdctl build --platform linux/arm64 -t docker.io/library/co3219-story-worker-v2:git-514163b worker`. BuildKit reported manifest `sha256:5125f4fca6203a66d75e5f8723e0ff2e097524d33ae95acc68ae9e5873f3a784` and config `sha256:a5609ec0948f0c5c2d8cdc8950fd219e9028040f1b70b0cd7394d995c47081a7`. The Linux ARM64 image ran as UID 10001 in isolated read-only-root containers with capabilities dropped. V1 mock claim/result and v2 mock generation-start plus exact saved-result replay after worker process restart both passed. The exported archive re-imported into a separate local containerd namespace with matching tag/config. Its Mac-side checksum verified as `38387487fa8ca44ebca170f912c9f64abd2e6fed06b682bb4aea5215a3c8038d`.

Rendered a candidate cloud2/cloud3 deployment using the merged renderer, new tag and `--other-node cloud2`; manifest SHA-256 `0aa1436d87c61edb54c79905d6686e4c49b5779d5cdb88daa912f4247354c5df`. These are local fixed-response tests and preparation. No new shared cluster import, deployment or real inference occurred. A named operator window and subsequent actual model outcome remain pending. The separate prior model-format error remains unexplained without the raw reply.

## 2026-12-04 01:03 UTC - Jayden - V2 plot-pool scaler prepared and locally verified

PR71 implements explicit three-role-v2 scaler opt-in for one plot Deployment, intended1..2 replicas with other roles fixed1each (totalfleet3..4). Target validation checks workflow/capabilities, pod-UID identity, requests/limits and Deployment/Scale identity. Queue samples include plot contributions and shared synthesis/review for current canonical snapshots, valid rounds/deadlines and lease-attempt bounds; excluded other-role/terminal/stale/exhausted work. Valid final leases remain counted. Downscale holds while eligible valid leases remain. Existing namespace singleton, bounds/cooldown, compare-and-swap and restricted named-target RBAC remain; v1 mode retains schema005 write block.

Independent GPT-6.1 Terra implementer/tester/reviewer report54 focused tests passed at exact4be9081435fb57d1a84764631393bf3f305baa04 (Python3.14,disposablePostgreSQL17,fakeKubernetes). Reviewer cleared that exact head with no actionable findings. Tests cover role/shared queue and deadline/attempt exclusions, target env mismatches, DB/CAS errors, retained v1 guard and bounded1->2->1 policy. Renderer remains observe-only until explicitly enabled in a named operator window. Queue demand is conservative and does not establish per-worker review eligibility; a DB sample and Kubernetes patch are separate systems with a documented sampled race. No live scaling, throughput gain, image build or resource measurement follows from these local checks.

Siji's prompt-boundary fix68 is independently reviewed/merged in PR70 (514163b);43worker and4fixed-response local integration cases passed on his machine. Root is preparing the combined reviewed worker/control images for later coordinated imports; worker/backend wire and existing lease/revision safeguards are unchanged. Live acceptance and replacement/evaluation remain open.

## 2026-12-04 01:10 UTC - Jayden - Existing evaluator extended for explicit v2 measurement

PR73 extends story_api.evaluate with --workflow three-role-v2 while retaining default v1 payloads and stable retry identity. Config/recorder distinguish protocol; DB-verified v2 mode preflights restricted SELECT access before workload POSTs, validates persisted result/task/contribution/candidate/review lineage, independent authors, bounded leases/starts and conditional canonical history. Server start records remain a grant count, not independent model-call telemetry. The runner remains bounded, fresh-story-only and separate from Kubernetes worker control.

GPT-6.1 Terra agents report35 targeted tests passed at exact5787fb5f00ee9f2c3bcd49e85d960698515c3040, including20 existing and15 independently authored cases. Isolated PostgreSQL17/local HTTP/fixed-output tests cover v1 compatibility, exact v2 retry payload/key, approve/revise/reject, missing grants/admin refusal before workload, partial failure and deliberate persisted-lineage corruption. Reviewer found an intermediate verifier could accept inconsistent candidate/contribution provenance; source checks were tightened and corruption regressions passed before final exact-head clearance with no actionable findings. No live model, shared database write or scaling measurement occurred in these tests.

This enables later comparable3-vs4 worker measurements after the corrected worker image and explicit v2 scaler are imported in coordinated windows. It does not establish an accepted live v2 commit or live scaling/performance gain.


## 2026-12-04 01:17 UTC - Jayden - V2 scaler/evaluator ARM64 image packaged locally

Built clean merged source8c0697b8740cfd26f34fef3fd1bc8a74e1ecb558 after reviewed PR71/73 using the existing story_api Dockerfile and pinned Python base sha256:4106fd2b23bc61f5822ee27318c96fd6f1c0696c79ef0f5e2bcc9034bf159e59. Imageco3219-story-control:git-8c0697b8740cfd26f34fef3fd1bc8a74e1ecb558, manifest/imageIDsha256:af81a96a603273ecaad611c2c517217e13e30b9d8ddfb51442f89a4ce8779dee, configsha256:1f7f2cd32a4d8a0b5b61f380f8627b911dbc0b18cfadc3785aafb52972494443,linux/arm64, configured/observed UID10001. Read-only/network-none/cap-drop/no-new-privileges scaler and evaluator --help expose --workflow successfully. This is packaging/CLI evidence, not a deployed controller or real scaling run.

Saved local archive /Users/jayden/Repos/co3219-build-artifacts/control-v2-8c0697b/co3219-story-control-8c0697b.tar (54068224bytes),SHA25699f5bfcc4246d92902a07e6f28ef00c90838c2d46ca39c759e3225c0743d3933. Rendered an observe-only scaler for story-worker-v2-plot, explicitthree-role-v2, pool1..2, interval5s/cooldown15s; other two roles remain1each for total3..4. ConfigMap/runtime credentials and schema are reused; backend API/coordinator need no image change for this controller. Sanitised identities are docs/evidence/2026-12-04/control-v2-image.json and control-v2-render.json. Builder stopped after export.

Siji's corrected worker image PR72 remains the single worker artefact (git-514163b, archive38387487fa8ca44ebca170f912c9f64abd2e6fed06b682bb4aea5215a3c8038d); root did not rebuild it. Siji has reserved the current cloud3-only import window in #16. Root local packaging caused no shared mutation; cloud2/control-plane imports and workload follow only after his explicit release. Next evidence: accepted real corrected v2 round, controlled recovery and bounded scale/resource measurements.


## 2026-12-04 01:30 UTC - Jayden - Corrected worker archive received and verified

Verified Siji's #16 corrected cloud3 import/release: taggit-514163b, manifestsha256:5125f4fca6203a66d75e5f8723e0ff2e097524d33ae95acc68ae9e5873f3a784,linux/arm64,41.8MiB,user-reported receiver checksum/import. Independently located both previously available Mac archives as olde904... builds, then downloaded the newly supplied corrected archive/checksum from Siji's temporary private transfer server into /Users/jayden/Repos/co3219-build-artifacts/worker-v2-514163b. Actual SHA25638387487fa8ca44ebca170f912c9f64abd2e6fed06b682bb4aea5215a3c8038d matches checksum and PR72 reviewed value. Temporary URL/token excluded from Git. The corrected Mac receipt is now independently verified, superseding the earlier unavailable local receipt; Siji can stop the server.

Regenerated cloud2/cloud3 manifest with corrected tag; SHA2560aa1436d87c61edb54c79905d6686e4c49b5779d5cdb88daa912f4247354c5df matches Siji's PR72 candidate. This is file/render readiness only: cloud2 corrected import and actual Deployment image update remain pending. No new operator window or shared mutation is reserved by this receipt.
## 2026-12-04 01:39 UTC - Jayden - Corrected worker image import reported on cloud2

User supplied cloud2 terminal output showing successful K3s containerd import and listing of docker.io/library/co3219-story-worker-v2:git-514163b, manifest sha256:5125f4fca6203a66d75e5f8723e0ff2e097524d33ae95acc68ae9e5873f3a784, linux/arm64, 41.8 MiB, CRI-managed. This matches reviewed PR72 and Siji's reported cloud3 import. The pasted output establishes import and identity; it does not include the earlier checksum command output. Mac archive receipt was independently verified in the preceding checkpoint.

Jayden's named cloud2/control-plane operator window remains active in issue16. Corrected three-role Deployment rollout, runtime image identity and subsequent model outcome remain pending; no database migration or API/coordinator image update is needed for this worker correction.

## 2026-12-04 01:42 UTC - Jayden - Corrected three-role worker rollout reported ready

User-run cloud1 batch verified manifest SHA2560aa1436d87c61edb54c79905d6686e4c49b5779d5cdb88daa912f4247354c5df, passed idle-work and stopped pilot/scaler guards, observed all three nodes Ready, then passed server dry-run/apply and all three role rollouts. Reported ready pods: character-dialogue5cc9c5bb6b-fbg27 on cloud2, continuity57b8b98987-9sl42 and plot8469dd48b9-9xgn8 on cloud3. All three runtime image IDs sha256:a5609ec0948f0c5c2d8cdc8950fd219e9028040f1b70b0cd7394d995c47081a7 match the corrected reviewed worker configuration. This is user-reported deployment evidence; corrected real-model outcome and controlled recovery/scaling remain pending. Backend images and database schema were unchanged. Jayden retains the recorded deployment window for prepared control-image import and observe-only controller readiness.

## 2026-12-04 01:43 UTC - Jayden - Observe-only control deployment reported ready

User terminal output verifies control archive SHA25699f5bfcc4246d92902a07e6f28ef00c90838c2d46ca39c759e3225c0743d3933 and scaler manifest SHA25649c4dd3b2364f2416a489604c7fef6ce57b12a260c068a2fd7b28ebe930aa6c1. K3s import reported manifest sha256:af81a96a603273ecaad611c2c517217e13e30b9d8ddfb51442f89a4ce8779dee; ServiceAccount, named-target Role/RoleBinding and Deployment passed server dry-run/apply, and controller rollout succeeded. Initial requested logs printed no lines; no observation/decision or scaling success is inferred. Reviewed manifest remains observe-only, without --apply.

Released deployment-only scope and recorded the next Jayden-led bounded baseline window in issue16: two fresh isolated three-role-v2 stories, concurrency2, fixed fleet3, restricted SQL verification and resource snapshots. Manual UI submissions/other mutations pause for comparability. No active scaling or failure injection is included; actual workload/results remain pending until executed. Existing prompt-boundary negative-round evidence is retained.

## 2026-12-04 02:07 UTC - Jayden - Overlapping v2 runs reconciled after instrumentation failure

Three overlapping v2 evaluation runs submitted six cases. The instrumentation pod with a 128 MiB memory limit was reported OOM-killed; these runs do not constitute a clean baseline or a comparable scaling measurement. A later idle instrumentation pod with a 512 MiB limit was reported Ready. The corrected worker pods were reported with image configuration identity `sha256:a5609ec0948f0c5c2d8cdc8950fd219e9028040f1b70b0cd7394d995c47081a7`; deployment and controller observations are recorded in the earlier checkpoint. These pod observations are user-reported, separate from the recovered reconciliation file.

Read-only reconciliation using the reviewed PR #76 helper produced six terminal cases at 02:07 UTC: five completed at version 1 with one round commit and two history rows each; one failed at version 0 with no round commit and one history row. API integrity and SQL checks passed for every case. The failed case preserved its canonical version; the results do not establish the cause of failure or independently count model calls. Sanitised case-level metadata and source checksum: `docs/evidence/2026-12-04/overlapping-v2-reconciliation.json`. The original recovered file stays outside Git. Controlled replacement, bounded scaling and clean comparable performance evidence remain separate outstanding work.

## 2026-12-04 02:10 UTC - Jayden - Fresh browser reads existing accepted v2 story

A separate isolated agent-browser session opened existing story `7a88618b-1b1e-4f04-8cde-aa466377a4e6` through the persistent UI on port 8081 using its story URL. The page displayed “Committed story · v1” and a committed v1 round. A read-only browser GET through the UI proxy returned HTTP 200 and version 1; the full 957-character API content appeared in the visible page text. No story or round was submitted. The private screenshot is outside Git at `/Users/jayden/Repos/co3219-build-artifacts/ui-readonly-20261204/new-reader.png`; sanitised metadata and screenshot checksum are in `docs/evidence/2026-12-04/fresh-reader-v2.json`. This confirms one new reader for this existing story, not concurrent-user acceptance or a narrative quality assessment.

## 2026-12-04 02:25 UTC - Jayden - Two-case v2 baseline measurement

A separate bounded real-inference baseline used two stories at concurrency two, with three workers reported and v2 workflow. The runner reported API ready before and after, and two SQL integrity checks passed. One round completed at version 1 with one commit and two history rows; one failed at version 0 with no commit and one history row. Full workload wall time was 901.287 seconds; the one completed round's server duration was 711.757 seconds. The evaluator exited nonzero with the failed case; retain that outcome in any comparison. Worker model-reply format errors, restarts and lease waiting were reported during this run and are included in its elapsed measurements.

The separate approximately 15-second Kubernetes sampler captured 59 node samples per cloud node. Node CPU/memory ranges and sanitised case metadata are in `docs/evidence/2026-12-04/v2-baseline-two-case.json`; the full local files remain outside Git. These node metrics do not measure the separate inference host. This is one small n=2 run, not a capacity estimate: model warmth was uncontrolled and the declared model/worker context is not independently verified by the runner. The later scaling run must retain its own outcomes, sampling and configuration before any comparison is made.

## 2026-12-04 02:29 UTC - Jayden - Bounded v2 plot-pool scaling observed

The v2 scaler was configured for the plot pool with minimum 1, maximum 2, 5-second sampling and 15-second cooldown in apply mode. Its recorded decisions applied 1 to 2 at 02:25:58 UTC with one pending and one leased task, then 2 to 1 at 02:27:54 UTC with no pending or leased tasks; later samples reported current and available 1. This corresponds to a total role-worker fleet of 3 to 4 to 3. The scale-up pod observation showed all four Ready, the same reviewed image configuration `sha256:a5609ec0948f0c5c2d8cdc8950fd219e9028040f1b70b0cd7394d995c47081a7`, and two distinct plot-worker identities. The scaler logs and private pod/identity output are the sources for these observations.

The two-story concurrency-two v2 run completed both cases at version 1, each with one round commit and two history rows; API integrity and SQL verification passed, and the API was ready before and after. Workload wall time was 102.055 seconds. Seven external Kubernetes node samples per node were collected at approximately 15-second intervals; sanitised ranges, case metadata and decision timestamps are `docs/evidence/2026-12-04/v2-scaling-two-case.json`. Inference-host resources were not captured. The preceding baseline took 901.287 seconds and had one failed case, worker format errors and lease waits. Both samples are small, and model warmth was uncontrolled; the difference does not establish a causal scaling speedup. Distinct identities and successful integrity checks alone do not establish every exclusivity or fault-recovery case.

## 2026-12-04 02:41 UTC - Jayden - Controlled worker replacement and concurrent clients

For a v2 plot contribution, a read-only SQL observer using admin SELECT saw an active lease and generation-start grant. The guarded pod deletion began at 02:35:03.777 UTC and returned exit code 0 at 02:35:03.856, with a UID precondition and zero grace. The old lease expired at 02:40:03.253777; a different worker acquired a new lease at 02:40:06.057044, 2.803267 seconds later. Reconciliation recorded two attempts, one plot submission and a completed task. A separate old-lease generation-start request returned HTTP 409 `lease_expired`; this did not submit a fabricated result. The round subsequently completed version 1 with one commit and two history rows, with API and SQL integrity checks passed. The deletion response is evidence for a controlled pod replacement, not a node outage. Generation grants do not independently count actual model calls.

In a separate same-story test, two concurrent clients received one HTTP 202 and one HTTP 409 `story_busy`. The accepted round later completed version 1 with one commit and two history rows and API/SQL checks passed. An earlier proposed deletion in this client scenario was aborted by its guard; no worker fault is claimed for it. Sanitised metadata and source hashes are in `docs/evidence/2026-12-04/worker-recovery-and-concurrent-clients.json`; original files remain outside Git. This limited observation does not by itself complete every #18 or #20 acceptance criterion.

## 2026-12-04 02:44 UTC - Jayden - Fixed-four comparison and selected-client interruption

With scaler stopped and plot replicas fixed at two (four role workers total), two v2 stories at concurrency two both completed version 1 with one commit and two history rows; API and SQL integrity checks passed. Full workload wall time was 115.235 seconds. The preceding dynamic run took 102.055 seconds for two completed cases; the fixed-three baseline took 901.287 seconds with one failure and worker-format restart/lease delays. These are small observations with uncontrolled model warmth and different failure conditions; they do not establish a causal speedup. Sanitised outcomes and Kubernetes node sample ranges are in `docs/evidence/2026-12-04/v2-fixed-four-two-case.json`.

Host collection initially queried localhost instead of the configured inference endpoint and truncated the process listing; those model/process readings are excluded. Initial vm_stat and swap samples remain usable. The corrected collector used the configured Ollama endpoint and full process listing before retaining up to 32 matching processes; its first sample was 02:42:44, after the 02:42:17 workload start, and its final samples extend beyond the workload. It observed the configured model, with context length 32768; no inference call was made by the collector. GPU utilisation was not measured. The baseline has no equivalent inference-host collection. Original host samples are private, and the collector may stop on a ps timeout; the metadata records actual coverage rather than claiming complete measurement.

A separately scoped selected-client tunnel was stopped for a planned 20 seconds. Its single POST encountered connection refusal (errno 61); after restoration at approximately 20.96 seconds, the existing story was reachable with the same version 1, content hash and facts hash as before. The main healthy path was checked before and after. Sanitised evidence is `docs/evidence/2026-12-04/selected-client-tunnel-outage.json`. This is a client-path interruption; the main path was healthy before and after, and global availability during the interval was not established. It does not demonstrate a global authority outage or database high availability.

## 2026-12-04 02:52 UTC - Jayden - Measured lease audit and result replay

A read-only SQL audit of four selected policy and fixed-four rounds found 20 tasks, leases, submissions and results, and reconstructed 32 cross-round intervals for the selected workers within the measured time bounds. It reported zero inconsistent intervals, overlapping same-worker or same-task intervals, duplicate task submissions or result/submission identity mismatches. The query uses the earlier of lease expiry and `submissions.created_at` as the reconstructed end; that timestamp is transaction start, not acceptance commit time. Consequently this is a bounded retrospective audit, not direct proof of continuous exclusivity. The partial unique worker-lease index in `migrations/001_initial.sql` and existing local concurrency tests are separate supporting evidence.

An exact stored result request with the same submission ID was replayed after completion and returned HTTP 200 with the same acknowledgement. The canonical story remained at version 1 with the same content hash. Separate read-only SQL checks found one submission, one result, two history rows and one round commit; the selected-client outage request had zero matching rounds. The original replay payload is private and excluded from Git. Sanitised results, source hashes and limitations are `docs/evidence/2026-12-04/lease-audit-and-result-replay.json`. These checks do not establish global authority availability or continuous client availability.

## 2026-12-04 02:54 UTC - Jayden - Sequential backend rollouts during an active v2 round

A guarded test confirmed the same v2 round was running immediately before each sequential rollout. The API Deployment advanced revision 3 to 4 with a new pod UID, and the coordinator advanced revision 2 to 3 with a new pod UID. Each rollout reported readiness and the same round remained running afterward. Observed rollout durations were 3.773 seconds and 32.054 seconds respectively; these are rollout durations, not exact outage or continuous-availability measurements. The character contribution required two attempts; the other four recorded stages each completed on one attempt.

Read-only terminal reconciliation subsequently returned completed version 1, API and SQL integrity passed, two history rows and one round commit for the original round. Source hashes, component observations and sanitised task metadata are in `docs/evidence/2026-12-04/backend-restarts-active-round.json`. This is one active-round recovery observation, not node failure, database failover or an independently counted number of model calls. Jayden reported restoring the local API tunnel and checking the persistent UI's existing version-one story afterward; that is a separate post-test access observation.

The final user-supplied read-only health output shows cloud1/cloud2/cloud3 Ready on K3s v1.37.2+k3s1; PostgreSQL, API, coordinator and each of the three role deployments were 1/1, with scaler and old pilot 0/0. The separate idle evaluator pod was 1/1. Worker pod restart counts at that observation were character 4, continuity 4 and plot 2. SQL showed zero active rounds/tasks, 20 stories and 40 history rows; the legacy persistence row remained. Sanitised point-in-time details and source hashes are `docs/evidence/2026-12-04/final-health-observation.json`; this does not establish continuous availability.

A separate agent reviewed the existing accepted story and round by read-only GET, recorded in `docs/evidence/2026-12-04/narrative-observation.json`. Maya and Leo and the student/drive facts appear; the text discusses a route but does not depict recovery. No definite spatial or timeline contradiction was identified, though two possible drive locations remain unresolved and a fuse box's stated threat of structural collapse is unexplained. The review is a single qualitative judgement, separate from deterministic API/SQL checks, with no quality score; the approved review text itself was not independently retrieved.

## 2026-12-04 02:59 UTC - Jayden - Fresh reader of the concurrent-client story

A new isolated browser session opened the same story from the concurrent-client 202/409 experiment after the backend rollouts. The page displayed committed version 1 and the same completed round. The full visible story content matched the UI-proxy API response exactly, including the same SHA-256; direct API GET also showed that round and version. Prior SQL reconciliation recorded two history rows and one commit for this round. The private screenshot remains outside Git; sanitised metadata is `docs/evidence/2026-12-04/concurrent-case-fresh-reader.json`. No new story, round or model request was made.

One agent's qualitative reading of this same short continuation found Maya and Leo present, the API facts retained, and the research drive recovered in the text. No definite spatial or timeline contradiction was identified from the available seed and continuation. This is one limited subjective observation, separate from API/SQL checks, not a quality score or guarantee. The reader was new; it was not an additional simultaneous submission.
