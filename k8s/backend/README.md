# Backend deployment runbook — issue #15

Coordinator PR #28 and packaging PR #29 are reviewed and merged. On 3 December,
Jayden's Mac built reviewed main 7def0f4 as a Linux ARM64 image and passed an
isolated container proposal/review round against PostgreSQL 17. Guided live
terminal evidence now confirms backup/copy, four migrations, restricted-role
login, both Deployments ready on cloud1, private Service readiness and initial
story persistence. The copied pre-migration backup was independently restored
and rehearsed locally. See the setup log and docs/evidence/2026-12-03 for exact
digests, revisions and provenance. Live task claiming, model reachability from
the deployed application and the real cross-node round remain pending. Automated
SSH access has not been reverified; Jayden executes shared commands interactively.

The initial deployment used a reviewed tag archived/imported into cloud1's
K3s containerd. Agree changes to this method with Siji before another apply window. Runtime
imagePullPolicy is Never, preventing an accidental public image pull. A registry
workflow would require explicit image/pull-policy changes. PostgreSQL/PVC and
existing admin credentials are preserved. No namespace/PVC/Ingress/NodePort is
created by these files. Only one operator applies shared changes at a time.

## V2 rollout prerequisites — not yet deployed

Before migration 005 or enabling v2, coordinate one operator and stop every
older worker scaler; keep it stopped. Older scaler images cannot see v2 tasks
and can downscale active workers. The updated scaler blocks writes when the v2
schema exists, but cannot protect an older running binary. V2-aware scaling
requires separate implementation and review; issue #19 remains open.

After the migration and before allowing any v2 round creation, upgrade **both**
the API and coordinator to the reviewed v2-capable image and verify their
running image identities and readiness. An older coordinator can incorrectly
process v2 rounds. Keep v2 submissions disabled until both components are
confirmed upgraded. These are rollout prerequisites, not evidence that the
migration, deployment or an operator window has occurred.

## Build host — reviewed repository checkout

Check the checkout is clean and at the peer-reviewed commit. Build tools can run
on Jayden's Mac or Siji's existing ARM64 build VM after agreement; this branch
has not installed a new VM/builder or used either shared VM for builds.

```bash
git status --short --branch
git rev-parse HEAD
```

Choose a unique image tag containing the full reviewed source SHA. On Jayden's
Mac, start the saved builder profile first. These commands explicitly select its
Docker context; another agreed build host must select its own equivalent context:

```bash
colima start co3219-build
source_sha=$(git rev-parse HEAD)
image="co3219-story-api:git-$source_sha"
docker --context colima-co3219-build buildx build --platform linux/arm64 --load -f story_api/Dockerfile -t "$image" .
docker --context colima-co3219-build image inspect "$image"
docker --context colima-co3219-build save --output co3219-story-api.tar "$image"
shasum -a 256 co3219-story-api.tar
```

Record the full source SHA, base-image digest, application image ID/digest,
linux/arm64 platform, UID 10001, archive checksum and build command in #15/log.
For a repeatable base, pass a verified digest using
`--build-arg PYTHON_IMAGE=python:3.14-slim@sha256:ACTUAL_VERIFIED_DIGEST`.

Jayden's Mac now has Colima, Docker CLI and Buildx. The build-only profile has
2 CPUs, 2 GiB RAM and a 20 GiB data disk; it runs ARM64 with Apple's virtualization
framework. It does not run Kubernetes or mount the Mac filesystem. Use its explicit
Docker context, because setup deliberately preserved the default active context:

```bash
colima start co3219-build
docker --context colima-co3219-build buildx build --platform linux/arm64 --load \
  --provenance=false --build-arg PYTHON_IMAGE=python:3.14-slim@sha256:ACTUAL_VERIFIED_DIGEST \
  -f story_api/Dockerfile -t "$image" .
docker --context colima-co3219-build save --output co3219-story-api.tar "$image"
colima stop co3219-build
```

The first profile creation used `colima start co3219-build --arch aarch64 --cpus 2
--memory 2 --disk 20 --vm-type vz --runtime docker --mount none --ssh-config=false
--activate=false`. Normal subsequent start/stop commands reuse that saved profile.
Stop after exporting images to release its RAM. It has no login auto-start service.

Runtime dependencies are pinned with hashes in story_api/requirements.lock,
resolved for Python 3.14/Linux ARM64 with binary wheels only. Resolution was
verified locally; it is not Linux execution or image-build evidence. Regenerate
only after reviewed dependency changes:

```bash
uv pip compile story_api/requirements.txt --python-version 3.14 \
  --python-platform aarch64-unknown-linux-gnu --only-binary :all: \
  --generate-hashes --output-file story_api/requirements.lock
```

Image startup commands are the API by default and the coordinator via its
Deployment command override. It includes backend Python modules only; the
shared-fixture utility is run from a repository checkout, not this image.
Before deployment, run the image with a local test DB as UID 10001, read-only
root and writable /tmp, verify /health, /ready and a complete synthetic round.
Re-run model/private-network checks separately after deployment.

## Mac or build host — render without applying

Use the same reviewed checkout and built image tag. Install development tools
from story_api/requirements-dev.txt in the project venv. The renderer writes only
nonsecret manifests/SQL ConfigMaps into an empty directory outside Git:

```bash
render_dir=$(mktemp -d /tmp/co3219-backend.XXXXXX)
.venv/bin/python scripts/render_backend.py --image "$image" --output "$render_dir"
```

It rejects unbuilt/latest, preserves an existing output directory's files and
never connects to Kubernetes. Rendering does not verify an image was built.
Transfer the image archive and this rendered directory using authenticated SSH
only after verifying cloud1's host identity and destination paths. Do not put
private password files or backups into the source archive/rendered directory.

## cloud1 — coordinated window, preflight and backup

Before any mutation, add the named operator, agreed start time, exact source/tag,
image distribution, scope, backup path and rollback plan in #15. Confirm Siji is
not applying competing changes. Use a reserved window; issue ownership alone
does not reserve it. Initial placement is one API and one coordinator on cloud1.
Single control-plane/database/node-local storage limitations remain.

Read-only preflight on cloud1:

```bash
hostname
tailscale ip -4
sudo k3s kubectl get nodes -o wide
sudo k3s kubectl get pods,pvc,services -n storytelling -o wide
sudo k3s kubectl get deployment story-api story-coordinator -n storytelling
```

Missing application Deployments is expected on the first rollout. Verify cloud1,
PostgreSQL readiness and data before proceeding. Save current deployment YAML,
image references and rollout revision outside Git if upgrading an existing app.

On the Mac, stream a private PostgreSQL 17 backup from cloud1. Set the destination
to a verified private directory outside Git; ensure SSH works and pg_restore 17
is on PATH. This reads the existing DB; it does not restore/replace it:

```bash
umask 077
backup_path="$HOME/co3219-private-backups/storytelling-$(date +%Y%m%d-%H%M%S).dump"
mkdir -p "$HOME/co3219-private-backups"
chmod 700 "$HOME/co3219-private-backups"
ssh -i "$HOME/.ssh/id_ed25519_co3219" jm989@100.117.225.32 \
  'sudo -n k3s kubectl exec -n storytelling postgres-0 -- pg_dump -U postgres -d storytelling --format=custom' \
  > "$backup_path"
test -s "$backup_path"
pg_restore --list "$backup_path" > /dev/null
```

Stop if SSH, sudo, dump or archive verification fails. Keep the archive private.
Validate restore to a separately named test database and compare table data;
never restore over the live database as a deployment step. Existing automated
local restore evidence does not certify this new backup.

## cloud1 — image/Secret, dry-run, migration and rollout

Use the actual verified transferred archive/rendered-directory paths below.
Import the same archive on every eligible node if placement is widened later.
For initial cloud1-only placement:

```bash
sudo k3s ctr images import /VERIFIED/PATH/co3219-story-api.tar
sudo k3s ctr images list
```

Confirm the exact tagged image and linux/arm64 digest. Create the separate
story-api-database Secret once with key PGPASSWORD, using a privately generated
random password file without a trailing newline. Keep it outside Git; never
paste a real value into commands/chat/logs. Inspect only Secret metadata if it
already exists. Preserve an existing runtime credential; rotation is separate.
Example using an existing private file:

```bash
sudo k3s kubectl create secret generic story-api-database -n storytelling \
  --from-file=PGPASSWORD=/VERIFIED/PRIVATE/runtime-password
```

A SecretAlreadyExists result means inspect existing configuration, not delete it.
The existing postgres-credentials/POSTGRES_PASSWORD admin Secret is unchanged.
No real Secret values belong in these templates or screenshots.

Set render_dir to the actual transferred rendered directory on cloud1. The first
ConfigMap/Job apply uses admin credentials only in the one-shot migration Job:

```bash
sudo k3s kubectl apply --dry-run=server -f "$render_dir/migration-configmaps.yaml"
sudo k3s kubectl apply --dry-run=server -f "$render_dir/migration-job.yaml"
sudo k3s kubectl apply --dry-run=server -f "$render_dir/runtime.yaml"
sudo k3s kubectl apply -f "$render_dir/migration-configmaps.yaml"
sudo k3s kubectl apply -f "$render_dir/migration-job.yaml"
sudo k3s kubectl wait -n storytelling --for=condition=complete job/story-api-migrate --timeout=180s
sudo k3s kubectl logs -n storytelling job/story-api-migrate
```

Stop before runtime apply on any failure. On rerun, inspect/archive the old Job
result first and use a deliberately reviewed new Job name, or remove only that
completed/failed Job after evidence capture. Never delete the namespace/DB/PVC.
Migration replay guards preserve existing rows. Bootstrap applies restricted
grants. The password is provisioned only when the role has none; an existing
password is not rotated. A mismatched runtime Secret fails the authentication
check rather than replacing an existing role password.

After successful migration and runtime login validation:

```bash
sudo k3s kubectl apply -f "$render_dir/runtime.yaml"
sudo k3s kubectl rollout status -n storytelling deployment/story-api --timeout=180s
sudo k3s kubectl rollout status -n storytelling deployment/story-coordinator --timeout=180s
sudo k3s kubectl get pods,services -n storytelling -o wide
sudo k3s kubectl get deployment -n storytelling story-api story-coordinator -o wide
```

Record exact running image IDs, revisions, operator and outputs. API startup and
liveness check /health; readiness checks the restricted DB/schema. Coordinator
readiness uses the same DB check; it has no HTTP port. Its process restarts on
exit, while DB errors retry in-process. There is deliberately no DB-driven
liveness probe that repeatedly kills it during a database outage. Readiness
does not certify coordinator throughput; verify a completed round as well.
Resources are small explicit requests/limits; this is an initial allocation,
not measured capacity evidence.

## Verify private runtime and rollback

Use a temporary pod or application container to verify service DNS, /ready,
current_user=story_app and the required tables. Check the private Ollama /api/tags
endpoint from an application pod using the current verified Mac Tailscale IP.
The backend itself does not call Ollama; Siji's worker deployment #16 owns
OLLAMA_BASE_URL/MODEL and agent identity. No unused model credentials/env are
added to the backend. Reserve the real round under #17 with Siji.

For local viewing, cloud1 can port-forward to localhost and the Mac can use an
authenticated SSH tunnel. Keep the Service ClusterIP; do not add public Ingress,
NodePort or a 0.0.0.0 port-forward to solve access.

For an upgrade, restore the recorded previous API/coordinator image references
or apply the saved prior deployment manifests and verify readiness/DB reads.
Keep the old image archive until rollback is verified. Additive migrations are
retained; do not attempt an automatic destructive down-migration. For the first
rollout with no prior app, scale only story-api/story-coordinator to zero while
investigating. PostgreSQL, namespace, Secret and PVC stay intact. Database restore
is a separate incident procedure requiring a verified backup and coordinated
operator; it is not routine application rollback.

## Local validation versus deployment evidence

Run `python -m pytest -q tests/api -p no:cacheprovider` and
`sh -n k8s/backend/migrate.sh`. Policy tests parse YAML and check secret separation,
private Services, probes/resources/nonroot settings and nonsecret renderer output.
Actual temporary-PostgreSQL tests run the migration shell script with quoted
passwords, replay it, and prove a mismatched existing Secret cannot rotate the
role. These are not Kubernetes schema/server dry-runs, container builds or rollout
proof. Those remain explicit #15 acceptance items.
