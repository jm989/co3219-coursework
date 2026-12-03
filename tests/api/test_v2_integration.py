"""Approved v2 contract exercised over real HTTP and disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / 'docs/contracts/three-role-v2-proposed.json').read_text())


@pytest.fixture(autouse=True)
def clean_v2_state(admin):
    admin.execute('TRUNCATE storytelling.stories CASCADE')


def tick(postgres, rid):
    result = subprocess.run([sys.executable, '-m', 'story_api.coordinator', '--once', '--round', rid],
                            cwd=ROOT, env=postgres['env'] | {'PYTHONPATH': str(ROOT)},
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def create(client):
    response = client.post('/api/stories', json={'title': 'Fixture', 'content': 'At the station.', 'facts': []})
    assert response.status_code == 201, response.text
    story = response.json()
    response = client.post(f'/api/stories/{story["id"]}/rounds', headers={'Idempotency-Key': str(uuid4())},
                           json={'workflow': 'three-role-v2', 'prompt': 'Find the drive.'})
    assert response.status_code == 202, response.text
    return story, response.json()['id']


def claim(client, worker, capability):
    return client.post('/v2/tasks/claim', json={'worker_id': worker, 'workflow': 'three-role-v2',
                                                 'capabilities': [capability]})


def execute(client, task, worker, result):
    base = f'/v2/tasks/{task["task_id"]}'
    start = {'worker_id': worker, 'lease_id': task['lease_id']}
    response = client.post(base + '/generation-start', json=start)
    assert response.status_code == 200 and response.json()['dispatch_granted'] is True, response.text
    repeated = client.post(base + '/generation-start', json=start)
    assert repeated.status_code == 409 and repeated.json()['error']['code'] == 'generation_already_started'
    body = start | {'submission_id': str(uuid4()), 'base_version': task['base_version'], 'result': result}
    response = client.post(base + '/result', json=body)
    assert response.status_code == 200, response.text
    return body, response.json()


def stage(client, postgres, rid, index, decision=None):
    tick(postgres, rid)
    example = FIXTURE['stages'][index]
    req = example['claim']['request']
    response = claim(client, req['worker_id'], req['capabilities'][0])
    assert response.status_code == 200, response.text
    task = response.json()
    assert task['stage_key'] == example['stage_key'] and task['round_prompt'] == 'Find the drive.'
    assert task['story_id'] and task['round_id'] == rid and task['base_version'] == 0
    assert task['story_context'] == {'text': 'At the station.', 'facts': []}
    result = dict(example['submission']['request']['result'])
    if result['type'] == 'review':
        result['candidate_id'] = task['input']['candidate']['candidate_id']
        if decision:
            result['decision'] = decision
    if index == 5:
        result['parent_candidate_id'] = task['input']['candidate']['candidate_id']
        result['feedback_review_id'] = task['input']['feedback']['review_id']
    body, receipt = execute(client, task, req['worker_id'], result)
    return task, body, receipt


def assert_history(admin, story, rid, expected):
    assert admin.execute('SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s', (rid,)).fetchone()[0] == expected
    assert admin.execute('SELECT version FROM storytelling.stories WHERE id=%s', (story['id'],)).fetchone()[0] == expected


@pytest.mark.parametrize('outcome', ['initial_approval', 'revision_approval', 'revision_rejection'])
def test_v2_stage_paths_and_replay(client, admin, postgres, outcome):
    story, rid = create(client)
    saved = []
    for index in range(4):
        saved.append(stage(client, postgres, rid, index))
    saved.append(stage(client, postgres, rid, 4, 'approve' if outcome == 'initial_approval' else 'reject'))
    if outcome != 'initial_approval':
        saved.append(stage(client, postgres, rid, 5))
        saved.append(stage(client, postgres, rid, 6, 'approve' if outcome == 'revision_approval' else 'reject'))
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: tick(postgres, rid), range(3)))
    tick(postgres, rid)  # fresh coordinator process after terminal
    expected = 0 if outcome == 'revision_rejection' else 1
    assert_history(admin, story, rid, expected)
    view = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert view['status'] == ('rejected' if not expected else 'completed')
    for task, body, receipt in saved:
        response = client.post(f'/v2/tasks/{task["task_id"]}/result', json=body)
        assert response.status_code == 200 and response.json() == receipt
    assert len(saved) == (5 if outcome == 'initial_approval' else 7)
    events = admin.execute('SELECT stage_key, attempt, kind FROM storytelling.v2_events WHERE round_id=%s', (rid,)).fetchall()
    assert events and len(events) == len(set(events))


def test_v2_role_version_and_identity_isolation(client, admin, postgres):
    story, rid = create(client)
    tick(postgres, rid)
    assert client.post('/v1/tasks/claim', json={'worker_id': 'v1-only', 'capabilities': ['propose']}).status_code == 204
    assert claim(client, 'wrong-role', 'synthesize').status_code == 204
    response = claim(client, 'shared-worker', 'contribute:plot')
    assert response.status_code == 200, response.text
    task = response.json()
    assert claim(client, 'shared-worker', 'contribute:plot').json() == task
    assert client.post('/v1/tasks/claim', json={'worker_id': 'shared-worker', 'capabilities': ['propose']}).status_code == 204
    wrong = client.post(f'/v2/tasks/{task["task_id"]}/result', json={
        'worker_id': 'shared-worker', 'lease_id': task['lease_id'], 'submission_id': str(uuid4()),
        'base_version': 0, 'result': {'type': 'contribution', 'role': 'plot', 'text': 'x'}})
    assert wrong.status_code == 409 and wrong.json()['error']['code'] == 'generation_not_started'


def test_generation_start_race_one_grant_and_no_result_leak(client, admin, postgres):
    _, rid = create(client)
    tick(postgres, rid)
    response = claim(client, 'grant-race', 'contribute:plot')
    assert response.status_code == 200
    task = response.json()
    payload = {'worker_id': 'grant-race', 'lease_id': task['lease_id']}
    path = f'/v2/tasks/{task["task_id"]}/generation-start'
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post(path, json=payload), range(4)))
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409]
    assert sum(r.json().get('dispatch_granted') is True for r in responses) == 1
    assert all(r.json()['error']['code'] == 'generation_already_started' for r in responses if r.status_code == 409)


def test_each_candidate_author_cannot_review(client, admin, postgres):
    _, rid = create(client)
    for index in range(4):
        stage(client, postgres, rid, index)
    tick(postgres, rid)
    assert claim(client, 'worker-plot', 'review:candidate').status_code == 204
    stage(client, postgres, rid, 4, 'reject')
    stage(client, postgres, rid, 5)
    tick(postgres, rid)
    assert claim(client, 'worker-character', 'review:candidate').status_code == 204
    stage(client, postgres, rid, 6, 'approve')


def test_v2_replay_conflict_and_round_key_workflow(client, admin, postgres):
    story, rid = create(client)
    task, body, receipt = stage(client, postgres, rid, 0)
    altered = body | {'result': body['result'] | {'text': 'different result'}}
    response = client.post(f'/v2/tasks/{task["task_id"]}/result', json=altered)
    assert response.status_code == 409 and response.json()['error']['code'] == 'submission_conflict'
    replay = client.post(f'/v2/tasks/{task["task_id"]}/result', json=body)
    assert replay.status_code == 200 and replay.json() == receipt


def test_final_lease_remains_usable_and_receipt_survives_expiry(client, admin, postgres):
    story, rid = create(client)
    tick(postgres, rid)
    first = claim(client, 'attempt-one', 'contribute:plot').json()
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['task_id'],))
    admin.execute("UPDATE storytelling.task_leases SET created_at=clock_timestamp()-interval '301 seconds', expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['lease_id'],))
    second_response = claim(client, 'attempt-two', 'contribute:plot')
    assert second_response.status_code == 200, second_response.text
    second = second_response.json()
    assert second['task_id'] == first['task_id'] and second['lease_id'] != first['lease_id'] and second['attempt'] == 2
    tick(postgres, rid)
    result = {'type': 'contribution', 'role': 'plot', 'text': 'A light returns.'}
    body, receipt = execute(client, second, 'attempt-two', result)
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (second['task_id'],))
    replay = client.post(f'/v2/tasks/{second["task_id"]}/result', json=body)
    assert replay.status_code == 200 and replay.json() == receipt
    assert_history(admin, story, rid, 0)


def test_common_round_and_lease_cutoff_precedes_lease_expired(client, admin, postgres):
    story, rid = create(client)
    tick(postgres, rid)
    task = claim(client, 'expired-worker', 'contribute:plot').json()
    admin.execute("UPDATE storytelling.rounds SET deadline=clock_timestamp()-interval '1 second' WHERE id=%s", (rid,))
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (task['task_id'],))
    start = {'worker_id': 'expired-worker', 'lease_id': task['lease_id']}
    response = client.post(f'/v2/tasks/{task["task_id"]}/generation-start', json=start)
    assert response.status_code == 409 and response.json()['error']['code'] == 'round_expired'
    body = start | {'submission_id': str(uuid4()), 'base_version': 0,
                    'result': {'type': 'contribution', 'role': 'plot', 'text': 'A light returns.'}}
    response = client.post(f'/v2/tasks/{task["task_id"]}/result', json=body)
    assert response.status_code == 409 and response.json()['error']['code'] == 'round_expired'
    assert_history(admin, story, rid, 0)


def test_approval_before_deadline_cannot_commit_after_lock_wait(client, admin, postgres):
    import time
    import psycopg
    story, rid = create(client)
    for index in range(4):
        stage(client, postgres, rid, index)
    task, body, receipt = stage(client, postgres, rid, 4, 'approve')
    admin.execute("UPDATE storytelling.rounds SET deadline=clock_timestamp()+interval '2 seconds' WHERE id=%s", (rid,))
    with psycopg.connect(**postgres['admin']) as locker:
        locker.execute('SELECT id FROM storytelling.rounds WHERE id=%s FOR UPDATE', (rid,))
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(tick, postgres, rid)
            for _ in range(100):
                waiting = admin.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name='co3219-coordinator' AND wait_event_type='Lock'").fetchone()[0]
                if waiting:
                    break
                time.sleep(0.05)
            assert waiting, 'coordinator did not block on held round lock'
            for _ in range(150):
                if admin.execute('SELECT clock_timestamp() >= deadline FROM storytelling.rounds WHERE id=%s', (rid,)).fetchone()[0]:
                    break
                time.sleep(0.05)
            else:
                pytest.fail('round deadline did not pass')
            locker.commit()
            future.result(timeout=15)
    assert_history(admin, story, rid, 0)
    view = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert view['status'] == 'failed'
    response = client.post(f'/v2/tasks/{task["task_id"]}/result', json=body)
    assert response.status_code == 200 and response.json() == receipt


def test_concurrent_cross_version_claims_share_one_worker_lease(client, admin, postgres):
    _, v2_round = create(client)
    v1_story = client.post('/api/stories', json={'title': 'v1', 'content': 'Before.', 'facts': []}).json()
    response = client.post(f'/api/stories/{v1_story["id"]}/rounds', headers={'Idempotency-Key': str(uuid4())}, json={'prompt': 'Continue.'})
    assert response.status_code == 202
    v1_round = response.json()['id']
    tick(postgres, v1_round)
    tick(postgres, v2_round)
    import threading
    gate = threading.Barrier(2)
    def compete(version):
        gate.wait(timeout=5)
        if version == 1:
            return client.post('/v1/tasks/claim', json={'worker_id': 'same-identity', 'capabilities': ['propose']})
        return claim(client, 'same-identity', 'contribute:plot')
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(compete, [1, 2]))
    assert sorted(r.status_code for r in responses) == [200, 204]
    assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE worker_id=%s AND status='leased' AND lease_expires_at>clock_timestamp()", ('same-identity',)).fetchone()[0] == 1


def test_migration_replay_preserves_v1_and_runtime_grants(client, admin, postgres):
    story = client.post('/api/stories', json={'title': 'legacy', 'content': 'Before migration replay.', 'facts': []}).json()
    prior = admin.execute('SELECT id, version, content, facts FROM storytelling.stories WHERE id=%s', (story['id'],)).fetchone()
    migration = ROOT / 'migrations/005_three_role_v2.sql'
    pg_bin = Path(os.environ.get('POSTGRES_BIN', '/opt/homebrew/opt/postgresql@17/bin'))
    for _ in range(2):
        subprocess.run([str(pg_bin / 'psql'), '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(migration)],
                       env=postgres['env'] | {'PGUSER': postgres['admin']['user'], 'PGPASSWORD': ''},
                       check=True, capture_output=True, text=True, timeout=15)
    assert admin.execute('SELECT id, version, content, facts FROM storytelling.stories WHERE id=%s', (story['id'],)).fetchone() == prior
    assert admin.execute('SELECT count(*) FROM storytelling.schema_migrations WHERE version=5').fetchone()[0] == 1
    for table in ('v2_generation_starts', 'v2_results', 'v2_events'):
        grants = admin.execute("SELECT has_table_privilege('story_app',%s,'SELECT'), has_table_privilege('story_app',%s,'INSERT'), has_table_privilege('story_app',%s,'UPDATE'), has_table_privilege('story_app',%s,'DELETE')", (f'storytelling.{table}',) * 4).fetchone()
        assert grants == (True, True, False, False)
    assert not admin.execute("SELECT has_table_privilege('story_app','storytelling.schema_migrations','SELECT')").fetchone()[0]


def test_expired_v1_lease_released_for_v2_claim(client, admin, postgres):
    _, rid = create(client)
    v1 = client.post('/api/stories', json={'title': 'old', 'content': 'Seed.', 'facts': []}).json()
    r = client.post(f'/api/stories/{v1["id"]}/rounds', headers={'Idempotency-Key': str(uuid4())}, json={'prompt': 'Continue.'})
    tick(postgres, r.json()['id'])
    tick(postgres, rid)
    first = client.post('/v1/tasks/claim', json={'worker_id': 'same-identity', 'capabilities': ['propose']}).json()
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['task_id'],))
    result = claim(client, 'same-identity', 'contribute:plot')
    assert result.status_code == 200 and result.json()['round_id'] == rid, result.text


def test_expired_second_lease_exhausts_without_commit(client, admin, postgres):
    story, rid = create(client)
    tick(postgres, rid)
    first = claim(client, 'expired-one', 'contribute:plot').json()
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['task_id'],))
    second = claim(client, 'expired-two', 'contribute:plot').json()
    assert second['attempt'] == 2
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (second['task_id'],))
    tick(postgres, rid)
    status = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert status['status'] == 'failed'
    assert claim(client, 'expired-three', 'contribute:plot').status_code == 204
    assert_history(admin, story, rid, 0)


def test_stale_claimed_task_cannot_record_or_append(client, admin, postgres):
    story, rid = create(client)
    tick(postgres, rid)
    task = claim(client, 'stale-worker', 'contribute:plot').json()
    start = {'worker_id': 'stale-worker', 'lease_id': task['lease_id']}
    assert client.post(f'/v2/tasks/{task["task_id"]}/generation-start', json=start).status_code == 200
    admin.execute("UPDATE storytelling.stories SET version=version+1,content='External update' WHERE id=%s", (story['id'],))
    body = start | {'submission_id': str(uuid4()), 'base_version': 0,
                    'result': {'type': 'contribution', 'role': 'plot', 'text': 'stale'}}
    response = client.post(f'/v2/tasks/{task["task_id"]}/result', json=body)
    assert response.status_code == 409 and response.json()['error']['code'] == 'stale_version'
    tick(postgres, rid)
    assert admin.execute('SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s', (rid,)).fetchone()[0] == 0
    assert admin.execute('SELECT version,content FROM storytelling.stories WHERE id=%s', (story['id'],)).fetchone() == (1, 'External update')


@pytest.mark.parametrize(('boundary', 'expected'), [('lease', 'lease_expired'), ('round', 'round_expired')])
def test_consumed_start_after_expiry_has_no_second_grant(client, admin, postgres, boundary, expected):
    story, rid = create(client)
    tick(postgres, rid)
    task = claim(client, 'start-expiry', 'contribute:plot').json()
    payload = {'worker_id': 'start-expiry', 'lease_id': task['lease_id']}
    path = f'/v2/tasks/{task["task_id"]}/generation-start'
    first = client.post(path, json=payload)
    assert first.status_code == 200 and first.json()['dispatch_granted'] is True
    if boundary == 'lease':
        admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (task['task_id'],))
    else:
        admin.execute("UPDATE storytelling.rounds SET deadline=clock_timestamp()-interval '1 second' WHERE id=%s", (rid,))
    again = client.post(path, json=payload)
    assert again.status_code == 409 and again.json()['error']['code'] == expected
    assert admin.execute('SELECT count(*) FROM storytelling.v2_generation_starts WHERE lease_id=%s', (task['lease_id'],)).fetchone()[0] == 1
    assert_history(admin, story, rid, 0)
