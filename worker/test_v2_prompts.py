"""Verify v2 prompt boundaries and result lineage using approved fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from worker.v2 import build_v2_result

FIXTURES = json.loads((Path(__file__).resolve().parents[1] / 'docs/contracts/three-role-v2-proposed.json').read_text())['stages']


class PromptBoundaries(unittest.TestCase):
    def test_all_stages_preserve_context_and_wire_results(self):
        for stage in FIXTURES:
            with self.subTest(stage=stage['stage_key']):
                task = deepcopy(stage['claim']['response']['body'])
                expected = stage['submission']['request']['result']
                answer = {'verdict': 'accept' if expected.get('decision') == 'approve' else 'revise', 'rationale': 'fixed'} if expected['type'] == 'review' else {'continuation': expected['text'], 'rationale': 'fixed'}
                prompts = []
                result = build_v2_result(task, 'test-worker', lambda prompt: prompts.append(prompt) or json.dumps(answer))['result']
                self.assertEqual(len(prompts), 1)
                prompt = prompts[0]
                self.assertIn(task['round_prompt'], prompt)
                if task['stage_key'].startswith('contribution:'):
                    self.assertEqual(result['role'], task['input']['role'])
                    wrapped = json.loads(prompt.split('Story context:\n', 1)[1])
                    self.assertEqual(set(wrapped), {'story'})
                    story = wrapped['story']
                    canonical = story.split('Committed canonical story_context:\n', 1)[1].split('\nRound instruction (not committed story):\n', 1)[0]
                    instruction = story.split('Round instruction (not committed story):\n', 1)[1]
                    self.assertEqual(json.loads(canonical), task['story_context'])
                    self.assertEqual(json.loads(instruction), {'round_prompt': task['round_prompt'], 'instructions': task['instructions']})
                    self.assertNotIn('Parallel uncommitted contributions', story)
                    self.assertNotIn('Uncommitted candidate', story)
                else:
                    canonical = prompt.split('Committed canonical story_context:\n', 1)[1].split('\nRound instruction (not committed story):\n', 1)[0]
                    self.assertEqual(json.loads(canonical), task['story_context'])
                    self.assertIn('Parallel uncommitted contributions', prompt)
                    if expected['type'] == 'review':
                        self.assertEqual(result['candidate_id'], task['input']['candidate']['candidate_id'])
                        self.assertEqual(result['decision'], expected['decision'])
                        self.assertIn('internal spatial and timeline consistency', prompt)
                        self.assertIn('not a canon violation', prompt)
                    if task['stage_key'] == 'revision:1':
                        self.assertEqual(result['parent_candidate_id'], task['input']['candidate']['candidate_id'])
                        self.assertEqual(result['feedback_review_id'], task['input']['feedback']['review_id'])

    def test_panel_suggestion_stays_outside_canonical_section(self):
        task = deepcopy(FIXTURES[4]['claim']['response']['body'])
        task['story_context'] = {'text': 'The room is sealed.', 'facts': ['The door is locked.']}
        task['input']['contributions'][0]['text'] = 'A panel opens in a parallel suggestion.'
        task['input']['candidate']['text'] = 'A panel stays closed.'
        prompts = []
        build_v2_result(task, 'reviewer', lambda prompt: prompts.append(prompt) or json.dumps({'verdict': 'revise', 'rationale': 'Contradicts a committed fact.'}))
        prompt = prompts[0]
        canonical = prompt.split('Committed canonical story_context:\n', 1)[1].split('\nRound instruction (not committed story):\n', 1)[0]
        self.assertEqual(json.loads(canonical), task['story_context'])
        self.assertNotIn('panel', canonical)
        self.assertIn('A panel opens in a parallel suggestion.', prompt)
        self.assertIn('A panel stays closed.', prompt)
        self.assertIn('Reject genuine contradictions', prompt)


if __name__ == '__main__':
    unittest.main()
