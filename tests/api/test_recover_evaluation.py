import json
import os
import subprocess
import sys
from unittest import mock

from story_api import recover_evaluation as recovery
from story_api.evaluate import SEED

SID = '11111111-1111-4111-8111-111111111111'
RID = '22222222-2222-4222-8222-222222222222'


def checkpoint(path):
    path.write_text(json.dumps({'run_id': 'r', 'summary': None, 'operator_declared_context': {'workflow': 'three-role-v2'}, 'cases': [{'index': 0, 'story_id': SID, 'round_id': RID, 'round_request_key': 'key'}, {'index': 1}]}))


def test_get_only_and_existing_v2_verifier(tmp_path):
    source = tmp_path / 'input.json'
    checkpoint(source)
    original = source.read_bytes()
    story = {'id': SID, 'content': SEED['content'], 'facts': SEED['facts'], 'version': 0}
    round_result = {'id': RID, 'story_id': SID, 'status': 'rejected', 'events': []}
    responses = [round_result, story]
    methods = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size): return json.dumps(responses.pop(0)).encode()
    def open_request(request, timeout):
        methods.append(request.get_method())
        return Response()
    with mock.patch.object(recovery, 'urlopen', side_effect=open_request), mock.patch.object(recovery, 'verify_database', return_value={'status': 'passed'}) as verify:
        result = recovery.reconcile([source], 'http://example', True)
    assert methods == ['GET', 'GET']
    verify.assert_called_once_with(story, round_result, workflow='three-role-v2')
    cases = result['runs'][0]['cases']
    assert cases[0]['api_integrity'] == 'passed' and cases[0]['database']['status'] == 'passed'
    assert cases[1]['reconciliation'] == 'unresolved'
    assert source.read_bytes() == original


def test_exclusive_output_before_network(tmp_path):
    source = tmp_path / 'input.json'
    checkpoint(source)
    output = tmp_path / 'output.json'
    output.write_text('preserve')
    result = subprocess.run([sys.executable, '-m', 'story_api.recover_evaluation', '--api', 'http://127.0.0.1:1', '--output', str(output), str(source)], capture_output=True)
    assert result.returncode != 0
    assert output.read_text() == 'preserve'


def test_completed_round_is_read_before_story_and_checks_database(tmp_path):
    source = tmp_path / 'input.json'
    checkpoint(source)
    story = {'id': SID, 'content': SEED['content'] + '\n\nContinuation', 'facts': SEED['facts'], 'version': 1}
    round_result = {'id': RID, 'story_id': SID, 'status': 'completed', 'version': 1, 'events': [{'kind': 'round_committed'}]}
    calls = []
    def read(api, path):
        calls.append(path)
        return round_result if '/rounds/' in path else story
    with mock.patch.object(recovery, 'get', side_effect=read), mock.patch.object(recovery, 'verify_database', return_value={'status': 'passed'}) as verify:
        result = recovery.reconcile([source], 'http://example', True)
    assert '/rounds/' in calls[0] and '/rounds/' not in calls[1]
    assert result['runs'][0]['cases'][0]['api_integrity'] == 'passed'
    verify.assert_called_once_with(story, round_result, workflow='three-role-v2')


def test_running_snapshot_does_not_read_stale_story(tmp_path):
    source = tmp_path / 'input.json'
    checkpoint(source)
    round_result = {'id': RID, 'story_id': SID, 'status': 'running'}
    with mock.patch.object(recovery, 'get', return_value=round_result) as get, mock.patch.object(recovery, 'verify_database') as verify:
        result = recovery.reconcile([source], 'http://example', True)
    assert get.call_count == 1
    assert result['runs'][0]['cases'][0]['reconciliation'] == 'in_progress'
    verify.assert_not_called()


def test_failed_api_integrity_does_not_report_database_pass(tmp_path):
    source = tmp_path / 'input.json'
    checkpoint(source)
    story = {'id': SID, 'content': 'unexpected', 'facts': SEED['facts'], 'version': 0}
    round_result = {'id': RID, 'story_id': SID, 'status': 'rejected', 'events': []}
    with mock.patch.object(recovery, 'get', side_effect=[round_result, story]), mock.patch.object(recovery, 'verify_database') as verify:
        case = recovery.reconcile([source], 'http://example', True)['runs'][0]['cases'][0]
    assert case['api_integrity'] == 'failed' and case['database']['status'] == 'not_checked'
    verify.assert_not_called()
