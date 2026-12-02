import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from worker.task_api import TaskApi


class TaskSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.api = TaskApi("http://example.test", "continuity-1")
        self.url = "http://example.test/v1/tasks/task-1/result"
        self.payload = {
            "worker_id": "continuity-1",
            "lease_id": "lease-1",
            "submission_id": "submission-1",
            "base_version": 3,
            "result": {"type": "proposal", "text": "Mira kept the key."},
        }

    @patch("worker.task_api.sleep")
    @patch("worker.task_api.urlopen")
    def test_retry_sends_identical_body(self, mock_open, mock_sleep):
        manager = mock_open.return_value
        response = manager.__enter__.return_value
        response.status = 200
        acknowledgement = {
            "task_id": "task-1",
            "submission_id": "submission-1",
            "status": "recorded",
            "proposal_id": "proposal-1",
        }
        response.read.return_value = json.dumps(acknowledgement).encode()

        for failure in (
            TimeoutError("timed out"),
            HTTPError(self.url, 503, "Service unavailable", None, None),
        ):
            with self.subTest(failure=type(failure).__name__):
                mock_open.reset_mock()
                mock_sleep.reset_mock()
                mock_open.side_effect = [failure, manager]

                self.assertEqual(self.api.submit("task-1", self.payload), acknowledgement)
                first, second = [call.args[0] for call in mock_open.call_args_list]
                self.assertEqual(first.data, second.data)
                self.assertEqual(json.loads(second.data), self.payload)
                self.assertEqual(second.full_url, self.url)
                self.assertEqual(second.get_method(), "POST")
                mock_sleep.assert_called_once_with(0.25)

    @patch("worker.task_api.sleep")
    @patch("worker.task_api.urlopen")
    def test_conflict_is_returned_without_retry(self, mock_open, mock_sleep):
        conflict = HTTPError(self.url, 409, "Conflict", None, None)
        self.addCleanup(conflict.close)
        mock_open.side_effect = conflict

        with self.assertRaises(HTTPError) as caught:
            self.api.submit("task-1", self.payload)

        self.assertEqual(caught.exception.code, 409)
        self.assertEqual(mock_open.call_count, 1)
        mock_sleep.assert_not_called()
