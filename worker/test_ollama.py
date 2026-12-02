import json
import signal
import unittest
from io import BytesIO
from time import sleep
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from worker.__main__ import generate_with_deadline, main
from worker.ollama import Ollama, OllamaError
from worker.polling import process_next_task
from worker.task_api import TaskApi
from worker.test_polling import task_fixture


class OllamaTests(unittest.TestCase):
    def setUp(self):
        self.ollama = Ollama("http://example.test/", "test-model")
        self.proposal_json = json.dumps({
            "continuation": "Ivo used the key.",
            "rationale": "Ivo held the key.",
        })

    @patch("worker.ollama.urlopen")
    def test_generation_sends_prompt_and_reads_completed_text(self, open_url):
        response = open_url.return_value.__enter__.return_value
        response.read.return_value = json.dumps({
            "done": True, "response": self.proposal_json,
        }).encode()
        self.assertEqual(self.ollama.generate("Return JSON"), self.proposal_json)

        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "http://example.test/api/generate")
        self.assertEqual(request.get_method(), "POST")
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["prompt"], "Return JSON")
        self.assertIs(payload["stream"], False)
        self.assertNotIn("format", payload)
        self.assertEqual(open_url.call_args.kwargs["timeout"], 120)

    @patch("worker.ollama.urlopen")
    def test_unavailable_model_does_not_submit_a_result(self, open_url):
        open_url.side_effect = HTTPError(
            self.ollama.url, 503, "Unavailable", None, BytesIO(b"{}")
        )
        api = Mock(spec=TaskApi)
        api.worker_id = "continuity-1"
        api.claim.return_value = task_fixture("propose", "lease-1")

        with self.assertRaisesRegex(OllamaError, "HTTP 503"):
            process_next_task(api, self.ollama.generate)

        api.submit.assert_not_called()
        open_url.assert_called_once()

    @patch("worker.ollama.urlopen")
    def test_output_limit_does_not_submit_even_when_json_parses(self, open_url):
        response = open_url.return_value.__enter__.return_value
        response.read.return_value = json.dumps({
            "done": True,
            "done_reason": "length",
            "response": self.proposal_json,
        }).encode()
        api = Mock(spec=TaskApi)
        api.worker_id = "continuity-1"
        api.claim.return_value = task_fixture("propose", "lease-1")

        with self.assertRaisesRegex(OllamaError, "output token limit"):
            process_next_task(api, self.ollama.generate)

        api.submit.assert_not_called()
        open_url.assert_called_once()

    @patch("worker.ollama.urlopen")
    def test_invalid_ollama_responses_are_rejected(self, open_url):
        response = open_url.return_value.__enter__.return_value
        for body in (b"{", b'{"done": false}', b'{"done": true, "response": ""}'):
            with self.subTest(body=body):
                response.read.return_value = body
                with self.assertRaises(OllamaError):
                    self.ollama.generate("Return JSON")

    def test_generation_deadline_interrupts_a_blocked_request(self):
        old_handler = signal.getsignal(signal.SIGALRM)
        ollama = Ollama("http://example.test", "test-model", timeout=0.05)
        with patch.object(ollama, "generate", side_effect=lambda _: sleep(1)):
            with self.assertRaisesRegex(OllamaError, "generation deadline"):
                generate_with_deadline(ollama, "Return JSON")
        self.assertEqual(signal.getsignal(signal.SIGALRM), old_handler)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))

    @patch.dict("os.environ", {
        "OLLAMA_BASE_URL": "http://example.test",
        "OLLAMA_MODEL": "test-model",
    }, clear=True)
    @patch("worker.__main__.TaskApi")
    @patch("worker.__main__.Ollama.generate")
    @patch("builtins.print")
    def test_check_ollama_runs_without_a_story_api(self, print_result, generate, task_api):
        generate.return_value = self.proposal_json
        self.assertEqual(main(["--check-ollama"]), 0)
        self.assertEqual(json.loads(print_result.call_args.args[0]),
                         json.loads(self.proposal_json))
        task_api.assert_not_called()

    @patch.dict("os.environ", {
        "OLLAMA_BASE_URL": "http://example.test",
        "OLLAMA_MODEL": "test-model",
        "STORY_API_URL": "http://story-api.test/",
        "WORKER_ID": "continuity-1",
    }, clear=True)
    @patch("worker.__main__.run_worker")
    def test_default_entry_point_passes_config_to_the_loop(self, run_worker):
        self.assertEqual(main([]), 0)
        api, generate = run_worker.call_args.args
        self.assertEqual(api.claim_url, "http://story-api.test/v1/tasks/claim")
        self.assertEqual(api.worker_id, "continuity-1")
        with patch("worker.__main__.Ollama.generate", return_value=self.proposal_json):
            self.assertEqual(generate("Return JSON"), self.proposal_json)
