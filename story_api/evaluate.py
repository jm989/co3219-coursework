"""Bounded story/round workload measurement. Does not claim tasks or control workers."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

SEED = {"content": "Maya and Leo reach the abandoned station.",
        "facts": ["Both characters are students.", "They need to recover a research drive."]}
PROMPT = "Recover the research drive while preserving the established facts."
TERMINAL = {"completed", "rejected", "stale", "failed"}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class EvaluationError(Exception):
    pass


class HttpFailure(EvaluationError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"http_{status}")


class TransportFailure(EvaluationError):
    pass


@dataclass(frozen=True)
class Config:
    api: str
    label: str
    environment: str
    inference: str
    stories: int = 4
    concurrency: int = 4
    timeout: float = 600
    poll_interval: float = 1
    http_timeout: float = 5
    workers: int | None = None
    model: str = "not_recorded"
    application_commit: str = "not_recorded"
    workflow: str = "v1"

    def __post_init__(self):
        parsed = urlsplit(self.api)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise ValueError("API must be an HTTP(S) origin without credentials, path, query or fragment")
        if not self.label.strip() or len(self.label) > 64 or not self.label.isprintable():
            raise ValueError("Label must contain 1 to 64 printable characters")
        if self.environment not in ("local", "k3s") or self.inference not in ("fixture", "real"):
            raise ValueError("Declare local/k3s environment and fixture/real inference")
        if not 1 <= self.stories <= 100 or not 1 <= self.concurrency <= 16:
            raise ValueError("Require 1..100 stories and 1..16 concurrent cases")
        for value, low, high in [(self.timeout, 0.1, 3600), (self.poll_interval, 0.01, 60),
                                 (self.http_timeout, 0.1, 30)]:
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError("Invalid finite timeout/poll interval")
        if self.workflow not in ("v1", "three-role-v2"):
            raise ValueError("Unsupported workflow")
        if self.workflow == "three-role-v2" and self.workers is not None and self.workers < 3:
            raise ValueError("Declare at least three total workers for v2")
        if self.workers is not None and not 2 <= self.workers <= 1000:
            raise ValueError("Declare total workers >= 2 for independent proposal/review")
        if any(not s.isprintable() or len(s) > 128 for s in (self.model, self.application_commit)):
            raise ValueError("Model/commit metadata must be bounded printable text")


class Recorder:
    def __init__(self, config, output):
        self.path = Path(output)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        run_id = str(uuid4())
        self.data = {"format_version": 1, "run_id": run_id, "created_at": utc(),
                     "operator_declared_context": asdict(config),
                     "context_independently_verified": False,
                     "runner_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     "workflow": ("one proposal/review round per fresh story" if config.workflow == "v1"
                                  else "one three-role-v2 round per fresh story"),
                     "cases": [{"index": i, "outcome": "not_started", "integrity": "not_checked",
                                "round_request_key": f"eval-{run_id}-{i}", "http_responses": {}}
                               for i in range(config.stories)],
                     "http_responses": {"preflight": {}, "workload": {}, "postflight": {}},
                     "resources": [], "summary": None}
        # Reserve output before any HTTP call. An existing run is never overwritten.
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(self.data, file, indent=2)

    def save(self):
        with self.lock:
            fd, temporary = tempfile.mkstemp(prefix=".evaluation-", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w") as file:
                    json.dump(self.data, file, indent=2)
                    file.write("\n")
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temporary, self.path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)

    def update(self, index, **fields):
        with self.lock:
            self.data["cases"][index].update(fields)
            self.save()

    def http(self, index, code, group="preflight"):
        with self.lock:
            group = group if index is None else "workload"
            counts = self.data["http_responses"][group]
            counts[code] = counts.get(code, 0) + 1
            if index is not None:
                counts = self.data["cases"][index]["http_responses"]
                counts[code] = counts.get(code, 0) + 1


class Client:
    def __init__(self, config, recorder):
        self.config, self.recorder = config, recorder

    def request(self, method, path, *, body=None, key=None, index=None, deadline=None, group="preflight"):
        timeout = self.config.http_timeout
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            timeout = min(timeout, remaining)
        headers = {"Accept": "application/json"}
        if key is not None:
            headers["Idempotency-Key"] = key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = Request(self.config.api.rstrip("/") + path, data=data, headers=headers, method=method)
        code = "transport_error"
        try:
            with urlopen(req, timeout=timeout) as response:
                code = str(response.status)
                raw = response.read(1024 * 1024 + 1)
                if len(raw) > 1024 * 1024:
                    raise EvaluationError("response_too_large")
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise EvaluationError("response_not_object")
                return response.status, value
        except HTTPError as error:
            code = str(error.code)
            error.close()
            raise HttpFailure(error.code) from None
        except (URLError, OSError):
            raise TransportFailure("transport_error") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EvaluationError("invalid_json") from None
        finally:
            self.recorder.http(index, code, group)


def uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise EvaluationError("invalid_identifier") from None


def database():
    import psycopg
    db = psycopg.connect(connect_timeout=3, application_name="co3219-evaluation",
                         options="-c statement_timeout=5000 -c lock_timeout=3000")
    try:
        db.read_only = True
        db.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        if db.execute("SELECT current_user").fetchone()[0] != "story_app":
            raise EvaluationError("runtime_login_required")
        return db
    except Exception:
        db.close()
        raise


def verify_database(story, round_result, workflow="v1"):
    sid, rid = story["id"], round_result["id"]
    with database() as db:
        canonical = db.execute("SELECT content,facts,version FROM storytelling.stories WHERE id=%s", (sid,)).fetchone()
        if canonical != (story["content"], story["facts"], story["version"]):
            raise EvaluationError("database_readback_mismatch")
        history = db.execute("SELECT version,round_id,content,facts FROM storytelling.story_versions WHERE story_id=%s ORDER BY version", (sid,)).fetchall()
        committed = sum(1 for _, round_id, _, _ in history if str(round_id) == rid)
        if (not history or history[0][0] != 0 or history[0][2:] != (SEED["content"], SEED["facts"])
                or history[-1][0] != story["version"] or history[-1][2:] != (story["content"], story["facts"])):
            raise EvaluationError("history_content_mismatch")
        if round_result["status"] == "completed":
            if len(history) != 2 or [row[0] for row in history] != [0, 1] or committed != 1:
                raise EvaluationError("history_commit_count_mismatch")
        elif committed:
            raise EvaluationError("unaccepted_round_has_history")
        tasks = db.execute("SELECT id,type,status,attempts,created_at FROM storytelling.tasks WHERE round_id=%s ORDER BY created_at,id", (rid,)).fetchall()
        leases = db.execute("""SELECT l.id,l.task_id,l.worker_id,l.created_at,l.expires_at
            FROM storytelling.task_leases l JOIN storytelling.tasks t ON t.id=l.task_id
            WHERE t.round_id=%s ORDER BY l.created_at,l.id""", (rid,)).fetchall()
        submissions = db.execute("""SELECT sub.id,sub.task_id,sub.worker_id FROM storytelling.submissions sub
            JOIN storytelling.tasks t ON t.id=sub.task_id WHERE t.round_id=%s ORDER BY sub.id""", (rid,)).fetchall()
        if workflow == "three-role-v2":
            return verify_v2(db, story, round_result, history, committed, tasks, leases, submissions)
        reviews = db.execute("""SELECT r.id,writer.worker_id,reviewer.worker_id FROM storytelling.reviews r
            JOIN storytelling.proposals p ON p.id=r.proposal_id
            JOIN storytelling.submissions writer ON writer.id=p.submission_id
            JOIN storytelling.submissions reviewer ON reviewer.id=r.submission_id
            WHERE r.round_id=%s""", (rid,)).fetchall()
        proposal_count = db.execute("SELECT count(*) FROM storytelling.proposals WHERE round_id=%s", (rid,)).fetchone()[0]
        if any(writer == reviewer for _, writer, reviewer in reviews):
            raise EvaluationError("self_review_detected")
        if round_result["status"] == "completed" and (not proposal_count or not reviews or len(submissions) < 2):
            raise EvaluationError("completed_round_missing_agent_records")
        if any(status in ("pending", "leased") for _, _, status, _, _ in tasks):
            raise EvaluationError("terminal_round_has_active_tasks")
        waits = []
        task_records = []
        for tid, kind, status, attempts, created in tasks:
            first = next((l[3] for l in leases if l[1] == tid), None)
            wait = None if first is None else (first - created).total_seconds()
            if wait is not None:
                waits.append(wait)
            task_records.append({"task_id": str(tid), "type": kind, "status": status,
                                 "attempts": attempts, "initial_queue_wait_seconds": wait})
        return {"status": "passed", "history_rows": len(history), "round_commit_rows": committed,
                "proposal_count": proposal_count, "review_count": len(reviews),
                "tasks": task_records,
                "submissions": [{"submission_id": str(s), "task_id": str(t), "worker_id": w} for s, t, w in submissions],
                "leases": [{"lease_id": str(l), "task_id": str(t), "worker_id": w,
                            "created_at": c.isoformat(), "expires_at": e.isoformat()} for l, t, w, c, e in leases],
                "queue_wait_seconds": waits, "clock_anomaly": any(w < 0 for w in waits)}



def verify_v2(db, story, round_result, history, committed, tasks, leases, submissions):
    """Check persisted v2 lineage and budgets using the restricted runtime role."""
    rid = round_result["id"]
    row = db.execute("SELECT workflow FROM storytelling.rounds WHERE id=%s AND story_id=%s", (rid, story["id"])).fetchone()
    if row is None or row[0] != "three-role-v2":
        raise EvaluationError("workflow_mismatch")
    stages = db.execute("SELECT id,stage_key,stage_input FROM storytelling.tasks WHERE round_id=%s", (rid,)).fetchall()
    results = db.execute("SELECT id,task_id,submission_id,stage_key,worker_id,result FROM storytelling.v2_results WHERE round_id=%s", (rid,)).fetchall()
    starts = db.execute("""SELECT gs.lease_id,gs.task_id,gs.worker_id FROM storytelling.v2_generation_starts gs
        JOIN storytelling.tasks t ON t.id=gs.task_id WHERE t.round_id=%s""", (rid,)).fetchall()
    task_map = {tid: (stage, inputs) for tid, stage, inputs in stages}
    result_map = {stage: (result_id, tid, submission_id, worker, value)
                  for result_id, tid, submission_id, stage, worker, value in results}
    task_status = {tid: status for tid, _, status, _, _ in tasks}
    if (len(tasks) > 7 or len(task_map) != len(tasks) or len(result_map) != len(results)
            or any(kind != "v2" or attempts < 0 or attempts > 2 for _, kind, _, attempts, _ in tasks)
            or len(leases) > 14 or len(starts) > 14):
        raise EvaluationError("v2_budget_or_stage_mismatch")
    lease_map = {lid: (tid, worker) for lid, tid, worker, _, _ in leases}
    if (len({lid for lid, _, _ in starts}) != len(starts)
            or any(lease_map.get(lid) != (tid, worker) for lid, tid, worker in starts)
            or any(sum(1 for _, task, _, _, _ in leases if task == tid) != attempts
                   for tid, _, _, attempts, _ in tasks)):
        raise EvaluationError("v2_lease_start_mismatch")
    start_set = {(lid, tid, worker) for lid, tid, worker in starts}
    submitted_leases = db.execute("""SELECT s.lease_id,s.task_id,s.worker_id FROM storytelling.submissions s
        JOIN storytelling.tasks t ON t.id=s.task_id WHERE t.round_id=%s""", (rid,)).fetchall()
    if any(tuple(item) not in start_set for item in submitted_leases):
        raise EvaluationError("v2_submission_without_start")
    submission_map = {sub: (tid, worker) for sub, tid, worker in submissions}
    if (len(results) != len(submissions)
            or any(tid not in task_map or task_map[tid][0] != stage
                   or task_status.get(tid) != "completed"
                   or submission_map.get(sub) != (tid, worker)
                   for _, tid, sub, stage, worker, _ in results)):
        raise EvaluationError("v2_result_mismatch")
    if any(status == "completed" and tid not in {r[1] for r in results} for tid, status in task_status.items()):
        raise EvaluationError("v2_result_mismatch")
    valid_stages = {"contribution:plot", "contribution:character_dialogue", "contribution:continuity",
                    "synthesis", "review:1", "revision:1", "review:2"}
    if any(stage not in valid_stages for stage, _ in task_map.values()):
        raise EvaluationError("v2_stage_mismatch")
    for stage, (_, tid, _, _, value) in result_map.items():
        if stage.startswith("contribution:"):
            if value.get("type") != "contribution" or value.get("role") != stage.split(":", 1)[1]:
                raise EvaluationError("v2_result_type_mismatch")
        elif stage in ("synthesis", "revision:1"):
            if value.get("type") != "candidate":
                raise EvaluationError("v2_result_type_mismatch")
        elif value.get("type") != "review" or value.get("decision") not in ("approve", "reject"):
            raise EvaluationError("v2_result_type_mismatch")
    for stage in ("review:1", "review:2"):
        if stage not in result_map:
            continue
        _, tid, _, reviewer, review = result_map[stage]
        parent = "synthesis" if stage == "review:1" else "revision:1"
        if parent not in result_map:
            raise EvaluationError("v2_candidate_missing")
        candidate_id, _, _, author, _ = result_map[parent]
        inputs = task_map[tid][1]
        if (reviewer == author or review.get("candidate_id") != str(candidate_id)
                or inputs.get("candidate", {}).get("candidate_id") != str(candidate_id)):
            raise EvaluationError("v2_review_lineage_mismatch")
    if "synthesis" in result_map:
        role_stages = ("contribution:plot", "contribution:character_dialogue", "contribution:continuity")
        if not all(stage in result_map for stage in role_stages):
            raise EvaluationError("v2_contribution_lineage_mismatch")
        contribution_values = [{"contribution_id": str(result_map[stage][0]),
                                "role": stage.split(":", 1)[1],
                                "author_worker_id": result_map[stage][3],
                                "text": result_map[stage][4].get("text")}
                               for stage in role_stages]
        for stage in ("synthesis", "review:1", "revision:1", "review:2"):
            if stage in result_map and task_map[result_map[stage][1]][1].get("contributions") != contribution_values:
                raise EvaluationError("v2_contribution_lineage_mismatch")
        contribution_ids = [item["contribution_id"] for item in contribution_values]
        for review_stage, parent_stage in (("review:1", "synthesis"), ("review:2", "revision:1")):
            if review_stage not in result_map:
                continue
            candidate = result_map[parent_stage]
            value = candidate[4]
            expected = {"candidate_id": str(candidate[0]), "author_worker_id": candidate[3],
                        "parent_candidate_id": value.get("parent_candidate_id"),
                        "feedback_review_id": value.get("feedback_review_id"),
                        "contribution_ids": contribution_ids, "text": value.get("text")}
            if task_map[result_map[review_stage][1]][1].get("candidate") != expected:
                raise EvaluationError("v2_candidate_lineage_mismatch")
        if "revision:1" in result_map:
            inputs = task_map[result_map["revision:1"][1]][1]
            first = result_map["synthesis"]
            expected = {"candidate_id": str(first[0]), "author_worker_id": first[3],
                        "parent_candidate_id": None, "feedback_review_id": None,
                        "contribution_ids": contribution_ids, "text": first[4].get("text")}
            if inputs.get("candidate") != expected:
                raise EvaluationError("v2_candidate_lineage_mismatch")
    if "revision:1" in result_map:
        if "synthesis" not in result_map or "review:1" not in result_map:
            raise EvaluationError("v2_revision_lineage_mismatch")
        _, tid, _, _, revision = result_map["revision:1"]
        first, review = result_map["synthesis"], result_map["review:1"]
        if (review[4].get("decision") != "reject"
                or revision.get("parent_candidate_id") != str(first[0])
                or revision.get("feedback_review_id") != str(review[0])
                or task_map[tid][1].get("feedback") != {
                    "review_id": str(review[0]), "candidate_id": str(first[0]),
                    "reviewer_worker_id": review[3], "decision": review[4].get("decision"),
                    "reason": review[4].get("reason"),
                    "reviewer_contribution_roles": [c["role"] for c in contribution_values if c["author_worker_id"] == review[3]]}):
            raise EvaluationError("v2_revision_lineage_mismatch")
    if any(status in ("pending", "leased") for _, _, status, _, _ in tasks):
        raise EvaluationError("terminal_round_has_active_tasks")
    if round_result["status"] == "completed":
        required = {"contribution:plot", "contribution:character_dialogue", "contribution:continuity", "synthesis", "review:1"}
        if not required.issubset(result_map):
            raise EvaluationError("completed_round_missing_agent_records")
        first_review = result_map["review:1"][4]
        selected = "synthesis" if first_review.get("decision") == "approve" else "revision:1"
        review_stage = "review:1" if selected == "synthesis" else "review:2"
        expected = required if selected == "synthesis" else required | {"revision:1", "review:2"}
        if set(result_map) != expected or selected not in result_map or review_stage not in result_map or result_map[review_stage][4].get("decision") != "approve":
            raise EvaluationError("v2_approval_missing")
        candidate_text = result_map[selected][4].get("text")
        if story["content"] != SEED["content"] + "\n\n" + str(candidate_text):
            raise EvaluationError("v2_canonical_candidate_mismatch")
    if round_result["status"] == "rejected" and ("review:2" not in result_map or result_map["review:2"][4].get("decision") != "reject"):
        raise EvaluationError("v2_rejection_missing")
    waits = []
    task_records = []
    for tid, kind, status, attempts, created in tasks:
        first = next((l[3] for l in leases if l[1] == tid), None)
        wait = None if first is None else (first - created).total_seconds()
        if wait is not None: waits.append(wait)
        task_records.append({"task_id": str(tid), "type": kind, "stage_key": task_map[tid][0],
                             "status": status, "attempts": attempts, "initial_queue_wait_seconds": wait})
    return {"status": "passed", "workflow": "three-role-v2", "history_rows": len(history),
            "round_commit_rows": committed, "tasks": task_records, "result_count": len(results),
            "generation_start_count": len(starts), "model_calls_independently_verified": False,
            "submissions": [{"submission_id": str(s), "task_id": str(t), "worker_id": w} for s, t, w in submissions],
            "leases": [{"lease_id": str(l), "task_id": str(t), "worker_id": w,
                        "created_at": c.isoformat(), "expires_at": e.isoformat()} for l, t, w, c, e in leases],
            "queue_wait_seconds": waits, "clock_anomaly": any(w < 0 for w in waits)}

def transient(error):
    return isinstance(error, TransportFailure) or (isinstance(error, HttpFailure) and
                                                  (error.status >= 500 or error.status in (408, 429)))


def case(config, recorder, client, index, stop, verify_db):
    start = time.monotonic()
    deadline = start + config.timeout
    stage = "story_creation"
    terminal_at = None
    result = {"started_at": utc(), "outcome": "running", "integrity": "not_checked"}
    recorder.update(index, **result)

    def check():
        if stop.is_set():
            raise InterruptedError()
        if time.monotonic() >= deadline:
            raise TimeoutError()

    def wait():
        stop.wait(min(config.poll_interval, max(0, deadline - time.monotonic())))
        check()

    try:
        check()
        payload = {"title": f"{config.label} / {recorder.data['run_id'][:8]} / {index}", **SEED}
        # Story creation has no idempotency guarantee: deliberately no retry.
        status, created = client.request("POST", "/api/stories", body=payload, index=index, deadline=deadline)
        result["story_id"] = uuid(created.get("id"))
        recorder.update(index, **result)
        if status != 201 or any(created.get(k) != v for k, v in payload.items()) or created.get("version") != 0:
            raise EvaluationError("unexpected_initial_story")
        stage = "round_submission"
        path = f"/api/stories/{result['story_id']}/rounds"
        key = recorder.data["cases"][index]["round_request_key"]
        submitted = time.monotonic()
        result["round_submission_started_at"] = utc()
        recorder.update(index, **result)
        round_payload = {"prompt": PROMPT}
        if config.workflow == "three-role-v2":
            round_payload["workflow"] = config.workflow
        for attempt in range(1, 4):
            check()
            result["round_submission_attempts"] = attempt
            recorder.update(index, **result)
            try:
                status, receipt = client.request("POST", path, body=round_payload, key=key,
                                                 index=index, deadline=deadline)
                break
            except EvaluationError as error:
                if not isinstance(error, HttpFailure) or transient(error):
                    result["write_outcome_unknown"] = True
                    recorder.update(index, **result)
                if not transient(error) or attempt == 3:
                    raise
                wait()
        result["round_id"] = uuid(receipt.get("id"))
        result["round_submission_attempts"] = attempt
        recorder.update(index, **result)
        if status != 202:
            raise EvaluationError("unexpected_round_receipt")
        result["write_outcome_unknown"] = False
        recorder.update(index, **result)
        stage = "round_polling"
        while True:
            check()
            try:
                status, round_result = client.request("GET", path + "/" + result["round_id"], index=index, deadline=deadline)
            except EvaluationError as error:
                if not transient(error):
                    raise
                wait()
                continue
            if (status != 200 or round_result.get("id") != result["round_id"]
                    or round_result.get("story_id") != result["story_id"] or round_result.get("base_version") != 0):
                raise EvaluationError("unexpected_round_snapshot")
            outcome = round_result.get("status")
            if outcome in TERMINAL:
                terminal_at = time.monotonic()
                result.update(outcome=outcome, round_latency_seconds=terminal_at - submitted,
                              terminal_observed_at=utc())
                recorder.update(index, **result)
                break
            if outcome not in ("queued", "running"):
                raise EvaluationError("unknown_round_status")
            wait()
        stage = "integrity_verification"
        status, saved = client.request("GET", f"/api/stories/{result['story_id']}", index=index, deadline=deadline)
        if status != 200 or saved.get("id") != result["story_id"]:
            raise EvaluationError("unexpected_story_readback")
        events = round_result.get("events", [])
        commits = sum(1 for event in events if event.get("kind") == "round_committed")
        if outcome == "completed":
            if (saved.get("version") != 1 or round_result.get("version") != 1 or commits != 1
                    or saved.get("facts") != SEED["facts"] or not isinstance(saved.get("content"), str)
                    or not saved["content"].startswith(SEED["content"] + "\n\n")
                    or len(saved["content"]) <= len(SEED["content"]) + 2):
                raise EvaluationError("accepted_story_integrity_failed")
        elif (commits or saved.get("version") != 0 or saved.get("content") != SEED["content"]
              or saved.get("facts") != SEED["facts"]):
            raise EvaluationError("unaccepted_round_changed_story")
        result["events"] = [{"event_id": e.get("id"), "kind": e.get("kind"),
                             "created_at": e.get("created_at")} for e in events]
        result["final_version"] = saved.get("version")
        result["story_content_sha256"] = hashlib.sha256(saved["content"].encode()).hexdigest()
        try:
            result["server_round_seconds"] = (datetime.fromisoformat(round_result["finished_at"].replace("Z", "+00:00"))
                                               - datetime.fromisoformat(round_result["created_at"].replace("Z", "+00:00"))).total_seconds()
        except (KeyError, TypeError, ValueError):
            result["server_round_seconds"] = None
        if verify_db:
            result["database"] = (verify_database(saved, round_result) if config.workflow == "v1"
                                  else verify_database(saved, round_result, workflow=config.workflow))
        else:
            result["database"] = {"status": "not_requested"}
        result["integrity"] = "passed"
    except InterruptedError:
        if terminal_at is not None:
            result.update(integrity="failed", integrity_error="interrupted")
        else:
            result.update(outcome="interrupted", error_stage=stage,
                          write_outcome_unknown=stage == "round_submission" and "round_id" not in result)
    except TimeoutError:
        if terminal_at is not None:
            result.update(integrity="failed", integrity_error="timeout")
        else:
            result.update(outcome="timeout", error_stage=stage,
                          write_outcome_unknown=stage == "round_submission" and "round_id" not in result)
    except Exception as error:
        # Never serialize upstream response bodies or driver diagnostics/credentials.
        code = str(error) if isinstance(error, EvaluationError) else type(error).__name__
        if terminal_at is not None:
            result.update(integrity="failed", integrity_error=code)
        else:
            unknown = result.get("write_outcome_unknown", False) or (stage in ("story_creation", "round_submission")
                       and (not isinstance(error, HttpFailure) or transient(error)))
            result.update(outcome="request_failed", error_stage=stage, error=code,
                          write_outcome_unknown=unknown)
    finally:
        result.update(finished_at=utc(), case_latency_seconds=time.monotonic() - start)
        recorder.update(index, **result)


def statistics(values):
    values = sorted(v for v in values if v is not None and math.isfinite(v) and v >= 0)
    if not values:
        return None
    return {"count": len(values), "min": values[0], "max": values[-1], "mean": sum(values) / len(values),
            "p50": values[math.ceil(0.5 * len(values)) - 1], "p95": values[math.ceil(0.95 * len(values)) - 1],
            "percentile_method": "nearest_rank"}


def summarize(data, elapsed):
    cases = data["cases"]
    successes = [c for c in cases if c["outcome"] == "completed" and c["integrity"] == "passed"]
    completed = sum(c["outcome"] == "completed" for c in cases)
    return {"requested_cases": len(cases), "attempted_cases": sum("started_at" in c for c in cases),
            "outcomes": dict(Counter(c["outcome"] for c in cases)),
            "integrity": dict(Counter(c["integrity"] for c in cases)),
            "completed_rounds": completed, "successful_rounds": len(successes),
            "workload_wall_seconds": elapsed,
            "completed_rounds_per_second": completed / elapsed if elapsed > 0 else None,
            "successful_rounds_per_second": len(successes) / elapsed if elapsed > 0 else None,
            "workload_http_requests": sum(data["http_responses"]["workload"].values()),
            "round_latency_seconds": statistics([c.get("round_latency_seconds") for c in successes]),
            "server_round_seconds": statistics([c.get("server_round_seconds") for c in successes]),
            "initial_task_queue_wait_seconds": statistics([v for c in cases for v in c.get("database", {}).get("queue_wait_seconds", [])]),
            "sql_verified_cases": sum(c.get("database", {}).get("status") == "passed" for c in cases),
            "timeouts_do_not_cancel_server_work": True}


class Resources:
    def __init__(self, mode, interval, recorder, *, runner=subprocess.run):
        self.prefix = ["kubectl"] if mode == "kubectl" else ["sudo", "-n", "k3s", "kubectl"]
        self.interval, self.recorder, self.runner = interval, recorder, runner
        self.stop = threading.Event()
        self.thread = None
        self.bytes_recorded = 0

    def capture(self, phase):
        item = {"phase": phase, "started_at": utc(), "checks": {}}
        for key, args in [("objects", ["get", "pods,deployments", "-n", "storytelling", "-o", "json"]),
                          ("pod_cpu_memory", ["top", "pods", "-n", "storytelling", "--containers"]),
                          ("node_cpu_memory", ["top", "nodes"])]:
            try:
                result = self.runner(self.prefix + ["--request-timeout=4s"] + args, capture_output=True, text=True, timeout=6)
                if result.returncode:
                    item["checks"][key] = {"status": "unavailable", "exit_code": result.returncode}
                elif len(result.stdout) > 1024 * 1024:
                    item["checks"][key] = {"status": "response_too_large"}
                elif key != "objects":
                    item["checks"][key] = {"status": "ok", "text": result.stdout[:8192],
                                           "truncated": len(result.stdout) > 8192}
                else:
                    objects = json.loads(result.stdout)["items"]
                    safe = []
                    for obj in objects:
                        meta, spec, status = obj["metadata"], obj.get("spec", {}), obj.get("status", {})
                        containers = spec.get("containers", spec.get("template", {}).get("spec", {}).get("containers", []))
                        safe.append({"kind": obj["kind"], "name": meta["name"], "uid": meta.get("uid"),
                                     "node": spec.get("nodeName"), "replicas": spec.get("replicas"),
                                     "ready_replicas": status.get("readyReplicas"), "phase": status.get("phase"),
                                     "containers": [{k: c[k] for k in ("name", "image", "resources") if k in c} for c in containers],
                                     "runtime": [{k: c[k] for k in ("name", "imageID", "ready", "restartCount") if k in c}
                                                 for c in status.get("containerStatuses", [])]})
                    item["checks"][key] = {"status": "ok", "objects": safe}
            except Exception as error:
                item["checks"][key] = {"status": "unavailable", "error_type": type(error).__name__}
        item["finished_at"] = utc()
        with self.recorder.lock:
            size = len(json.dumps(item).encode())
            if self.bytes_recorded + size <= 4 * 1024 * 1024:
                self.recorder.data["resources"].append(item)
                self.bytes_recorded += size
            else:
                self.recorder.data["resource_samples_truncated"] = True
            self.recorder.save()

    def start(self):
        def loop():
            while not self.stop.wait(self.interval):
                self.capture("during")
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()

    def finish(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()


def evaluate(config, output, *, verify_db=False, metrics="none", metrics_interval=10, stop=None):
    if metrics not in ("none", "kubectl", "k3s") or not math.isfinite(metrics_interval) or not 2 <= metrics_interval <= 60:
        raise ValueError("Invalid resource collection settings")
    recorder = Recorder(config, output)
    recorder.data["database_verification_requested"] = verify_db
    recorder.data["resource_collection_mode"] = metrics
    recorder.save()
    stop = stop or threading.Event()
    client = Client(config, recorder)
    resources = None if metrics == "none" else Resources(metrics, metrics_interval, recorder)
    elapsed = 0
    try:
        status, ready = client.request("GET", "/ready")
        if status != 200 or ready.get("status") != "ready":
            raise EvaluationError("api_not_ready")
        recorder.data["preflight_api"] = {"status": "ready", "checked_at": utc()}
        if verify_db:
            with database() as db:
                if config.workflow == "three-role-v2":
                    for query in ("SELECT workflow FROM storytelling.rounds LIMIT 0",
                                  "SELECT stage_key,stage_input FROM storytelling.tasks LIMIT 0",
                                  "SELECT lease_id,task_id,worker_id FROM storytelling.v2_generation_starts LIMIT 0",
                                  "SELECT id,task_id,submission_id,stage_key,worker_id,result FROM storytelling.v2_results LIMIT 0"):
                        db.execute(query)
        if resources:
            resources.capture("before")
        recorder.data["workload_started_at"] = utc()
        recorder.save()
        started = time.monotonic()
        if resources:
            resources.start()
        with ThreadPoolExecutor(max_workers=config.concurrency) as executor:
            futures = [executor.submit(case, config, recorder, client, i, stop, verify_db) for i in range(config.stories)]
            for future in as_completed(futures):
                future.result()
        elapsed = time.monotonic() - started
        with recorder.lock:
            recorder.data["workload_finished_at"] = utc()
    except Exception as error:
        with recorder.lock:
            recorder.data["run_error"] = str(error) if isinstance(error, EvaluationError) else type(error).__name__
    finally:
        if resources:
            resources.finish()
        if "workload_started_at" in recorder.data:
            try:
                status, ready = client.request("GET", "/ready", group="postflight")
                recorder.data["postflight_api"] = {"status": "ready" if status == 200 and ready.get("status") == "ready" else "not_ready",
                                                    "checked_at": utc()}
            except Exception as error:
                recorder.data["postflight_api"] = {"status": "unavailable", "error_type": type(error).__name__, "checked_at": utc()}
        if resources:
            resources.capture("after")
        recorder.data["summary"] = summarize(recorder.data, elapsed)
        recorder.data["finished_at"] = utc()
        recorder.save()
    return recorder.data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True)
    parser.add_argument("--workflow", choices=("v1", "three-role-v2"), default="v1")
    parser.add_argument("--output", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--environment", choices=("local", "k3s"), required=True)
    parser.add_argument("--inference", choices=("fixture", "real"), required=True)
    parser.add_argument("--stories", type=int, default=4)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--poll-interval", type=float, default=1)
    parser.add_argument("--http-timeout", type=float, default=5)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--model", default="not_recorded")
    parser.add_argument("--application-commit", default="not_recorded")
    parser.add_argument("--verify-db", action="store_true")
    parser.add_argument("--metrics", choices=("none", "kubectl", "k3s"), default="none")
    parser.add_argument("--metrics-interval", type=float, default=10)
    args = parser.parse_args(argv)
    try:
        config = Config(args.api, args.label, args.environment, args.inference, args.stories,
                        args.concurrency, args.timeout, args.poll_interval, args.http_timeout,
                        args.workers, args.model, args.application_commit, args.workflow)
        stop = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        result = evaluate(config, args.output, verify_db=args.verify_db, metrics=args.metrics,
                          metrics_interval=args.metrics_interval, stop=stop)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps({"run_id": result["run_id"], "evidence_file": str(Path(args.output)),
                      "run_error": result.get("run_error"), **result["summary"]}, indent=2))
    if stop.is_set():
        return 130
    return 0 if result["summary"]["successful_rounds"] == config.stories else 1


if __name__ == "__main__":
    raise SystemExit(main())
