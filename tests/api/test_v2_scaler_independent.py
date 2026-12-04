"""Independent v2 scaling checks on disposable PostgreSQL and fake Kubernetes."""
import copy
import pytest
import psycopg
from story_api.scaler import queue_stats, sample, ScaleConflict
from story_api.scaling_policy import ScalingConfig, ScalingState, QueueStats
from test_scaling import connect, worker_deployment, scale_object
from test_v2_integration import create, tick, stage, claim


@pytest.fixture(autouse=True)
def clean(admin):
    admin.execute('TRUNCATE storytelling.stories CASCADE')


def target():
    d = worker_deployment()
    env = d['spec']['template']['spec']['containers'][0]['env']
    env.extend([{'name': 'WORKFLOW', 'value': 'three-role-v2'},
                {'name': 'WORKER_CAPABILITIES', 'value': 'contribute:plot,synthesize,review:candidate'}])
    return d


class FakeKube:
    def __init__(self, deployment=None):
        self.d = deployment or target()
        self.s = scale_object()
        self.patches = []
        self.conflict = False
    def deployment(self): return copy.deepcopy(self.d)
    def scale(self): return copy.deepcopy(self.s)
    def set_replicas(self, snapshot, replicas):
        if self.conflict: raise ScaleConflict()
        self.patches.append(replicas)
        self.s['spec']['replicas'] = replicas
        self.d['spec']['replicas'] = replicas
        self.d['status'].update(updatedReplicas=replicas, replicas=replicas, availableReplicas=replicas)


def stats(db):
    return queue_stats(db, workflow='three-role-v2', role='plot')


def test_role_queue_and_shared_phase_from_actual_round(client, admin, postgres):
    _, rid = create(client)
    tick(postgres, rid)
    with connect(postgres) as db:
        q = stats(db)
        assert (q.pending, q.leased, q.pending_reviews) == (1, 0, 0)  # only plot, not 3 roles
        for i in range(3): stage(client, postgres, rid, i)
        tick(postgres, rid)
        q = stats(db)
        assert (q.pending, q.leased, q.pending_reviews) == (1, 0, 0)  # synthesis
        stage(client, postgres, rid, 3)
        tick(postgres, rid)
        q = stats(db)
        assert (q.pending, q.leased, q.pending_reviews) == (1, 0, 1)  # candidate review


@pytest.mark.parametrize('obsolete', ['terminal', 'deadline', 'stale_story', 'stale_task', 'snapshot', 'exhausted'])
def test_obsolete_plot_work_excluded(client, admin, postgres, obsolete):
    story, rid = create(client); tick(postgres, rid)
    if obsolete == 'terminal': admin.execute("UPDATE storytelling.rounds SET status='failed' WHERE id=%s", (rid,))
    elif obsolete == 'deadline': admin.execute("UPDATE storytelling.rounds SET deadline=clock_timestamp()-interval '1 second' WHERE id=%s", (rid,))
    elif obsolete == 'stale_story': admin.execute('UPDATE storytelling.stories SET version=version+1 WHERE id=%s', (story['id'],))
    elif obsolete == 'stale_task': admin.execute("UPDATE storytelling.tasks SET base_version=base_version+1 WHERE round_id=%s AND stage_key='contribution:plot'", (rid,))
    elif obsolete == 'snapshot': admin.execute('DELETE FROM storytelling.story_versions WHERE story_id=%s', (story['id'],))
    else: admin.execute("UPDATE storytelling.tasks SET attempts=2 WHERE round_id=%s AND stage_key='contribution:plot'", (rid,))
    with connect(postgres) as db: assert stats(db) == QueueStats(0, 0, 0, 0)


def test_valid_second_lease_counted_and_prevents_downscale(client, admin, postgres):
    _, rid = create(client); tick(postgres, rid)
    first = claim(client, 'first', 'contribute:plot').json()
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['task_id'],))
    second = claim(client, 'second', 'contribute:plot').json()
    assert second['attempt'] == 2
    kube = FakeKube(); kube.s['spec']['replicas'] = 2; kube.d['spec']['replicas'] = 2
    kube.d['status'].update(updatedReplicas=2, replicas=2, availableReplicas=2)
    with connect(postgres) as db:
        q = stats(db); assert (q.pending, q.leased) == (0, 1)
        out = sample(db, kube, ScalingConfig(cooldown=10), ScalingState(0), 100, apply=True, workflow='three-role-v2')
        assert out['desired'] == 2 and not kube.patches


@pytest.mark.parametrize('mutation', ['v1', 'wrong_cap', 'mixed_role', 'duplicate', 'env_from'])
def test_unsafe_target_never_patches(client, admin, postgres, mutation):
    _, rid = create(client); tick(postgres, rid)
    d = target(); container = d['spec']['template']['spec']['containers'][0]; env = container['env']
    if mutation == 'v1': env[1]['value'] = 'v1'
    elif mutation == 'wrong_cap': env[2]['value'] = 'contribute:continuity,synthesize,review:candidate'
    elif mutation == 'mixed_role': env[2]['value'] += ',contribute:continuity'
    elif mutation == 'duplicate': env.append({'name': 'WORKFLOW', 'value': 'three-role-v2'})
    else: container['envFrom'] = [{'configMapRef': {'name': 'unverified-config'}}]
    kube = FakeKube(d)
    with connect(postgres) as db:
        with pytest.raises((ValueError, RuntimeError)):
            sample(db, kube, ScalingConfig(cooldown=10), ScalingState(0), 100, apply=True, workflow='three-role-v2')
    assert not kube.patches


def test_cas_conflict_does_not_advance_and_db_loss_never_patches(client, admin, postgres):
    for _ in range(2):
        _, rid = create(client); tick(postgres, rid)
    kube, state = FakeKube(), ScalingState(0)
    kube.conflict = True
    with connect(postgres) as db:
        with pytest.raises(ScaleConflict):
            sample(db, kube, ScalingConfig(cooldown=10), state, 100, apply=True, workflow='three-role-v2')
        assert not kube.patches and state.last_change == 0
        db.close()
        kube.conflict = False
        with pytest.raises(psycopg.Error):
            sample(db, kube, ScalingConfig(cooldown=10), state, 101, apply=True, workflow='three-role-v2')
    assert not kube.patches


def test_default_v1_apply_remains_blocked_on_schema5(client, admin, postgres):
    from test_tasks import seed_task
    for _ in range(2): seed_task(client, admin)
    from test_scaling import worker_deployment
    kube = FakeKube(worker_deployment())
    with connect(postgres) as db:
        with pytest.raises(RuntimeError, match='disabled with the v2 schema'):
            sample(db, kube, ScalingConfig(cooldown=10), ScalingState(0), 100, apply=True)
    assert not kube.patches


def test_fake_kube_scale_up_cooldown_then_idle_down(client, admin, postgres):
    for _ in range(2):
        _, rid = create(client); tick(postgres, rid)
    kube, state, cfg = FakeKube(), ScalingState(0), ScalingConfig(cooldown=10)
    with connect(postgres) as db:
        first = sample(db, kube, cfg, state, 10, apply=True, workflow='three-role-v2')
        assert first['desired'] == 2 and kube.patches == [2]
        admin.execute("UPDATE storytelling.rounds SET status='failed'")
        sample(db, kube, cfg, state, 15, apply=True, workflow='three-role-v2')
        assert kube.patches == [2]
        sample(db, kube, cfg, state, 20, apply=True, workflow='three-role-v2')
        sample(db, kube, cfg, state, 30, apply=True, workflow='three-role-v2')
        assert kube.patches == [2, 1]


def test_expired_second_attempt_excluded_but_live_second_counted(client, admin, postgres):
    _, rid = create(client); tick(postgres, rid)
    first = claim(client, 'one', 'contribute:plot').json()
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (first['task_id'],))
    second = claim(client, 'two', 'contribute:plot').json()
    assert second['attempt'] == 2
    with connect(postgres) as db:
        assert stats(db).leased == 1
        admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (second['task_id'],))
        assert stats(db) == QueueStats(0, 0, 0, 0)


def test_v1_work_is_not_counted_by_v2_pool(client, admin, postgres):
    from test_tasks import seed_task
    seed_task(client, admin)
    with connect(postgres) as db:
        assert queue_stats(db).pending == 1
        assert stats(db) == QueueStats(0, 0, 0, 0)


def test_shared_review_count_does_not_prove_worker_eligibility(client, admin, postgres):
    _, rid = create(client)
    for i in range(4): stage(client, postgres, rid, i)
    tick(postgres, rid)
    assert claim(client, 'worker-plot', 'review:candidate').status_code == 204
    with connect(postgres) as db:
        assert stats(db).pending_reviews == 1


def test_v2_renderer_explicit_observe_only_and_named_target(tmp_path):
    import yaml
    from scripts.render_scaler import render
    output = render('co3219-story-api:git-reviewed', 'story-worker-plot', tmp_path / 'v2',
                    minimum=1, maximum=2, workflow='three-role-v2')
    docs = list(yaml.safe_load_all((output / 'scaler.yaml').read_text()))
    role = next(d for d in docs if d['kind'] == 'Role')
    assert all(rule['resourceNames'] == ['story-worker-plot'] for rule in role['rules'])
    assert role['rules'][1]['verbs'] == ['get', 'patch']
    container = next(d for d in docs if d['kind'] == 'Deployment')['spec']['template']['spec']['containers'][0]
    assert container['args'][-2:] == ['--workflow', 'three-role-v2']
    assert '--apply' not in container['args']
    with pytest.raises(ValueError):
        render('co3219-story-api:git-reviewed', 'story-worker-plot', tmp_path / 'bad',
               minimum=1, maximum=3, workflow='three-role-v2')


def test_shared_revision_queue_and_post_revision_review(client, admin, postgres):
    _, rid = create(client)
    for i in range(4): stage(client, postgres, rid, i)
    stage(client, postgres, rid, 4, 'reject'); tick(postgres, rid)
    with connect(postgres) as db:
        q = stats(db); assert (q.pending, q.leased, q.pending_reviews) == (1, 0, 0)
    stage(client, postgres, rid, 5); tick(postgres, rid)
    with connect(postgres) as db:
        q = stats(db); assert (q.pending, q.leased, q.pending_reviews) == (1, 0, 1)
