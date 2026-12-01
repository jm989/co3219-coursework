# Integration requirements

## Shared worker contract

The prototype sends tasks to workers at `POST /tasks` and uses local story state. The proposed shared worker contract on `jayden/story-api` requires a worker to claim a task at `POST /v1/tasks/claim` and submit a result at `POST /v1/tasks/{task_id}/result`. Integration needs a polling client that preserves the worker, lease, submission and base-version fields and maps review output to `approve` or `reject`. The agreed formats should be confirmed in the repository before production wiring. [Worker API v1 proposal](https://github.com/jm989/co3219-coursework/blob/185a2eda6a89f2b73996545af09161f27f1e6fc8/docs/worker-api-proposal.md)

## Information needed from the shared project

- Record the agreed worker API and task formats in the coursework repository, including example requests, responses, and retry behavior. Agreement was reported on 1 December. The examples are still needed for implementation and verification.
- Backend deployment namespace, service DNS/base URL and authentication method. Refer to the required existing Secret and its key names without sharing values.
- Exact story retrieval and update routes, example request and response shapes, story identifier and version types, how established facts are represented, whether commits append a passage or submit a full document, and the stale-version status and error body.
- Whether a round ID can be supplied for transaction idempotency, including the response when a commit succeeded but its HTTP response was lost.
- Whether task, proposal, review and round endpoints exist and how those records are persisted and recovered.
- Approved image distribution path, target namespace, current cluster node names, and permission to deploy the application components.

Implement `get(story_id) -> Story` and `commit(story_id, base_version, passage, round_id) -> Story` in the shared project's stack. Map missing stories and stale commits to `StoryNotFound` and `StaleVersion`. Pass the adapter to `create_app` and point Uvicorn at that entry point. Use the backend's atomic version check. The public demo URLs under `/api/stories` belong to this application's coordinator.

## Cloud3 checks

Cloud3 reauthenticated on the project tailnet. On 1 December it received a relay pong from cloud1 and retrieved the Ollama model list. Run these read-only checks from the UTM guest to confirm the connection before deployment:

```sh
hostname
tailscale ip -4
tailscale status
systemctl status k3s-agent --no-pager
tailscale ping --c 3 cloud1
curl -fsS --connect-timeout 5 --max-time 10 "$OLLAMA_BASE_URL/api/tags"
```

Use the exact model tag returned by `/api/tags`:

```sh
jq -n --arg model "$OLLAMA_MODEL" '{
  model:$model, prompt:"Suggest a short plot about two students discovering a device.",
  stream:false, think:false, options:{num_ctx:4096,num_predict:200}
}' | curl -fsS --max-time 120 "$OLLAMA_BASE_URL/api/generate" \
  -H 'Content-Type: application/json' --data-binary @-
```

Check the model request from a cluster pod as well. Connectivity on the Ubuntu host alone does not verify pod egress.

## K3s mock demonstration

`k8s/demo.yaml` defines four deployments, with the coordinator also serving the frontend. Preferred worker anti-affinity spreads workers across nodes when scheduling permits. Use an existing approved namespace. These commands assume the agreed image distribution method is a manual import. If the team uses a private registry, publish the ARM64 image using that workflow and set the same registry image reference on all four deployments instead.

Build on a machine with Docker and copy the resulting archive to each eligible node:

```sh
docker build --platform linux/arm64 -t story-workshop:demo .
docker save -o story-workshop-demo.tar story-workshop:demo
```

On each eligible K3s node, import that archive:

```sh
sudo k3s ctr images import story-workshop-demo.tar
```

From cloud1, with the namespace supplied by Jayden:

```sh
sudo k3s kubectl -n "$NAMESPACE" apply --dry-run=server -f k8s/demo.yaml
sudo k3s kubectl -n "$NAMESPACE" apply -f k8s/demo.yaml
sudo k3s kubectl -n "$NAMESPACE" rollout status deployment/story-coordinator --timeout=120s
sudo k3s kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/part-of=story-workshop -o wide
sudo k3s kubectl -n "$NAMESPACE" port-forward svc/story-coordinator 8080:8080
```

The forward listens on cloud1's localhost. If viewing from another host, use an authorized SSH tunnel to cloud1. Verify each worker using a complete round through the interface. Record pod placement, a worker replacement and subsequent round recovery after coordinating the replacement with Jayden. Measure performance with the real model and authoritative backend before drawing cluster conclusions.
