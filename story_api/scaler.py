"""Observe by default; explicitly apply bounded changes to one worker Deployment."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import signal
import ssl
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row

from story_api.coordinator import ROUND_TIMEOUT_SECONDS
from story_api.scaling_policy import ScalingConfig, ScalingState, QueueStats, decide

SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
PROTECTED = {"story-api", "story-coordinator", "postgres", "story-worker-scaler"}


def name(value):
    if not re.fullmatch(r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?", value):
        raise ValueError("Use a DNS label of at most 63 characters")
    return value


def target_name(value):
    name(value)
    if value in PROTECTED:
        raise ValueError("The scaler may target only an explicit worker Deployment")
    return value


QUEUE_SQL = """
WITH sample AS (SELECT clock_timestamp() AS now), eligible AS (
 SELECT t.*, sample.now,
        (t.status='pending' OR t.lease_expires_at<=sample.now) AS waiting
 FROM storytelling.tasks t
 JOIN storytelling.rounds r ON r.id=t.round_id
 JOIN storytelling.stories s ON s.id=r.story_id
 JOIN storytelling.story_versions v ON v.story_id=s.id AND v.version=r.base_version
 CROSS JOIN sample
 WHERE r.status IN ('pending','running') AND t.type IN ('propose','review')
   AND t.status IN ('pending','leased')
   AND t.base_version=r.base_version AND r.base_version=s.version
   AND v.content=s.content AND v.facts=s.facts
   AND r.created_at + (%s * interval '1 second') >= sample.now
   AND (t.type='propose' OR EXISTS (
       SELECT 1 FROM storytelling.proposals p
       JOIN storytelling.submissions sub ON sub.id=p.submission_id
       WHERE p.id=t.proposal_id AND p.round_id=r.id))
)
SELECT count(*) FILTER (WHERE waiting)::int AS pending,
       count(*) FILTER (WHERE NOT waiting)::int AS leased,
       count(*) FILTER (WHERE waiting AND type='review')::int AS pending_reviews,
       greatest(0,coalesce(max(extract(epoch FROM now-created_at))
           FILTER (WHERE waiting),0))::float8 AS oldest_seconds
FROM eligible
"""


V2_QUEUE_SQL = """
WITH sample AS (SELECT clock_timestamp() AS now), eligible AS (
 SELECT t.*, sample.now, (t.status='pending' OR t.lease_expires_at<=sample.now) AS waiting
 FROM storytelling.tasks t
 JOIN storytelling.rounds r ON r.id=t.round_id
 JOIN storytelling.stories s ON s.id=r.story_id
 JOIN storytelling.story_versions v ON v.story_id=s.id AND v.version=r.base_version
 CROSS JOIN sample
 WHERE r.workflow='three-role-v2' AND r.status IN ('pending','running')
   AND t.type='v2' AND t.status IN ('pending','leased')
   AND t.base_version=r.base_version AND r.base_version=s.version
   AND v.content=s.content AND v.facts=s.facts AND r.deadline>sample.now
   AND t.required_capability IN (%s, 'synthesize', 'review:candidate')
   AND ((t.status='pending' AND t.attempts<2)
        OR (t.status='leased' AND (t.lease_expires_at>sample.now OR t.attempts<2)))
)
SELECT count(*) FILTER (WHERE waiting)::int AS pending,
       count(*) FILTER (WHERE NOT waiting)::int AS leased,
       count(*) FILTER (WHERE waiting AND required_capability='review:candidate')::int AS pending_reviews,
       greatest(0,coalesce(max(extract(epoch FROM now-created_at)) FILTER (WHERE waiting),0))::float8 AS oldest_seconds
FROM eligible
"""


def queue_stats(db, *, workflow="v1", role=None):
    with db.transaction():
        db.execute("SET TRANSACTION READ ONLY")
        if workflow == "three-role-v2":
            if role != "plot":
                raise ValueError("V2 scaler supports the plot pool only")
            return QueueStats(**db.execute(V2_QUEUE_SQL, ("contribute:" + role,)).fetchone())
        if workflow != "v1":
            raise ValueError("Unsupported workflow")
        return QueueStats(**db.execute(QUEUE_SQL, (ROUND_TIMEOUT_SECONDS,)).fetchone())


def acquire_leadership(namespace, target):
    db = psycopg.connect(autocommit=True, connect_timeout=3, row_factory=dict_row,
                         application_name="co3219-scaler",
                         options="-c statement_timeout=5000 -c lock_timeout=3000")
    try:
        if db.execute("SELECT current_user AS name").fetchone()["name"] != "story_app":
            raise ValueError("Scaler requires the restricted story_app login")
        # One homogeneous global queue is observed, so do not run competing pools.
        locked = db.execute("SELECT pg_try_advisory_lock(321919,hashtext(%s)) AS locked",
                            (namespace,)).fetchone()["locked"]
        if locked:
            return db
    except Exception:
        db.close()
        raise
    db.close()
    return None


class ScaleConflict(Exception):
    pass


class KubernetesUnavailable(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Kubernetes request failed with HTTP {status}")


class KubernetesScaleClient:
    def __init__(self, base_url, namespace, target, token_path, context, *, opener=urlopen):
        self.base_url = base_url.rstrip("/")
        self.path = f"/apis/apps/v1/namespaces/{name(namespace)}/deployments/{target_name(target)}"
        self.token_path = Path(token_path)
        self.context = context
        self.opener = opener

    @classmethod
    def in_cluster(cls, namespace, target):
        host = os.environ["KUBERNETES_SERVICE_HOST"]
        port = int(os.environ.get("KUBERNETES_SERVICE_PORT_HTTPS", "443"))
        if not 1 <= port <= 65535 or not re.fullmatch(r"[a-zA-Z0-9.:_-]+", host):
            raise ValueError("Invalid Kubernetes service address")
        if ":" in host:
            host = "[" + host + "]"
        context = ssl.create_default_context(cafile=str(SERVICE_ACCOUNT / "ca.crt"))
        return cls(f"https://{host}:{port}", namespace, target, SERVICE_ACCOUNT / "token", context)

    def request(self, suffix="", *, patch=None):
        # Re-read projected tokens so rotation does not require restarting the scaler.
        token = self.token_path.read_text().strip()
        if not token:
            raise ValueError("ServiceAccount token is empty")
        headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
        data = None
        if patch is not None:
            data = json.dumps(patch).encode()
            headers["Content-Type"] = "application/json-patch+json"
        req = Request(self.base_url + self.path + suffix, data=data, headers=headers,
                      method="GET" if patch is None else "PATCH")
        try:
            with self.opener(req, timeout=5, context=self.context) as response:
                body = response.read(1024 * 1024 + 1)
                if len(body) > 1024 * 1024:
                    raise ValueError("Kubernetes response exceeds the size limit")
                return json.loads(body)
        except HTTPError as error:
            code = error.code
            error.close()
            if patch is not None and code in (409, 422):
                raise ScaleConflict() from None
            raise KubernetesUnavailable(code) from None

    def deployment(self):
        return self.request()

    def scale(self):
        return self.request("/scale")

    def set_replicas(self, scale, replicas):
        return self.request("/scale", patch=[
            {"op": "test", "path": "/metadata/resourceVersion", "value": scale["metadata"]["resourceVersion"]},
            {"op": "test", "path": "/spec/replicas", "value": scale["spec"]["replicas"]},
            {"op": "replace", "path": "/spec/replicas", "value": replicas},
        ])


def validate_worker(deployment, scale):
    spec = deployment["spec"]
    if (deployment["metadata"]["uid"] != scale["metadata"]["uid"]
            or deployment["metadata"]["resourceVersion"] != scale["metadata"]["resourceVersion"]
            or spec["replicas"] != scale["spec"]["replicas"]):
        raise ScaleConflict()
    containers = spec["template"]["spec"]["containers"]
    identities = [env for c in containers for env in c.get("env", []) if env["name"] == "WORKER_ID"]
    if len(identities) != 1 or identities[0].get("valueFrom", {}).get("fieldRef", {}).get("fieldPath") != "metadata.uid":
        raise ValueError("Workers require WORKER_ID from fieldRef metadata.uid")
    for container in containers:
        for bound in ("requests", "limits"):
            for resource in ("cpu", "memory"):
                quantity = str(container.get("resources", {}).get(bound, {}).get(resource, ""))
                prefix = re.match(r"[0-9]+(?:\.[0-9]+)?", quantity)
                if prefix is None or float(prefix[0]) <= 0:
                    raise ValueError("Worker containers require positive CPU/memory requests and limits")
    status = deployment.get("status", {})
    current = scale["spec"]["replicas"]
    settled = (status.get("observedGeneration", 0) >= deployment["metadata"]["generation"]
               and status.get("updatedReplicas", 0) == current
               and status.get("replicas", 0) <= current)
    return current, status.get("availableReplicas", 0), settled


def worker_role(deployment):
    containers = deployment["spec"]["template"]["spec"]["containers"]
    # Reject envFrom: its contents are not visible in the Deployment snapshot.
    if any(c.get("envFrom") for c in containers):
        raise ValueError("V2 workers require explicit workflow and capabilities")
    values = {}
    identity_container = next(c for c in containers if any(e.get("name") == "WORKER_ID" for e in c.get("env", [])))
    for container in containers:
        for env in container.get("env", []):
            if env.get("name") in ("WORKFLOW", "WORKER_CAPABILITIES"):
                if container is not identity_container:
                    raise ValueError("Workflow and capabilities must belong to the worker container")
                if env["name"] in values or "valueFrom" in env or not isinstance(env.get("value"), str):
                    raise ValueError("V2 workflow and capabilities must be unique literal values")
                values[env["name"]] = env["value"]
    if values.get("WORKFLOW") != "three-role-v2":
        raise ValueError("V2 target must explicitly select three-role-v2")
    caps = [value.strip() for value in values.get("WORKER_CAPABILITIES", "").split(",")]
    if len(caps) != 3 or set(caps) != {"contribute:plot", "synthesize", "review:candidate"}:
        raise ValueError("V2 target must advertise only plot, synthesize and candidate review")
    return "plot"


def sample(db, client, config, state, now, *, apply=False, workflow="v1"):
    deployment, scale = client.deployment(), client.scale()
    current, available, settled = validate_worker(deployment, scale)
    if workflow == "three-role-v2":
        if (config.minimum, config.maximum) != (1, 2):
            raise ValueError("V2 plot pool requires bounds 1..2")
        role = worker_role(deployment)
        queue = queue_stats(db, workflow=workflow, role=role)
    elif workflow == "v1":
        queue = queue_stats(db)
    else:
        raise ValueError("Unsupported workflow")
    decision = decide(config, state, queue, current, available, now, settled=settled)
    result = {"queue": asdict(queue), "current": current, "available": available,
              "desired": decision.replicas, "reason": decision.reason,
              "mode": "apply" if apply else "observe", "applied": False}
    if apply and decision.replicas != current:
        # V2 task/role scheduling is not supported by this scaler. Block all
        # writes once its schema exists, even before the first v2 round.
        if workflow == "v1" and db.execute("SELECT to_regclass('storytelling.v2_results') IS NOT NULL AS enabled").fetchone()["enabled"]:
            raise RuntimeError("Scaler apply is disabled with the v2 schema.")
        # Loss of DB authority/leadership prevents this process from making a write.
        db.execute("SELECT 1")
        client.set_replicas(scale, decision.replicas)
        state.applied(decision.replicas, now)
        result["applied"] = True
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--workflow", choices=["v1", "three-role-v2"], default="v1")
    parser.add_argument("--namespace", default="storytelling")
    parser.add_argument("--min-replicas", type=int)
    parser.add_argument("--max-replicas", type=int)
    parser.add_argument("--tasks-per-worker", type=int, default=1)
    parser.add_argument("--cooldown", type=float, default=60)
    parser.add_argument("--oldest-seconds", type=float, default=30)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--apply", action="store_true", help="Enable writes; otherwise only observe")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    try:
        target_name(args.target)
        name(args.namespace)
        if args.apply and (args.min_replicas is None or args.max_replicas is None):
            raise ValueError("Apply requires explicit --min-replicas and --max-replicas agreed for this pool")
        config = ScalingConfig(1 if args.min_replicas is None else args.min_replicas,
                               2 if args.max_replicas is None else args.max_replicas, args.tasks_per_worker,
                               args.cooldown, args.oldest_seconds)
        if args.workflow == "three-role-v2" and (config.minimum, config.maximum) != (1, 2):
            raise ValueError("V2 plot pool requires bounds 1..2")
        if not 5 <= args.interval <= 60:
            raise ValueError("Sample interval must be between 5 and 60 seconds")
        client = KubernetesScaleClient.in_cluster(args.namespace, args.target)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    db, state = None, None
    try:
        while not stop.is_set():
            try:
                if db is None:
                    db = acquire_leadership(args.namespace, args.target)
                    state = ScalingState(time.monotonic())
                if db is None:
                    result = {"status": "standby", "reason": "another_scaler_holds_lock"}
                else:
                    result = sample(db, client, config, state, time.monotonic(), apply=args.apply, workflow=args.workflow)
            except ScaleConflict:
                result = {"status": "conflict", "applied": False}
            except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError) as error:
                if db is not None:
                    db.close()
                db = None
                result = {"status": "unavailable", "applied": False,
                          "error_type": type(error).__name__}
                if isinstance(error, KubernetesUnavailable):
                    result["http_status"] = error.status
            print(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "target": args.target,
                              **result}), flush=True)
            if args.once:
                return 0 if result.get("status") not in ("unavailable", "conflict") else 1
            stop.wait(args.interval)
    finally:
        if db is not None:
            db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
