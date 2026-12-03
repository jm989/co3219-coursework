# Cloud3 worker pilot

This pilot runs two continuity worker processes on cloud3 for the first
proposal and independent review round. The pod UID supplies a distinct worker
ID for each replica and keeps it stable within the pod. The API, coordinator
and PostgreSQL stay on cloud1. Full role scheduling and worker placement across
multiple nodes are follow-up work for [#16](https://github.com/jm989/co3219-coursework/issues/16).

## Import and apply

Use a named operator and record the window in #16. Before applying, confirm
cloud1 and cloud3 are Ready and the API and coordinator rollouts are healthy.
The image tag in the manifest refers to the ARM64 worker built from
`630e875`. Copy its archive and checksum to cloud3. If sent via Taildrop,
first receive them into a directory you own with
`sudo tailscale file get "$PWD"` on cloud3. Then run these commands from that
directory.

```sh
sudo sha256sum -c co3219-continuity-worker-630e875.tar.sha256 &&
  sudo k3s ctr -n k8s.io images import co3219-continuity-worker-630e875.tar
sudo k3s ctr -n k8s.io images list | awk '/co3219-continuity-worker:630e875/'
```

After confirming that the expected image tag is listed on cloud3, hand over
to the named control-plane operator. Run these commands from the repository
root. The deployment uses only the pre-imported image.

```sh
sudo k3s kubectl wait --for=condition=Ready node/cloud1 node/cloud3 --timeout=30s
sudo k3s kubectl -n storytelling rollout status deployment/story-api --timeout=30s
sudo k3s kubectl -n storytelling rollout status deployment/story-coordinator --timeout=30s
sudo k3s kubectl apply --dry-run=server -f k8s/worker/cloud3-pilot.yaml
```

Once all four checks pass, apply the pilot and check placement.

```sh
sudo k3s kubectl apply -f k8s/worker/cloud3-pilot.yaml &&
  sudo k3s kubectl -n storytelling rollout status deployment/story-worker-pilot --timeout=120s
sudo k3s kubectl -n storytelling get pods -l app=story-worker-pilot -o wide
```

## Verify the live path

Run the following for each worker pod before submitting a round. Substitute
the name of the running pilot pod. Check that the printed IDs are distinct.

```sh
sudo k3s kubectl -n storytelling exec POD_NAME -- python -c '
import json, os, urllib.request
def get(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.load(response)
assert get(os.environ["STORY_API_URL"] + "/ready")["status"] == "ready"
assert os.environ["OLLAMA_MODEL"] in [m["name"] for m in get(os.environ["OLLAMA_BASE_URL"] + "/api/tags")["models"]]
print(os.environ["WORKER_ID"], "Story API ready and configured Ollama model available")
'
```

For [#17](https://github.com/jm989/co3219-coursework/issues/17), submit one
synthetic story and round through the private API. Record the pod placement,
image ID, round ID, both task and submission IDs, and the final API version.
Verify distinct proposal and review worker IDs and exactly one version-1
history row in PostgreSQL. The model-list check alone establishes reachability.
If the pilot must stop polling, the operator can scale only its deployment to
zero. In-flight leases then follow the existing expiration policy.

## Preparing the three-role v2 fleet

The v1 pilot above remains deployed until the coordinated transition. Render
three one-replica v2 Deployments using a reviewed image reference and an
eligible second node, for example cloud1 after checking capacity and readiness:

```sh
python3 -m scripts.render_v2_workers --image IMAGE_REFERENCE \
  --other-node cloud1 --output /tmp/co3219-v2-workers
```

The renderer assigns plot and continuity to cloud3 and character/dialogue to
the second node. Each can synthesize and review another identity's candidate.
Each pod uses its UID as the identity prefix, a private disk-backed emptyDir
for state, fsGroup 10001 and a read-only root filesystem. The volume survives a
container restart within a pod but not pod replacement. Image pull policy is
Never, so the exact ARM64 image must be imported on both selected nodes before
applying. Verify tag, digest and architecture using each node's containerd image
list and record archive checksum and UID 10001. Verify actual placement and
node readiness after rollout.

Before shared work, resolve #12 and agree the named operator and window with
Jayden. Stop older scalers before migration 005. Jayden's migration and both
API and coordinator upgrades must finish before v2 submissions. Keep scaling
disabled until v2-compatible scaling is reviewed. Confirm both Deployments
are healthy and image identities match the agreed release. Perform a server
dry-run of the rendered file, then apply only within the agreed window. Plan
the v1 pilot transition explicitly and wait for its active leases to resolve.

For acceptance, capture the three pod names, current nodes, Ready status,
image IDs and distinct effective worker IDs without credentials. Run a
coordinated real-model v2 round and record cloud3 claim, generation and recorded
result, plus the API and database outcome. Under an agreed failure-test scope,
replace a worker and verify restart and that an obsolete lease cannot commit.
Record observations and release the operator window in #16. Local rendering and
fixture tests alone do not establish these live results.
