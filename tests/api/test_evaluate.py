"""Measurement against isolated PostgreSQL, HTTP and fixed-response agents."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from story_api import evaluate as ev
from worker.task_api import TaskApi
from worker.task_result import build_task_result

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def clean(admin):
    admin.execute("TRUNCATE storytelling.stories CASCADE")


@pytest.fixture
def config(client):
    return ev.Config(str(client.base_url), "runner-test", "local", "fixture", stories=3,
                     concurrency=3, timeout=15, poll_interval=.02, workers=2)


@contextmanager
def workers(client, postgres, approve=True):
    stop = threading.Event()
    proc = subprocess.Popen([sys.executable, "-m", "story_api.coordinator", "--interval", ".05"],
                            cwd=ROOT, env=postgres["env"] | {"PYTHONPATH": str(ROOT)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def work(name):
        api = TaskApi(str(client.base_url), name)
        while not stop.is_set():
            task = api.claim()
            if task:
                def generate(_):
                    if task["type"] == "propose":
                        return json.dumps({"continuation": "They recover the drive from the server room.", "rationale": "Retrieval goal."})
                    return json.dumps({"verdict": "accept" if approve else "revise", "rationale": "Fixture review."})
                api.submit(task["task_id"], build_task_result(task, name, generate))
            stop.wait(.01)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(work, name) for name in ("fixture-a", "fixture-b")]
        try:
            yield
        finally:
            stop.set()
            for future in futures:
                future.result(timeout=10)
            proc.terminate()
            proc.wait(timeout=10)


def database_env(monkeypatch, postgres):
    for key, value in postgres["env"].items():
        if key.startswith("PG"):
            monkeypatch.setenv(key, value)


def test_concurrent_rounds_sql_evidence(config, client, postgres, admin, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    output = tmp_path / "evidence.json"
    with workers(client, postgres):
        result = ev.evaluate(config, output, verify_db=True)
    assert result["summary"]["successful_rounds"] == 3, result
    assert result["summary"]["sql_verified_cases"] == 3
    assert result["summary"]["initial_task_queue_wait_seconds"]["count"] == 6
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions").fetchone()[0] == 6
    assert result["summary"]["successful_rounds_per_second"] == 3 / result["summary"]["workload_wall_seconds"]
    assert all(c["database"]["round_commit_rows"] == 1 and len(c["database"]["leases"]) == 2 for c in result["cases"])
    assert json.loads(output.read_text()) == result
    assert output.stat().st_mode & 0o777 == 0o600
    assert postgres["env"]["PGPASSWORD"] not in output.read_text()
    # Opt-in local artifact used for reproducible handover, never a deployed result.
    if os.environ.get("EVALUATION_FIXTURE_OUTPUT"):
        Path(os.environ["EVALUATION_FIXTURE_OUTPUT"]).write_text(output.read_text())


def test_rejected_proposal_remains_rejected(config, client, postgres, tmp_path):
    with workers(client, postgres, approve=False):
        result = ev.evaluate(replace(config, stories=1), tmp_path / "rejected.json")
    assert result["summary"]["outcomes"] == {"rejected": 1}
    assert result["summary"]["successful_rounds"] == 0
    assert result["cases"][0]["final_version"] == 0
    assert result["cases"][0]["database"]["status"] == "not_requested"


def test_timeout_retains_ids_without_cancelling_round(config, admin, tmp_path):
    result = ev.evaluate(replace(config, stories=1, timeout=.15), tmp_path / "timeout.json")
    case = result["cases"][0]
    assert case["outcome"] == "timeout" and case["story_id"] and case["round_id"]
    assert admin.execute("SELECT status FROM storytelling.rounds WHERE id=%s", (case["round_id"],)).fetchone()[0] == "pending"
    assert result["summary"]["round_latency_seconds"] is None


def test_lost_story_ack_is_never_retried(config, admin, monkeypatch, tmp_path):
    original = ev.Client.request
    calls = []
    def request(self, method, path, **kwargs):
        result = original(self, method, path, **kwargs)
        if method == "POST" and path == "/api/stories":
            calls.append(path)
            raise ev.TransportFailure("transport_error")
        return result
    monkeypatch.setattr(ev.Client, "request", request)
    result = ev.evaluate(replace(config, stories=1), tmp_path / "lost-story.json")
    assert len(calls) == 1
    assert admin.execute("SELECT count(*) FROM storytelling.stories").fetchone()[0] == 1
    assert result["cases"][0]["write_outcome_unknown"] is True
    assert result["cases"][0]["outcome"] == "request_failed"


def test_lost_round_ack_reuses_key_and_payload(config, client, postgres, admin, monkeypatch, tmp_path):
    original = ev.Client.request
    submissions = []
    def request(self, method, path, **kwargs):
        result = original(self, method, path, **kwargs)
        if method == "POST" and path.endswith("/rounds"):
            submissions.append((kwargs["key"], kwargs["body"]))
            if len(submissions) == 1:
                raise ev.TransportFailure("transport_error")
        return result
    monkeypatch.setattr(ev.Client, "request", request)
    with workers(client, postgres):
        result = ev.evaluate(replace(config, stories=1), tmp_path / "lost-round.json")
    assert result["summary"]["successful_rounds"] == 1
    assert len(submissions) == 2 and submissions[0] == submissions[1]
    assert admin.execute("SELECT count(*) FROM storytelling.rounds").fetchone()[0] == 1
    assert result["cases"][0]["round_submission_attempts"] == 2


def test_round_ack_timeout_is_marked_uncertain(config, monkeypatch, tmp_path):
    original = ev.Client.request
    def request(self, method, path, **kwargs):
        result = original(self, method, path, **kwargs)
        if method == "POST" and path.endswith("/rounds"):
            raise ev.TransportFailure("transport_error")
        return result
    monkeypatch.setattr(ev.Client, "request", request)
    result = ev.evaluate(replace(config, stories=1, timeout=.1, poll_interval=.2), tmp_path / "uncertain.json")
    assert result["cases"][0]["outcome"] == "timeout"
    assert result["cases"][0]["write_outcome_unknown"] is True


def test_existing_file_and_credentials_refused_before_http(config, monkeypatch, tmp_path):
    output = tmp_path / "existing.json"
    output.write_text("preserved")
    monkeypatch.setattr(ev.Client, "request", lambda *a, **k: pytest.fail("HTTP must not start"))
    with pytest.raises(FileExistsError):
        ev.evaluate(config, output)
    assert output.read_text() == "preserved"
    with pytest.raises(ValueError):
        replace(config, api="http://user:password@localhost:8000")
    with pytest.raises(ValueError):
        replace(config, workers=1)


def test_database_role_failure_stops_before_writes(config, postgres, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    monkeypatch.setenv("PGUSER", postgres["admin"]["user"])
    result = ev.evaluate(config, tmp_path / "wrong-role.json", verify_db=True)
    assert result["run_error"] == "runtime_login_required"
    assert result["summary"]["attempted_cases"] == 0
    assert result["summary"]["workload_http_requests"] == 0


def test_metrics_redacts_pod_secrets_and_reports_unavailable(config, tmp_path):
    recorder = ev.Recorder(config, tmp_path / "resources.json")
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        if "get" in args:
            value = {"items": [{"kind": "Pod", "metadata": {"name": "worker", "annotations": {"private": "SECRET"}},
                                "spec": {"nodeName": "cloud3", "containers": [{"name": "worker", "image": "worker:fixed",
                                "env": [{"value": "SECRET"}], "args": ["SECRET"], "resources": {"requests": {"cpu": "25m"}}}]},
                                "status": {"phase": "Running"}}]}
            return SimpleNamespace(returncode=0, stdout=json.dumps(value))
        return SimpleNamespace(returncode=1, stdout="", stderr="SECRET")
    resources = ev.Resources("k3s", 10, recorder, runner=run)
    resources.capture("before")
    assert "SECRET" not in recorder.path.read_text()
    assert all(args[:4] == ["sudo", "-n", "k3s", "kubectl"] for args in calls)
    assert recorder.data["resources"][0]["checks"]["pod_cpu_memory"]["status"] == "unavailable"
    resources.bytes_recorded = 4 * 1024 * 1024
    resources.capture("during")
    assert recorder.data["resource_samples_truncated"] is True
    assert len(recorder.data["resources"]) == 1


def test_summary_excludes_preflight_and_retains_failures():
    result = ev.summarize({"cases": [{"outcome": "completed", "integrity": "passed", "round_latency_seconds": 2},
                                   {"outcome": "timeout", "integrity": "not_checked"}],
                           "http_responses": {"preflight": {"200": 1}, "workload": {"200": 8, "503": 1}}}, 4)
    assert result["successful_rounds_per_second"] == .25
    assert result["outcomes"] == {"completed": 1, "timeout": 1}
    assert result["workload_http_requests"] == 9
    assert result["round_latency_seconds"]["count"] == 1
    assert result["initial_task_queue_wait_seconds"] is None
    assert ev.statistics([None, -1, float("nan")]) is None


def test_stopped_run_is_retained(config, tmp_path):
    stop = threading.Event()
    stop.set()
    result = ev.evaluate(config, tmp_path / "stopped.json", stop=stop)
    assert result["summary"]["outcomes"] == {"interrupted": 3}
    assert result["summary"]["successful_rounds"] == 0


def test_transient_poll_failure_recovers(config, client, postgres, monkeypatch, tmp_path):
    original = ev.Client.request
    failed = []
    def request(self, method, path, **kwargs):
        if method == "GET" and "/rounds/" in path and not failed:
            failed.append(True)
            raise ev.HttpFailure(503)
        return original(self, method, path, **kwargs)
    monkeypatch.setattr(ev.Client, "request", request)
    with workers(client, postgres):
        result = ev.evaluate(replace(config, stories=1), tmp_path / "poll.json")
    assert failed and result["summary"]["successful_rounds"] == 1


def test_changed_history_is_reported_as_integrity_failure(config, client, postgres, admin, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    original = ev.verify_database
    def verify(story, round_result):
        admin.execute("UPDATE storytelling.story_versions SET content='corrupted' WHERE round_id=%s", (round_result["id"],))
        return original(story, round_result)
    monkeypatch.setattr(ev, "verify_database", verify)
    with workers(client, postgres):
        result = ev.evaluate(replace(config, stories=1), tmp_path / "corrupt.json", verify_db=True)
    assert result["summary"]["completed_rounds"] == 1
    assert result["summary"]["successful_rounds"] == 0
    assert result["cases"][0]["integrity_error"] == "history_content_mismatch"


def test_permanent_round_error_has_no_retry(config, monkeypatch, tmp_path):
    original = ev.Client.request
    attempts = []
    def request(self, method, path, **kwargs):
        if method == "POST" and path.endswith("/rounds"):
            attempts.append(True)
            raise ev.HttpFailure(409)
        return original(self, method, path, **kwargs)
    monkeypatch.setattr(ev.Client, "request", request)
    result = ev.evaluate(replace(config, stories=1), tmp_path / "conflict.json")
    assert len(attempts) == 1
    assert result["cases"][0]["error"] == "http_409"


def test_invalid_response_is_sanitized(config, monkeypatch, tmp_path):
    class Response:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, size):
            return b'SECRET-not-json'
    monkeypatch.setattr(ev, "urlopen", lambda *a, **k: Response())
    output = tmp_path / "invalid.json"
    result = ev.evaluate(config, output)
    assert result["run_error"] == "invalid_json"
    assert "SECRET" not in output.read_text()
    assert result["summary"]["attempted_cases"] == 0


@pytest.mark.parametrize("stage", ["story", "round"])
def test_malformed_write_ack_remains_uncertain(config, admin, monkeypatch, tmp_path, stage):
    original = ev.Client.request
    def request(self, method, path, **kwargs):
        result = original(self, method, path, **kwargs)
        if method == "POST" and ((stage == "story" and path == "/api/stories") or
                                 (stage == "round" and path.endswith("/rounds"))):
            return result[0], {"id": "invalid-id"}
        return result
    monkeypatch.setattr(ev.Client, "request", request)
    result = ev.evaluate(replace(config, stories=1), tmp_path / "malformed-write.json")
    assert result["cases"][0]["write_outcome_unknown"] is True
    assert result["cases"][0]["error"] == "invalid_identifier"
    assert admin.execute("SELECT count(*) FROM storytelling.stories").fetchone()[0] == 1


@pytest.mark.parametrize("error, code", [(TimeoutError, "timeout"), (InterruptedError, "interrupted")])
def test_integrity_timeout_retains_observed_completion(config, client, postgres, monkeypatch, tmp_path, error, code):
    original = ev.Client.request
    def request(self, method, path, **kwargs):
        if method == "GET" and path.startswith("/api/stories/") and "/rounds/" not in path:
            raise error()
        return original(self, method, path, **kwargs)
    monkeypatch.setattr(ev.Client, "request", request)
    with workers(client, postgres):
        result = ev.evaluate(replace(config, stories=1), tmp_path / "integrity-timeout.json")
    assert result["summary"]["completed_rounds"] == 1
    assert result["summary"]["successful_rounds"] == 0
    assert result["cases"][0]["integrity"] == "failed"
    assert result["cases"][0]["integrity_error"] == code


def test_ambiguous_first_round_then_permanent_error_preserves_uncertainty(config, admin, monkeypatch, tmp_path):
    original = ev.Client.request
    attempts = []
    def request(self, method, path, **kwargs):
        if method == "POST" and path.endswith("/rounds"):
            attempts.append(True)
            if len(attempts) == 1:
                original(self, method, path, **kwargs)
                raise ev.TransportFailure("transport_error")
            raise ev.HttpFailure(403)
        return original(self, method, path, **kwargs)
    monkeypatch.setattr(ev.Client, "request", request)
    result = ev.evaluate(replace(config, stories=1), tmp_path / "ambiguous-then-denied.json")
    assert len(attempts) == 2
    assert result["cases"][0]["write_outcome_unknown"] is True
    assert result["cases"][0]["round_submission_attempts"] == 2
    assert result["cases"][0]["error"] == "http_403"
    assert admin.execute("SELECT count(*) FROM storytelling.rounds").fetchone()[0] == 1
