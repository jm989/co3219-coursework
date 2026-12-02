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

    def test_three_roles_produce_distinct_validated_worker_results(self):
        cases = (
            ("plot", "pace, and stakes", "Mina unlocked the archive as footsteps approached."),
            ("character", "distinct voices and dialogue", "‘After you,’ Mina said, tightening her grip on the key."),
            ("continuity", "preserve established facts", "Mina slid the only key into the archive lock."),
        )
        for role, instruction, continuation in cases:
            with self.subTest(role=role):
                generate = Mock(return_value=json.dumps({
                    "continuation": continuation, "rationale": f"Address {role}.",
                }))
                result = build_task_result(claim("propose"), f"{role}-worker", generate, role=role)
                self.assertEqual(result["worker_id"], f"{role}-worker")
                self.assertEqual(result["result"], {"type": "proposal", "text": continuation})
                generate.assert_called_once()
                self.assertIn(instruction, generate.call_args.args[0])

    def test_unapproved_task_type_is_rejected_before_generation(self):
        generate = Mock()
        with self.assertRaisesRegex(ValueError, "Unsupported task type: revise"):
            build_task_result(claim("revise"), "plot-worker", generate, role="plot")
        generate.assert_not_called()
