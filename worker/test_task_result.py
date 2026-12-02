import json
import unittest
from unittest.mock import Mock
from uuid import UUID

from worker.task_result import build_task_result


def claim(task_type: str) -> dict:
    return {
        "type": task_type,
        "lease_id": "lease-001",
        "base_version": 2,
        "story_context": {
            "text": "Mina reaches the archive.",
            "facts": ["Mina has the only key."],
        },
        "instructions": "Preserve the established facts.",
        "proposal": None,
    }


class TaskResultTests(unittest.TestCase):
    def test_proposal_keeps_lease_and_story_version(self):
        generate = Mock(return_value=json.dumps({
            "continuation": "Mina unlocks the archive.",
            "rationale": "Mina has the key.",
        }))
        body = build_task_result(claim("propose"), "worker-01", generate)

        self.assertEqual(body["worker_id"], "worker-01")
        self.assertEqual(body["lease_id"], "lease-001")
        self.assertEqual(body["base_version"], 2)
        self.assertEqual(UUID(body["submission_id"]).version, 4)
        self.assertEqual(body["result"], {
            "type": "proposal",
            "text": "Mina unlocks the archive.",
        })
        generate.assert_called_once()
        prompt = generate.call_args.args[0]
        self.assertIn("Mina has the only key.", prompt)
        self.assertIn("Preserve the established facts.", prompt)

    def test_review_maps_decision_and_keeps_proposal_id(self):
        task = claim("review")
        task["proposal"] = {
            "proposal_id": "proposal-001",
            "text": "Mina unlocks the archive.",
        }

        for verdict, decision in [("accept", "approve"), ("revise", "reject")]:
            with self.subTest(verdict=verdict):
                generate = Mock(return_value=json.dumps({
                    "verdict": verdict,
                    "rationale": "Example continuity feedback.",
                }))
                body = build_task_result(task, "worker-02", generate)
                self.assertEqual(body["result"], {
                    "type": "review",
                    "proposal_id": "proposal-001",
                    "decision": decision,
                    "reason": "Example continuity feedback.",
                })
