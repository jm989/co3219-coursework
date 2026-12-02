import json
import unittest
from unittest.mock import Mock

from worker.continuity import propose, refine, review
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

    def test_independent_review_refines_and_approves_only_the_revision(self):
        contradictory = "Mina unlocked the archive with a second key."
        author = Mock(side_effect=[
            json.dumps({"continuation": contradictory, "rationale": "Advance the scene."}),
            json.dumps({"continuation": CONTINUATION, "rationale": "Use the established key."}),
        ])
        peer = Mock(side_effect=[
            '{"verdict":"revise","rationale":"Ivo held the only key."}',
            '{"verdict":"accept","rationale":"Ivo uses the established key."}',
        ])

        draft = propose(STORY, author, role="plot")["continuation"]
        rejected = review(STORY, draft, peer, role="continuity")
        self.assertEqual(rejected["verdict"], "revise")

        revised = refine(STORY, draft, rejected, author, role="plot")
        self.assertEqual(revised, {
            "status": "needs_review", "candidate": CONTINUATION, "revisions_used": 1,
        })
        revision_context = json.loads(author.call_args.args[0].splitlines()[-1])
        self.assertEqual(revision_context, {
            "story": STORY, "continuation": contradictory, "peer_feedback": rejected["rationale"],
        })

        accepted_review = review(STORY, revised["candidate"], peer, role="continuity")
        accepted = refine(
            STORY, revised["candidate"], accepted_review, author,
            role="plot", revisions_used=revised["revisions_used"],
        )
        self.assertEqual(accepted, {
            "status": "accepted", "candidate": CONTINUATION, "revisions_used": 1,
        })
        expected_story = f"{STORY}\n{accepted['candidate']}"
        self.assertNotIn(contradictory, expected_story)
        self.assertEqual(author.call_count, 2)
        self.assertEqual(peer.call_count, 2)

    def test_rejected_candidate_at_the_limit_has_no_passage_or_model_call(self):
        generate = Mock()
        rejected = {"verdict": "revise", "rationale": "The key is still inconsistent."}
        result = refine(STORY, CONTINUATION, rejected, generate, revisions_used=1)
        self.assertEqual(result, {"status": "failed", "candidate": None, "revisions_used": 1})
        generate.assert_not_called()

    def test_truncated_refinement_is_rejected(self):
        rejected = {"verdict": "revise", "rationale": "Ivo has the key."}
        generate = Mock(return_value='{"continuation":"Ivo uses')
        with self.assertRaisesRegex(ValueError, "Model reply must be a JSON object"):
            refine(STORY, CONTINUATION, rejected, generate)
        generate.assert_called_once()

    def test_unsupported_role_is_rejected_before_generation(self):
        generate = Mock()
        with self.assertRaisesRegex(ValueError, "Unsupported agent role"):
            propose(STORY, generate, role="setting")
        generate.assert_not_called()
