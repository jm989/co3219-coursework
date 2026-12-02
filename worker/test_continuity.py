import json
import unittest
from unittest.mock import Mock

from worker.continuity import propose, review
from worker.demo import CONTINUATION, STORY


class ContinuityTests(unittest.TestCase):
    def test_proposal_can_be_passed_to_review(self):
        proposal_model = Mock(return_value=json.dumps({
            "continuation": CONTINUATION,
            "rationale": "Ivo has the key.",
        }))
        proposal = propose(STORY, proposal_model)
        self.assertEqual(proposal, {
            "continuation": CONTINUATION,
            "rationale": "Ivo has the key.",
        })
        proposal_model.assert_called_once()
        proposal_context = json.loads(proposal_model.call_args.args[0].splitlines()[-1])
        self.assertEqual(proposal_context, {"story": STORY})

        review_model = Mock(return_value='{"verdict":"accept","rationale":"Ivo held the key."}')
        result = review(STORY, proposal["continuation"], review_model)
        self.assertEqual(result, {"verdict": "accept", "rationale": "Ivo held the key."})
        review_model.assert_called_once()
        review_context = json.loads(review_model.call_args.args[0].splitlines()[-1])
        self.assertEqual(review_context, {"story": STORY, "continuation": CONTINUATION})

    def test_review_returns_revision_and_reason(self):
        candidate = "Mina used her own key to open the archive."
        fixed_reply = '{"verdict":"revise","rationale":"Ivo held the only key."}'
        self.assertEqual(review(STORY, candidate, lambda _: fixed_reply), {
            "verdict": "revise",
            "rationale": "Ivo held the only key.",
        })

    def test_invalid_proposal_reply_raises_value_error(self):
        for reply in ("plain text", "[]", "{}", '{"continuation":" ","rationale":"x"}'):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                propose(STORY, lambda _: reply)

    def test_invalid_review_reply_raises_value_error(self):
        for reply in (
            '{"verdict":"maybe","rationale":"x"}',
            '{"verdict":"accept"}',
            '{"verdict":"accept","rationale":42}',
        ):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                review(STORY, CONTINUATION, lambda _: reply)
