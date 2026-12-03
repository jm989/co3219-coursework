# Prepared cloud1 v2 backend rollout

This is preparation for a later coordinated operator window. No shared image
import, schema change, rollout or real-model call was performed by this work.
Siji owns the worker image/manifests and placement in #16. Jayden owns cloud1's
backend upgrade. Only one named operator applies shared changes at a time.

## Prepared artefacts on Jayden's Mac

Reviewed build source: `6c98fa33228e5c80dd7111755b1be9b2e7ce7577` (main after PR60).
The clean worktree was built before adding this validation harness/documentation.
Both API and coordinator use:

`co3219-story-api:git-6c98fa33228e5c80dd7111755b1be9b2e7ce7577`

Directory:
`/Users/jayden/Repos/co3219-build-artifacts/6c98fa33228e5c80dd7111755b1be9b2e7ce7577/`

- `co3219-story-api.tar`: the Linux ARM64 image archive; SHA256
  `dc6ae2208f8b719cc9e30e75e9fd39a7a557816b7a01d432ce48a02ed57aa09e`.
- `rendered/runtime.yaml`: both backend Deployments pinned to that tag.
- `rendered/migration-configmaps.yaml`: all five migrations and bootstrap tools.
- `rendered/migration-job-v2.yaml`: existing migration Job template with only
  `metadata.name` changed to `story-api-migrate-v2-6c98fa3`. It preserves the
  earlier Job's evidence and runs the new upgrade once. Do not apply the older
  `rendered/migration-job.yaml` by mistake: its historical name already exists.
- `build-identity.json`, `rendered-sha256.json` and the final container check.
  Sanitised copies are in `docs/evidence/2026-12-03/backend-v2-*.json`.

No credentials or database backup are included in these artefacts. Transfer them
from the Mac, not from inside a cloud1 shell referring to Mac filesystem paths.
Use a new destination directory on cloud1, verify archive/render checksums there,
and import into the `k8s.io` containerd namespace during the agreed window.
Do not overwrite or remove the existing v1 image/archive.

## Local evidence and reproduction

Build command from the clean source checkout:

```bash
docker --context colima-co3219-build buildx build --platform linux/arm64 --load \
  --provenance=false \
  --build-arg PYTHON_IMAGE=python:3.14-slim@sha256:4106fd2b23bc61f5822ee27318c96fd6f1c0696c79ef0f5e2bcc9034bf159e59 \
  -f story_api/Dockerfile \
  -t co3219-story-api:git-6c98fa33228e5c80dd7111755b1be9b2e7ce7577 .
```

The reusable harness requires an already-built image and cached PostgreSQL17
image. Choose a new output filename each run:

```bash
python3 scripts/check_backend_image.py --context colima-co3219-build \
  --image co3219-story-api:git-6c98fa33228e5c80dd7111755b1be9b2e7ce7577 \
  --output /PRIVATE/NEW/backend-v2-container-check.json
```

The passing check used disposable local PostgreSQL/API/coordinator containers,
API loopback publishing only, no published PostgreSQL port, temporary private
credentials and no host source mounts. It upgraded migrations001–004 to005 via
the actual migration entrypoint twice, retained a pre-upgrade sentinel, verified
UID10001, read-only application roots, dropped capabilities and story_app login.
Fixed protocol submissions completed reject/revise/approve with exactly one
history append; second rejection retained the original content/version and
appended none. Repeated starts were denied and identical results replayed.
This does not run Siji's worker container or make an Ollama request.

The harness's `validation_checkout_commit` identifies the validation checkout;
the separate clean build command/identity supplies image provenance. Temporary
containers/networks were independently listed after the final run and none
remained. The builder was stopped afterward to release its RAM.

## Shared upgrade order — execute only in the named window

1. **Agree operator and quiesce submissions.** Record time/scope with Siji.
   Record current node/pod readiness, images, deployment revisions and canonical
   story versions. Wait for existing pending/running rounds and pending/leased
   tasks to finish; investigate any unfinished work before proceeding. Park the
   old worker pilot with the operator. Stop every older scaler and leave scaling
   disabled: old binaries do not recognise v2 tasks. Pause old coordinator/API
   after draining so clients cannot create new work during migration. PostgreSQL
   remains running; do not delete any namespace, Secret, database, PVC or data.
2. **Create a fresh private backup after draining.** Use PostgreSQL17 pg_dump,
   verify the catalog, copy/checksum it independently and rehearse restoration to
   a separate disposable database. The earlier 01:24 backup predates subsequent
   story changes and does not replace a fresh backup. Save configuration and old
   migration Job results privately. Do not print Secret values or rotate the
   existing runtime/admin passwords.
3. **Import/validate and migrate.** Verify the transferred image identity and
   linux/arm64 platform. Server-dry-run matching ConfigMaps, the uniquely named
   migration Job and runtime manifest. Apply migration ConfigMaps and then the
   unique Job; wait for complete and inspect its logs. Verify five migration
   records, preserved known story/version/history and story_app login. Stop on
   failure; do not start v2 workers or allow v2 submissions.
4. **Upgrade both backend components.** Apply the reviewed runtime manifest,
   verify API and coordinator rollouts, private `/ready`, restricted DB user,
   both running image IDs and actual revisions. An upgraded API plus an older
   coordinator is an unsafe intermediate state for v2 rounds. Keep submissions
   paused until both are verified.
5. **Hand off worker/UI activation and one controlled round.** Verify Siji's
   reviewed image on every eligible node, unique identities, writable
   restart-surviving state and three role containers across cloud2/cloud3. Resolve
   #62's explicit v2 UI opt-in before normal UI v2 submissions: the existing UI
   sends only `{prompt}` and therefore creates v1 rounds. Keep v1 history and
   exact pending-request retries intact. In the same agreed window run one v2
   round and compare API, SQL, lineage/review and exactly one accepted commit.
   Then release the window explicitly. #18/#19/#20 retain broader evaluation.

For command explanations, existing backup/runtime templates and operator health
checks, use `k8s/backend/README.md`. Recheck live state immediately before using
any prepared command; the plan does not certify current shared health.

## Failure and rollback boundary

On failed migration or readiness, keep submissions and workers paused, retain
PostgreSQL data and inspect the captured result. Do not automatically reverse
migrations, restore over the live database or rotate credentials. Retain the
old image/revisions for a deliberate recovery decision. Reverting to an old
coordinator after v2 work has been created requires first reconciling that work;
an image rollback alone cannot make it v2-aware. V2-aware autoscaling is separate
unfinished work: keep scaler writes disabled throughout this rollout.
