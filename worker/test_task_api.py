import json
import unittest
from unittest.mock import patch

from worker.task_api import TaskApi


class TaskClaimTests(unittest.TestCase):
    @patch("worker.task_api.urlopen")
    def test_claim_returns_none_on_empty_queue(self, mock_open):
        response = mock_open.return_value.__enter__.return_value
        response.status = 204
        api = TaskApi("http://example.test", "continuity-test")

        self.assertIsNone(api.claim())
        response.read.assert_not_called()
        request = mock_open.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "http://example.test/v1/tasks/claim")
        self.assertEqual(json.loads(request.data), {
            "worker_id": "continuity-test",
            "capabilities": ["propose", "review"],
        })

    @patch("worker.task_api.urlopen")
    def test_claim_reads_a_proposal_task(self, mock_open):
        task = {
            "task_id": "task-001",
            "round_id": "round-001",
            "type": "propose",
            "lease_id": "lease-001",
            "lease_expires_at": "2026-12-02T12:05:00Z",
            "story_id": "story-001",
            "base_version": 0,
            "story_context": {"text": "Mina reaches the door.", "facts": []},
            "instructions": "Write the next passage.",
            "proposal": None,
        }
        response = mock_open.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = json.dumps(task).encode("utf-8")

        api = TaskApi("http://example.test", "continuity-test")
        self.assertEqual(api.claim(), task)
