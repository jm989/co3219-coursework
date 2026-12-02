import json
import unittest
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from worker.polling import process_next_task, run_worker
from worker.task_api import TaskApi


CLAIM_PATH = "/v1/tasks/claim"
PROPOSAL_PATH = "/v1/tasks/task-propose/result"
REVIEW_PATH = "/v1/tasks/task-review/result"


def task_fixture(task_type: str, lease_id: str, proposal: dict | None = None) -> dict:
    return {
        "task_id": f"task-{task_type}",
        "round_id": "round-1",
        "type": task_type,
        "lease_id": lease_id,
        "lease_expires_at": "2026-12-02T12:05:00Z",
        "story_id": "story-1",
        "base_version": 3,
        "story_context": {
            "text": "Mina waited outside the archive.",
            "facts": ["Ivo holds the only key."],
        },
        "instructions": "Preserve the established facts.",
        "proposal": proposal,
    }


class WorkerPollingTests(unittest.TestCase):
    def setUp(self):
        replies = self.replies = deque()
        requests = self.requests = []

        class MockWorkerApi(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, body))
                status, reply = replies.popleft() if replies else (500, None)
                if status is None:
                    # The fixture received the request but lost its acknowledgement.
                    self.close_connection = True
                    return
                if status == 200 and self.path.endswith("/result"):
                    reply = {**reply, "submission_id": json.loads(body)["submission_id"]}
                self.send_response(status)
                if reply is not None:
                    self.send_header("Content-Type", "application/json")
                self.end_headers()
                if reply is not None:
                    self.wfile.write(json.dumps(reply).encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), MockWorkerApi)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                        daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        self.base_url = f"http://127.0.0.1:{server.server_port}"
        self.api = TaskApi(self.base_url, "continuity-1")
        self.passage = "Ivo unlocked the archive for Mina."
        self.generate = Mock(return_value=json.dumps({
            "continuation": self.passage,
            "rationale": "Ivo uses the only key.",
        }))

    @patch("worker.task_api.sleep")
    def test_proposal_retry_and_review_round(self, retry_sleep):
        proposal_task = task_fixture("propose", "lease-1")
        review_task = task_fixture("review", "lease-2", {
            "proposal_id": "proposal-1",
            "text": self.passage,
        })
        self.replies.extend([
            (200, proposal_task),
            (503, None),
            (200, {"task_id": "task-propose", "status": "recorded", "proposal_id": "proposal-1"}),
            (200, review_task),
            (200, {"task_id": "task-review", "status": "recorded", "proposal_id": "proposal-1"}),
        ])

        self.assertTrue(process_next_task(self.api, self.generate))
        self.generate.assert_called_once()
        reviewer = TaskApi(self.base_url, "continuity-2")
        review_reason = "The passage preserves who holds the key."
        review_model = Mock(return_value=json.dumps({
            "verdict": "accept",
            "rationale": review_reason,
        }))
        self.assertTrue(process_next_task(reviewer, review_model))
        review_model.assert_called_once()

        self.assertEqual(
            [path for path, _ in self.requests],
            [CLAIM_PATH, PROPOSAL_PATH, PROPOSAL_PATH, CLAIM_PATH, REVIEW_PATH],
        )
        _, first_post, second_post, _, review_post = self.requests
        self.assertEqual(first_post[1], second_post[1])
        for position, worker_id in ((0, "continuity-1"), (3, "continuity-2")):
            self.assertEqual(json.loads(self.requests[position][1]), {
                "worker_id": worker_id,
                "capabilities": ["propose", "review"],
            })
        for post, task, worker_id, result in (
            (second_post, proposal_task, "continuity-1",
             {"type": "proposal", "text": self.passage}),
            (review_post, review_task, "continuity-2",
             {"type": "review", "proposal_id": "proposal-1",
              "decision": "approve", "reason": review_reason}),
        ):
            payload = json.loads(post[1])
            self.assertTrue(payload.pop("submission_id"))
            self.assertEqual(payload, {
                "worker_id": worker_id,
                "lease_id": task["lease_id"],
                "base_version": task["base_version"],
                "result": result,
            })
        retry_sleep.assert_called_once_with(0.25)
        self.assertFalse(self.replies)

    @patch("worker.task_api.sleep")
    def test_lost_result_acknowledgement_replays_exact_request(self, retry_sleep):
        self.replies.extend([
            (200, task_fixture("propose", "lease-1")),
            (None, None),
            (200, {"task_id": "task-propose", "status": "recorded", "proposal_id": "proposal-1"}),
        ])

        self.assertTrue(process_next_task(self.api, self.generate))
        self.generate.assert_called_once()
        self.assertEqual([path for path, _ in self.requests],
                         [CLAIM_PATH, PROPOSAL_PATH, PROPOSAL_PATH])
        _, first, replay = self.requests
        self.assertTrue(json.loads(first[1])["submission_id"])
        self.assertEqual(first[1], replay[1])
        retry_sleep.assert_called_once_with(0.25)
        self.assertFalse(self.replies)

    @patch("worker.polling.sleep", side_effect=[None, None, KeyboardInterrupt])
    def test_loop_waits_on_empty_queue_and_polls_after_conflict(self, poll_sleep):
        self.replies.extend([
            (204, None),
            (200, task_fixture("propose", "old-lease")),
            (409, {"error": {"code": "lease_expired"}}),
            (204, None),
        ])

        with self.assertLogs("worker.polling", level="WARNING") as logs:
            with self.assertRaises(KeyboardInterrupt):
                run_worker(self.api, self.generate)

        self.assertIn("HTTP 409", logs.output[0])
        self.generate.assert_called_once()
        self.assertEqual([path for path, _ in self.requests],
                         [CLAIM_PATH, CLAIM_PATH, PROPOSAL_PATH, CLAIM_PATH])
        self.assertEqual(poll_sleep.call_count, 3)
        for call in poll_sleep.call_args_list:
            self.assertLessEqual(2, call.args[0])
            self.assertLessEqual(call.args[0], 2.25)
        self.assertFalse(self.replies)

    @patch("worker.task_api.sleep")
    def test_loop_stops_when_submission_retries_are_exhausted(self, retry_sleep):
        self.replies.extend([
            (200, task_fixture("propose", "lease-1")),
            (503, None),
            (503, None),
            (503, None),
        ])

        with self.assertRaises(HTTPError) as caught:
            run_worker(self.api, self.generate)
        self.addCleanup(caught.exception.close)

        self.assertEqual(caught.exception.code, 503)
        self.generate.assert_called_once()
        self.assertEqual([path for path, _ in self.requests],
                         [CLAIM_PATH, PROPOSAL_PATH, PROPOSAL_PATH, PROPOSAL_PATH])
        self.assertEqual(len({body for _, body in self.requests[1:]}), 1)
        self.assertEqual([call.args[0] for call in retry_sleep.call_args_list],
                         [0.25, 0.5])

    def test_validation_error_stops_without_resubmitting(self):
        self.replies.extend([
            (200, task_fixture("propose", "lease-1")),
            (422, {"error": {"code": "invalid_request"}}),
        ])

        with self.assertRaises(HTTPError) as caught:
            run_worker(self.api, self.generate)
        self.addCleanup(caught.exception.close)

        self.assertEqual(caught.exception.code, 422)
        self.generate.assert_called_once()
        self.assertEqual([path for path, _ in self.requests], [CLAIM_PATH, PROPOSAL_PATH])
