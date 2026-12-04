"""Evaluator v2 checks against disposable PostgreSQL and fixed HTTP worker results."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import time

import pytest
from story_api import evaluate as ev
from test_evaluate import database_env
from test_v2_integration import FIXTURE, claim, execute, tick


@pytest.fixture(autouse=True)
def clean(admin):
    admin.execute('TRUNCATE storytelling.stories CASCADE')


def cfg(client, **kw):
    return ev.Config(str(client.base_url), 'v2-test', 'local', 'fixture', stories=1,
                     concurrency=1, timeout=20, poll_interval=.02, workers=3, **kw)


def stage(client, postgres, rid, index, decision=None):
    tick(postgres, rid)
    example = FIXTURE['stages'][index]
    req = example['claim']['request']
    response = claim(client, req['worker_id'], req['capabilities'][0])
    assert response.status_code == 200, response.text
    task = response.json()
    assert task['round_prompt'] == ev.PROMPT
    result = dict(example['submission']['request']['result'])
    if result['type'] == 'review':
        result['candidate_id'] = task['input']['candidate']['candidate_id']
        if decision: result['decision'] = decision
    if index == 5:
        result['parent_candidate_id'] = task['input']['candidate']['candidate_id']
        result['feedback_review_id'] = task['input']['feedback']['review_id']
    execute(client, task, req['worker_id'], result)


def test_invalid_workflow_rejected_before_output_or_network(client, monkeypatch, tmp_path):
    monkeypatch.setattr(ev.Client, 'request', lambda *a, **k: pytest.fail('unexpected network'))
    out = tmp_path / 'invalid.json'
    with pytest.raises(ValueError):
        ev.evaluate(cfg(client, workflow='invalid'), out)
    assert not out.exists()


@pytest.mark.parametrize('workflow', ['v1', 'three-role-v2'])
def test_round_workflow_opt_in_and_lost_ack_reuses_exact_key(client, admin, monkeypatch, tmp_path, workflow):
    original = ev.Client.request; calls = []
    def request(self, method, path, **kwargs):
        result = original(self, method, path, **kwargs)
        if method == 'POST' and path.endswith('/rounds'):
            calls.append((kwargs['key'], kwargs['body'].copy()))
            if len(calls) == 1: raise ev.TransportFailure('transport_error')
        return result
    monkeypatch.setattr(ev.Client, 'request', request)
    config = replace(cfg(client, workflow=workflow), timeout=.3, poll_interval=.02)
    result = ev.evaluate(config, tmp_path / (workflow + '.json'))
    assert len(calls) == 2 and calls[0] == calls[1]
    assert ('workflow' not in calls[0][1]) if workflow == 'v1' else calls[0][1]['workflow'] == workflow
    row = admin.execute('SELECT workflow, request_key FROM storytelling.rounds').fetchone()
    assert row == (workflow, calls[0][0])
    assert result['operator_declared_context']['workflow'] == workflow
    assert not result['context_independently_verified']
    assert admin.execute('SELECT count(*) FROM storytelling.rounds').fetchone()[0] == 1


@pytest.mark.parametrize('outcome', ['initial', 'revised', 'rejected'])
def test_v2_real_http_fixed_worker_integrity(client, admin, postgres, monkeypatch, tmp_path, outcome):
    database_env(monkeypatch, postgres)
    config = cfg(client, workflow='three-role-v2')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(ev.evaluate, config, tmp_path / (outcome + '.json'), verify_db=True)
        for _ in range(300):
            row = admin.execute("SELECT id FROM storytelling.rounds WHERE workflow='three-role-v2'").fetchone()
            if row: break
            time.sleep(.02)
        assert row, 'evaluator did not create v2 round'
        rid = str(row[0])
        for i in range(4): stage(client, postgres, rid, i)
        stage(client, postgres, rid, 4, 'approve' if outcome == 'initial' else 'reject')
        if outcome != 'initial':
            stage(client, postgres, rid, 5)
            stage(client, postgres, rid, 6, 'approve' if outcome == 'revised' else 'reject')
        tick(postgres, rid)
        result = future.result(timeout=20)
    case = result['cases'][0]
    assert case['outcome'] == ('rejected' if outcome == 'rejected' else 'completed'), case
    assert case['database']['status'] == 'passed', case
    assert len(case['database']['tasks']) == (5 if outcome == 'initial' else 7)
    assert result['operator_declared_context']['workflow'] == 'three-role-v2'
    assert not result['context_independently_verified']
    assert json.loads((tmp_path / (outcome + '.json')).read_text()) == result


@pytest.mark.parametrize('corruption', ['candidate_author', 'candidate_text', 'contribution_author', 'contribution_text', 'contribution_role', 'task_status'])
def test_verifier_rejects_corrupted_persisted_lineage(client, admin, postgres, monkeypatch, corruption):
    database_env(monkeypatch, postgres)
    story = client.post('/api/stories', json={'title':'integrity', **ev.SEED}).json()
    response = client.post(f'/api/stories/{story["id"]}/rounds', headers={'Idempotency-Key':'integrity'},
                           json={'prompt':ev.PROMPT, 'workflow':'three-role-v2'})
    rid = response.json()['id']
    for i in range(4): stage(client, postgres, rid, i)
    stage(client, postgres, rid, 4, 'approve'); tick(postgres, rid)
    current = client.get(f'/api/stories/{story["id"]}').json()
    round_result = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert ev.verify_database(current, round_result, workflow='three-role-v2')['status'] == 'passed'
    if corruption in ('candidate_author', 'candidate_text'):
        key = 'author_worker_id' if corruption == 'candidate_author' else 'text'
        admin.execute("UPDATE storytelling.tasks SET stage_input=jsonb_set(stage_input, %s, to_jsonb(%s::text)) WHERE round_id=%s AND stage_key='review:1'", (["candidate",key], 'tampered', rid))
    elif corruption in ('contribution_author', 'contribution_text'):
        key = 'author_worker_id' if corruption == 'contribution_author' else 'text'
        admin.execute("UPDATE storytelling.tasks SET stage_input=jsonb_set(stage_input, %s, to_jsonb(%s::text)) WHERE round_id=%s AND stage_key='synthesis'", (['contributions','0',key], 'tampered', rid))
    elif corruption == 'contribution_role':
        admin.execute("UPDATE storytelling.v2_results SET result=jsonb_set(result, '{role}', '\"continuity\"') WHERE round_id=%s AND stage_key='contribution:plot'", (rid,))
    else:
        admin.execute("UPDATE storytelling.tasks SET status='failed' WHERE round_id=%s AND stage_key='contribution:plot'", (rid,))
    with pytest.raises(ev.EvaluationError):
        ev.verify_database(current, round_result, workflow='three-role-v2')


def test_partial_failed_v2_is_not_reported_as_verified_success(client, admin, postgres, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(ev.evaluate, cfg(client, workflow='three-role-v2'), tmp_path/'failed.json', verify_db=True)
        for _ in range(300):
            row = admin.execute("SELECT id FROM storytelling.rounds WHERE workflow='three-role-v2'").fetchone()
            if row: break
            time.sleep(.02)
        assert row
        rid = str(row[0])
        tick(postgres, rid)
        admin.execute("UPDATE storytelling.tasks SET status='cancelled' WHERE round_id=%s", (rid,))
        admin.execute("UPDATE storytelling.rounds SET status='failed',outcome_code='fixture_failure',outcome_message='Fixture failure',finished_at=clock_timestamp() WHERE id=%s", (rid,))
        result = future.result(timeout=20)
    case = result['cases'][0]
    assert case['outcome'] == 'failed' and result['summary']['successful_rounds'] == 0
    assert case['final_version'] == 0


def test_verify_db_refuses_admin_role_before_workload(client, postgres, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    monkeypatch.setenv('PGUSER', postgres['admin']['user'])
    monkeypatch.delenv('PGPASSWORD', raising=False)
    original = ev.Client.request
    def request(self, method, path, **kwargs):
        assert method != 'POST', 'workload must not start'
        return original(self, method, path, **kwargs)
    monkeypatch.setattr(ev.Client, 'request', request)
    result = ev.evaluate(cfg(client, workflow='three-role-v2'), tmp_path/'admin.json', verify_db=True)
    assert result['run_error'] == 'runtime_login_required'
    assert 'workload_started_at' not in result


def test_missing_v2_verification_grant_stops_before_story_creation(client, admin, postgres, monkeypatch, tmp_path):
    database_env(monkeypatch, postgres)
    admin.execute('REVOKE SELECT ON storytelling.v2_generation_starts FROM story_app')
    try:
        result = ev.evaluate(cfg(client, workflow='three-role-v2'), tmp_path/'missing-grant.json', verify_db=True)
        assert result.get('run_error') and 'workload_started_at' not in result
        assert admin.execute('SELECT count(*) FROM storytelling.stories').fetchone()[0] == 0
    finally:
        admin.execute('GRANT SELECT ON storytelling.v2_generation_starts TO story_app')
