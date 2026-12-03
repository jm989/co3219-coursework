"""Synthetic policy, fake Kubernetes transport and real isolated queue verification."""
import copy
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError

import psycopg
from psycopg.rows import dict_row
import pytest
import yaml

from scripts.render_scaler import render
from story_api.scaler import (KubernetesScaleClient, ScaleConflict, acquire_leadership, main,
                              queue_stats, sample, target_name, validate_worker)
from story_api.scaling_policy import (ScalingConfig, ScalingState, QueueStats, decide)
from test_tasks import seed_task, claim, prepare_review, expire


@pytest.fixture(autouse=True)
def clean_queue(admin):
    admin.execute("TRUNCATE storytelling.stories CASCADE")


def policy(queue, *, current=1, available=None, now=60, state=None, settled=True, **config):
    return decide(ScalingConfig(**config), state or ScalingState(0), queue, current,
                  current if available is None else available, now, settled=settled)


def test_pressure_is_capped_and_independent_review_gets_two_identities():
    assert policy(QueueStats(100, 0, 0, 1)).replicas == 2
    assert policy(QueueStats(1, 0, 1, 1), tasks_per_worker=10).replicas == 2
    assert policy(QueueStats(1, 0, 0, 1), tasks_per_worker=10).replicas == 1
    assert policy(QueueStats(1, 0, 0, 31), tasks_per_worker=10).replicas == 2


def test_cooldown_and_sustained_idle_prevent_thrash():
    config, state = ScalingConfig(cooldown=30), ScalingState(0)
    busy, idle = QueueStats(10, 0, 0, 2), QueueStats(0, 0, 0, 0)
    assert decide(config, state, busy, 1, 1, 10).replicas == 1
    assert decide(config, state, busy, 1, 1, 30).replicas == 2
    state.applied(2, 30)
    assert decide(config, state, idle, 2, 2, 40).replicas == 2
    assert decide(config, state, idle, 2, 2, 60).replicas == 2
    assert decide(config, state, idle, 2, 2, 70).replicas == 1
    state.applied(1, 70)
    assert decide(config, state, busy, 1, 1, 80).replicas == 1


def test_active_or_waiting_work_never_downscales_and_capacity_is_respected():
    assert policy(QueueStats(0, 1, 0, 0), current=2).replicas == 2
    assert policy(QueueStats(1, 0, 0, 0), current=2).replicas == 2
    assert policy(QueueStats(9, 0, 0, 4), available=0).reason == "capacity_unready"
    assert policy(QueueStats(9, 0, 0, 4), settled=False).reason == "rollout_unsettled"
    assert policy(QueueStats(1, 0, 0, 0), current=0).replicas == 1
    assert policy(QueueStats(0, 0, 0, 0), current=1, available=0,
                  minimum=2).reason == "capacity_unready"


def test_external_change_and_restart_start_fresh_cooldown():
    state = ScalingState(0, previous_replicas=1)
    assert policy(QueueStats(0, 0, 0, 0), current=2, state=state).reason == "cooldown"
    assert state.last_change == 60
    assert policy(QueueStats(100, 0, 0, 0), now=110, state=ScalingState(100)).reason == "cooldown"


@pytest.mark.parametrize("settings", [dict(minimum=0), dict(maximum=1), dict(maximum=9),
                         dict(minimum=3, maximum=2), dict(cooldown=float("nan")),
                         dict(cooldown=0), dict(tasks_per_worker=0), dict(oldest_threshold=0)])
def test_invalid_policy_cannot_be_enabled(settings):
    with pytest.raises(ValueError):
        ScalingConfig(**settings)


def test_invalid_samples_and_external_overscaling_are_rejected():
    with pytest.raises(ValueError):
        QueueStats(1, 0, 2, 0)
    with pytest.raises(ValueError):
        policy(QueueStats(0, 0, 0, 0), current=3)


def connect(postgres):
    env = postgres["env"]
    return psycopg.connect(host=env["PGHOST"], port=env["PGPORT"], dbname=env["PGDATABASE"],
                           user=env["PGUSER"], password=env["PGPASSWORD"], autocommit=True,
                           row_factory=dict_row)


def test_queue_counts_pending_active_expired_and_independent_reviews(client, admin, postgres):
    with connect(postgres) as db:
        assert queue_stats(db) == QueueStats(0, 0, 0, 0)
        seeded = seed_task(client, admin)
        admin.execute("UPDATE storytelling.tasks SET created_at=clock_timestamp()-interval '40 seconds' WHERE id=%s", (seeded["id"],))
        stats = queue_stats(db)
        assert (stats.pending, stats.leased) == (1, 0) and stats.oldest_seconds >= 40
        task = claim(client).json()
        assert queue_stats(db).leased == 1
        expire(admin, task)
        assert queue_stats(db).pending == 1 and queue_stats(db).leased == 0
        admin.execute("TRUNCATE storytelling.stories CASCADE")
        prepare_review(client, admin)
        assert queue_stats(db).pending_reviews == 1
        assert queue_stats(db).pending == 1  # completed proposal is excluded
        with db.transaction():
            db.execute("SET TRANSACTION READ ONLY")
            with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
                db.execute("UPDATE storytelling.stories SET version=version")


@pytest.mark.parametrize("obsolete", ["stale_story", "stale_task", "terminal_round", "expired_round", "missing_snapshot"])
def test_queue_excludes_obsolete_work(client, admin, postgres, obsolete):
    seeded = seed_task(client, admin)
    if obsolete == "stale_story":
        admin.execute("UPDATE storytelling.stories SET version=version+1")
    elif obsolete == "stale_task":
        admin.execute("UPDATE storytelling.tasks SET base_version=base_version+1")
    elif obsolete == "terminal_round":
        admin.execute("UPDATE storytelling.rounds SET status='failed'")
    elif obsolete == "expired_round":
        admin.execute("UPDATE storytelling.rounds SET created_at=clock_timestamp()-interval '16 minutes'")
    else:
        admin.execute("DELETE FROM storytelling.story_versions")
    with connect(postgres) as db:
        assert queue_stats(db) == QueueStats(0, 0, 0, 0)


def test_leadership_is_exclusive_and_released_on_disconnect(postgres, monkeypatch):
    for key, value in postgres["env"].items():
        monkeypatch.setenv(key, value)
    leader = acquire_leadership("storytelling", "agent-workers")
    assert leader is not None
    try:
        assert acquire_leadership("storytelling", "agent-workers") is None
        assert acquire_leadership("storytelling", "another-workers") is None
    finally:
        leader.close()
    successor = acquire_leadership("storytelling", "agent-workers")
    assert successor is not None
    successor.close()


def worker_deployment():
    return {"metadata": {"uid": "worker-uid", "generation": 1, "resourceVersion": "42"}, "spec": {"replicas": 1,
            "template": {"spec": {"containers": [{"name": "worker",
            "env": [{"name": "WORKER_ID", "valueFrom": {"fieldRef": {"fieldPath": "metadata.uid"}}}],
            "resources": {"requests": {"cpu": "100m", "memory": "64Mi"},
                          "limits": {"cpu": "500m", "memory": "128Mi"}}}]}}},
            "status": {"observedGeneration": 1, "updatedReplicas": 1, "replicas": 1, "availableReplicas": 1}}


def scale_object():
    return {"metadata": {"uid": "worker-uid", "resourceVersion": "42"}, "spec": {"replicas": 1}}


def test_target_validation_prevents_duplicate_identity_and_unbounded_resources():
    deployment, scale = worker_deployment(), scale_object()
    assert validate_worker(deployment, scale) == (1, 1, True)
    deployment["spec"]["template"]["spec"]["containers"][0]["env"][0] = {"name": "WORKER_ID", "value": "shared-id"}
    with pytest.raises(ValueError):
        validate_worker(deployment, scale)
    deployment = worker_deployment()
    del deployment["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]
    with pytest.raises(ValueError):
        validate_worker(deployment, scale)
    scale["metadata"]["uid"] = "replacement-deployment"
    with pytest.raises(ScaleConflict):
        validate_worker(worker_deployment(), scale)


def test_target_template_change_between_deployment_and_scale_reads_is_rejected():
    # A later Scale snapshot must not bless an earlier, now-obsolete safe template.
    scale = scale_object()
    scale["metadata"]["resourceVersion"] = "43"
    with pytest.raises(ScaleConflict):
        validate_worker(worker_deployment(), scale)
    class Kube:
        patches = []
        def deployment(self): return worker_deployment()
        def scale(self): return scale
        def set_replicas(self, *args): self.patches.append(args)
    kube = Kube()
    with pytest.raises(ScaleConflict):
        sample(None, kube, ScalingConfig(), ScalingState(0), 60, apply=True)
    assert not kube.patches


def test_transport_rotates_token_and_uses_atomic_scale_preconditions(tmp_path):
    token = tmp_path / "token"
    token.write_text("first-token")
    calls = []
    def opener(request, **kwargs):
        calls.append((request, kwargs))
        return BytesIO(json.dumps(scale_object()).encode())
    client = KubernetesScaleClient("https://kube.test", "storytelling", "agent-workers", token, object(), opener=opener)
    client.scale()
    token.write_text("rotated-token")
    client.set_replicas(scale_object(), 2)
    first, second = [item[0] for item in calls]
    assert first.get_header("Authorization") == "Bearer first-token"
    assert second.get_header("Authorization") == "Bearer rotated-token"
    assert second.get_method() == "PATCH" and second.full_url.endswith("/agent-workers/scale")
    ops = json.loads(second.data)
    assert ops == [{"op": "test", "path": "/metadata/resourceVersion", "value": "42"},
                   {"op": "test", "path": "/spec/replicas", "value": 1},
                   {"op": "replace", "path": "/spec/replicas", "value": 2}]
    assert second.get_header("Content-type") == "application/json-patch+json"
    assert calls[0][1]["timeout"] == 5 and calls[0][1]["context"] is client.context


@pytest.mark.parametrize("status", [409, 422, 403])
def test_transport_conflicts_and_permissions_fail_without_leaking_body(tmp_path, status):
    token = tmp_path / "token"
    token.write_text("private-token")
    def opener(*args, **kwargs):
        raise HTTPError("https://kube.test", status, "error", {}, BytesIO(b"private-token"))
    client = KubernetesScaleClient("https://kube.test", "storytelling", "agent-workers", token, None, opener=opener)
    with pytest.raises(ScaleConflict if status in (409, 422) else RuntimeError) as error:
        client.set_replicas(scale_object(), 2)
    assert "private-token" not in str(error.value)


def test_controller_observes_by_default_and_records_only_successful_changes(client, admin, postgres):
    for _ in range(3):
        seed_task(client, admin)
    class Kube:
        patches = []
        def deployment(self): return worker_deployment()
        def scale(self): return scale_object()
        def set_replicas(self, obj, replicas): self.patches.append(replicas)
    kube, state = Kube(), ScalingState(0)
    with connect(postgres) as db:
        observed = sample(db, kube, ScalingConfig(), state, 60)
        assert observed["desired"] == 2 and not observed["applied"] and not kube.patches
        with pytest.raises(RuntimeError, match="disabled with the v2 schema"):
            sample(db, kube, ScalingConfig(), state, 60, apply=True)
        assert not kube.patches and state.last_change == 0


def test_renderer_limits_rbac_and_never_enables_writes_implicitly(tmp_path):
    output = render("co3219-story-api:git-reviewed", "agent-workers", tmp_path / "rendered")
    docs = list(yaml.safe_load_all((output / "scaler.yaml").read_text()))
    role = next(r for r in docs if r["kind"] == "Role")
    assert role["rules"] == [
        {"apiGroups": ["apps"], "resources": ["deployments"], "resourceNames": ["agent-workers"], "verbs": ["get"]},
        {"apiGroups": ["apps"], "resources": ["deployments/scale"], "resourceNames": ["agent-workers"], "verbs": ["get", "patch"]}]
    deployment = next(r for r in docs if r["kind"] == "Deployment")
    assert deployment["spec"]["replicas"] == 1 and deployment["spec"]["strategy"]["type"] == "Recreate"
    pod = deployment["spec"]["template"]["spec"]
    assert pod["serviceAccountName"] == "story-worker-scaler" and pod["automountServiceAccountToken"]
    assert pod["nodeSelector"] == {"kubernetes.io/hostname": "cloud1"}
    container = pod["containers"][0]
    assert "--apply" not in container["args"] and container["imagePullPolicy"] == "Never"
    assert container["securityContext"]["readOnlyRootFilesystem"]
    assert container["env"][0]["valueFrom"]["secretKeyRef"] == {"name": "story-api-database", "key": "PGPASSWORD"}
    with pytest.raises(ValueError):
        render("co3219-story-api:git-reviewed", "agent-workers", output)
    for target in ["story-api", "story-coordinator", "postgres", "../worker", "UPPER"]:
        with pytest.raises(ValueError):
            target_name(target)


def test_apply_requires_explicit_pool_bounds_before_connecting_to_cluster(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--target", "agent-workers", "--apply"])
    assert error.value.code == 2
    assert "explicit --min-replicas and --max-replicas" in capsys.readouterr().err


def test_failed_scale_does_not_advance_controller_cooldown(client, admin, postgres, monkeypatch):
    # A proxy emulates the pre-v2 schema while retaining the real queue sample.
    class PreV2DB:
        def __init__(self, db): self.db = db
        def transaction(self): return self.db.transaction()
        def execute(self, query, *args):
            if "to_regclass" in query:
                class Result:
                    def fetchone(self): return {"enabled": False}
                return Result()
            return self.db.execute(query, *args)
    for _ in range(3):
        seed_task(client, admin)
    class Kube:
        def deployment(self): return worker_deployment()
        def scale(self): return scale_object()
        def set_replicas(self, *args): raise ScaleConflict()
    state = ScalingState(0)
    with connect(postgres) as db:
        with pytest.raises(ScaleConflict):
            sample(PreV2DB(db), Kube(), ScalingConfig(), state, 60, apply=True)
    assert state.last_change == 0 and state.previous_replicas == 1


def test_queue_unavailable_never_patches_kubernetes(monkeypatch):
    import story_api.scaler as module
    class Kube:
        calls = 0
        def deployment(self): return worker_deployment()
        def scale(self): return scale_object()
        def set_replicas(self, *args): self.calls += 1
    def unavailable(*args):
        raise psycopg.OperationalError("synthetic authority outage")
    monkeypatch.setattr(module, "queue_stats", unavailable)
    kube = Kube()
    with pytest.raises(psycopg.OperationalError):
        sample(None, kube, ScalingConfig(), ScalingState(0), 60, apply=True)
    assert kube.calls == 0


def test_transport_rejects_oversized_responses(tmp_path):
    token = tmp_path / "token"
    token.write_text("private-token")
    client = KubernetesScaleClient("https://kube.test", "storytelling", "agent-workers", token, None,
                                    opener=lambda *a, **kw: BytesIO(b"x" * (1024 * 1024 + 1)))
    with pytest.raises(ValueError, match="size limit"):
        client.scale()


def test_in_cluster_transport_uses_cluster_ca_and_https(monkeypatch):
    import story_api.scaler as module
    contexts = []
    def tls(*, cafile):
        contexts.append(cafile)
        return object()
    monkeypatch.setattr(module.ssl, "create_default_context", tls)
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.43.0.1")
    client = KubernetesScaleClient.in_cluster("storytelling", "agent-workers")
    assert client.base_url == "https://10.43.0.1:443" and client.context is not None
    assert contexts == ["/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"]
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "https://unexpected-server")
    with pytest.raises(ValueError):
        KubernetesScaleClient.in_cluster("storytelling", "agent-workers")
