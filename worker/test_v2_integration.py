"""Exercise the worker over HTTP with the agreed v2 fixtures and fixed model replies."""

from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from worker.v2 import V2State, V2TaskApi, process_next_task


ROOT = Path(__file__).resolve().parents[1]
STAGES = json.loads((ROOT / "docs/contracts/three-role-v2-proposed.json").read_text())["stages"]


class MockApi:
    def __init__(self, task):
        self.task = deepcopy(task)
        self.calls = []
        self.raw_calls = []
        self.lose_start = False
        self.lose_claim = False
        self.empty_claim = False
        self.lose_result = False
        self.result = None
        self.result_error = None
        self.result_id = "10000000-0000-4000-8000-000000000030"

    @contextmanager
    def serve(self):
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                raw_body = self.rfile.read(length)
                payload = json.loads(raw_body)
                mock.calls.append((self.path, payload))
                mock.raw_calls.append((self.path, raw_body))
                if self.path == "/v2/tasks/claim":
                    if mock.lose_claim:
                        mock.lose_claim = False
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        return
                    if mock.empty_claim:
                        self.send_response(204)
                        self.end_headers()
                        return
                    response = mock.task
                    status = 200
                elif self.path.endswith("/generation-start"):
                    if mock.lose_start:
                        mock.lose_start = False
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        return
                    response = {
                        "task_id": mock.task["task_id"],
                        "lease_id": mock.task["lease_id"],
                        "dispatch_granted": True,
                    }
                    status = 200
                elif self.path.endswith("/result"):
                    if mock.result_error is not None:
                        response = {"error": {"code": mock.result_error, "message": "expired"}}
                        data = json.dumps(response).encode()
                        self.send_response(409)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    if mock.result is not None:
                        assert payload == mock.result
                    mock.result = payload
                    if mock.lose_result:
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        return
                    response = {
                        "task_id": mock.task["task_id"],
                        "submission_id": payload["submission_id"],
                        "status": "recorded",
                        "result_id": mock.result_id,
                    }
                    status = 200
                else:
                    response = {}
                    status = 404
                data = json.dumps(response).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


class V2PollingIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="co3219-v2-worker-")
        self.addCleanup(self.temp.cleanup)

    def run_stage(self, mock, url, stage, generate):
        request = stage["claim"]["request"]
        with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
            api = V2TaskApi(url, request["worker_id"], request["capabilities"])
            return process_next_task(api, state, generate)

    def test_all_approved_stages_and_lineage(self):
        for index, stage in enumerate(STAGES):
            with self.subTest(stage=stage["stage_key"]):
                state_dir = tempfile.TemporaryDirectory(dir=self.temp.name)
                self.addCleanup(state_dir.cleanup)
                mock = MockApi(stage["claim"]["response"]["body"])
                expected = stage["submission"]["request"]["result"]
                if expected["type"] == "review":
                    answer = {"verdict": "accept" if expected["decision"] == "approve" else "revise",
                              "rationale": expected["reason"]}
                else:
                    answer = {"continuation": expected["text"], "rationale": "Fixture"}
                seen = []

                def generate(prompt):
                    seen.append(prompt)
                    return json.dumps(answer)

                request = stage["claim"]["request"]
                with mock.serve() as url, V2State(state_dir.name, request["worker_id"], request["capabilities"]) as state:
                    api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                    self.assertTrue(process_next_task(api, state, generate))
                self.assertEqual(mock.result["result"], expected)
                self.assertEqual(len(seen), 1)
                self.assertIn(stage["claim"]["response"]["body"]["round_prompt"], seen[0])
                self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)

    def test_ambiguous_start_does_not_dispatch_after_restart(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        mock.lose_start = True
        generated = []
        def generate(prompt):
            generated.append(prompt)
            return '{"continuation":"unsafe repeat","rationale":"fixture"}'

        request = stage["claim"]["request"]
        with mock.serve() as url:
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                try:
                    process_next_task(api, state, generate)
                except (OSError, ValueError):
                    pass
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                try:
                    process_next_task(api, state, generate)
                except (OSError, ValueError):
                    pass
        self.assertEqual(generated, [])
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)
        self.assertIsNone(mock.result)

    def test_intent_survives_interrupted_reclaim_without_redispatch(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        mock.lose_start = True
        generated = []
        request = stage["claim"]["request"]
        with mock.serve() as url:
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                with self.assertRaises(OSError):
                    process_next_task(api, state, lambda prompt: generated.append(prompt))
            mock.lose_claim = True
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                with self.assertRaises(OSError):
                    process_next_task(api, state, lambda prompt: generated.append(prompt))
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                self.assertFalse(process_next_task(api, state, lambda prompt: generated.append(prompt)))
        self.assertEqual(generated, [])
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)
        self.assertIsNone(mock.result)

    def test_result_lost_ack_replayed_after_restart_without_generation(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        mock.lose_result = True
        generated = []
        def generate(prompt):
            generated.append(prompt)
            return '{"continuation":"The station lights return.","rationale":"fixture"}'

        request = stage["claim"]["request"]
        with mock.serve() as url:
            with patch("time.sleep"), patch("worker.task_api.sleep"):
                with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                    api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                    try:
                        process_next_task(api, state, generate)
                    except (OSError, ValueError):
                        pass
                mock.lose_result = False
                with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                    api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                    process_next_task(api, state, generate)
        self.assertEqual(len(generated), 1)
        submissions = [body for path, body in mock.calls if path.endswith("/result")]
        self.assertGreaterEqual(len(submissions), 2)
        self.assertTrue(all(body == submissions[0] for body in submissions))
        raw_submissions = [body for path, body in mock.raw_calls if path.endswith("/result")]
        self.assertTrue(all(body == raw_submissions[0] for body in raw_submissions))
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)

    def test_invalid_result_receipt_retains_payload_for_restart_replay(self):
        stage = STAGES[0]
        request = stage["claim"]["request"]
        for bad_result_id in (None, "not-a-uuid"):
            with self.subTest(result_id=bad_result_id), tempfile.TemporaryDirectory(dir=self.temp.name) as state_dir:
                mock = MockApi(stage["claim"]["response"]["body"])
                mock.result_id = bad_result_id
                generated = []

                def generate(prompt):
                    generated.append(prompt)
                    return '{"continuation":"A light returns.","rationale":"Fixture"}'

                with mock.serve() as url:
                    with V2State(state_dir, request["worker_id"], request["capabilities"]) as state:
                        api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                        with self.assertRaises(ValueError):
                            process_next_task(api, state, generate)
                        self.assertEqual(state.data["status"], "result")
                    mock.result_id = "10000000-0000-4000-8000-000000000030"
                    with V2State(state_dir, request["worker_id"], request["capabilities"]) as state:
                        api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                        self.assertTrue(process_next_task(api, state, generate))
                raw_submissions = [body for path, body in mock.raw_calls if path.endswith("/result")]
                self.assertEqual(len(raw_submissions), 2)
                self.assertEqual(raw_submissions[0], raw_submissions[1])
                self.assertEqual(len(generated), 1)
                self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)

    def test_malformed_generated_output_is_not_submitted(self):
        stage = STAGES[0]
        for answer in ('{"continuation":', '{"continuation":"", "rationale":"x"}',
                       '{"continuation":"x\\u0000y","rationale":"x"}'):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory(dir=self.temp.name) as state_dir:
                mock = MockApi(stage["claim"]["response"]["body"])
                request = stage["claim"]["request"]
                with mock.serve() as url, V2State(state_dir, request["worker_id"], request["capabilities"]) as state:
                    api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                    try:
                        process_next_task(api, state, lambda _: answer)
                    except (OSError, ValueError):
                        pass
                self.assertIsNone(mock.result)

    def test_lost_claim_safely_processes_reclaimed_lease_after_restart(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        mock.lose_claim = True
        generated = []

        def generate(prompt):
            generated.append(prompt)
            return '{"continuation":"A light returns.","rationale":"Fixture"}'

        request = stage["claim"]["request"]
        with mock.serve() as url:
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                with self.assertRaises(OSError):
                    process_next_task(api, state, generate)
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                self.assertTrue(process_next_task(api, state, generate))
        self.assertEqual(len(generated), 1)
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)

    def test_corrupt_or_missing_initialized_state_fails_closed(self):
        stage = STAGES[0]
        request = stage["claim"]["request"]
        with V2State(self.temp.name, request["worker_id"], request["capabilities"]):
            pass
        state_file = Path(self.temp.name) / "state.json"
        original = state_file.read_text()
        for contents in ("{", None):
            with self.subTest(contents=contents):
                if contents is None:
                    state_file.unlink()
                else:
                    state_file.write_text(contents)
                with self.assertRaises((ValueError, OSError)):
                    with V2State(self.temp.name, request["worker_id"], request["capabilities"]):
                        pass
                state_file.write_text(original)

    def test_semantically_corrupt_state_blocks_claim_start_and_model(self):
        stage = STAGES[0]
        request = stage["claim"]["request"]
        task = stage["claim"]["response"]["body"]
        with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
            initial = deepcopy(state.data)

        corrupt_states = [
            initial | {"status": "intent"},
            initial | {"status": "intent", "task": None},
            initial | {"status": "intent", "task": {"task_id": task["task_id"]}},
            initial | {"status": "claiming", "claim_from": "intent"},
            initial | {"status": "claiming", "claim_from": "intent", "task": None},
            initial | {"status": "claiming", "claim_from": "idle", "task": task},
            initial | {"status": "claiming", "claim_from": "intent", "task": {"task_id": task["task_id"]}},
            initial | {"status": "result"},
            initial | {"status": "result", "task": task},
            initial | {"status": "result", "task": task, "task_id": task["task_id"], "result": {}},
        ]
        mock = MockApi(task)
        generated = []
        state_file = Path(self.temp.name) / "state.json"
        with mock.serve() as url:
            for data in corrupt_states:
                with self.subTest(state=data):
                    contents = {key: value for key, value in data.items() if key != "digest"}
                    encoded = json.dumps(contents, ensure_ascii=False, sort_keys=True).encode("utf-8")
                    data["digest"] = hashlib.sha256(encoded).hexdigest()
                    state_file.write_text(json.dumps(data))
                    with self.assertRaises((ValueError, OSError, KeyError, TypeError)):
                        with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                            api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                            process_next_task(api, state, lambda prompt: generated.append(prompt))
        self.assertEqual(mock.calls, [])
        self.assertEqual(generated, [])

    def test_expired_result_does_not_restart_same_lease(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        mock.result_error = "lease_expired"
        generated = []

        def generate(prompt):
            generated.append(prompt)
            return '{"continuation":"A light returns.","rationale":"Fixture"}'

        request = stage["claim"]["request"]
        with mock.serve() as url:
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                self.assertFalse(process_next_task(api, state, generate))
            with V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
                api = V2TaskApi(url, request["worker_id"], request["capabilities"])
                self.assertFalse(process_next_task(api, state, generate))
        self.assertEqual(len(generated), 1)
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 1)

    def test_unsupported_task_stops_before_generation_start(self):
        stage = STAGES[0]
        bad_task = deepcopy(stage["claim"]["response"]["body"])
        bad_task["stage_key"] = "contribution:unsupported"
        mock = MockApi(bad_task)
        request = stage["claim"]["request"]
        with mock.serve() as url, V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
            api = V2TaskApi(url, request["worker_id"], request["capabilities"])
            with self.assertRaises(ValueError):
                process_next_task(api, state, lambda _: self.fail("model must not run"))
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 0)

    def test_persistence_error_prevents_start_and_model_dispatch(self):
        stage = STAGES[0]
        mock = MockApi(stage["claim"]["response"]["body"])
        request = stage["claim"]["request"]
        with mock.serve() as url, V2State(self.temp.name, request["worker_id"], request["capabilities"]) as state:
            api = V2TaskApi(url, request["worker_id"], request["capabilities"])
            real_save = state.save
            count = 0

            def fail_intent_save():
                nonlocal count
                count += 1
                if count == 2:
                    raise OSError("simulated write failure")
                real_save()

            with patch.object(state, "save", side_effect=fail_intent_save):
                with self.assertRaises(OSError):
                    process_next_task(api, state, lambda _: self.fail("model must not run"))
        self.assertEqual(sum(path.endswith("/generation-start") for path, _ in mock.calls), 0)

    def test_same_identity_cannot_run_two_processes_on_state_volume(self):
        stage = STAGES[0]
        request = stage["claim"]["request"]
        with V2State(self.temp.name, request["worker_id"], request["capabilities"]):
            with self.assertRaises((OSError, ValueError, RuntimeError)):
                with V2State(self.temp.name, request["worker_id"], request["capabilities"]):
                    pass


if __name__ == "__main__":
    unittest.main()
