"""Upgrade pre-v2 v1 data in a disposable database, then exercise HTTP replay."""
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[2]


def test_upgrade_preserves_v1_inflight_history_receipt_and_defaults(postgres, admin, servers):
    name = 'upgrade_' + uuid4().hex
    admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    config = postgres['admin'] | {'dbname': name}
    env = postgres['env'] | {'PGDATABASE': name, 'PGUSER': postgres['admin']['user'], 'PGPASSWORD': ''}
    psql = Path(os.environ.get('POSTGRES_BIN', '/opt/homebrew/opt/postgresql@17/bin')) / 'psql'
    def apply(path):
        subprocess.run([str(psql), '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(path)],
                       env=env, check=True, capture_output=True, text=True, timeout=15)
    try:
        for path in sorted((ROOT / 'migrations').glob('00[1-4]_*.sql')):
            apply(path)
        ids = [uuid4() for _ in range(9)]
        story, done, active, task, lease, submission, event, active_task, active_lease = ids
        payload = {'worker_id': 'legacy-worker', 'lease_id': str(lease), 'submission_id': str(submission),
                   'base_version': 0, 'result': {'type': 'proposal', 'text': 'Saved legacy proposal.'}}
        receipt = {'status': 'recorded', 'submission_id': str(submission), 'task_id': str(task)}
        with psycopg.connect(**config, autocommit=True) as db:
            db.execute("INSERT INTO storytelling.stories(id,title,content,version) VALUES (%s,'Old','Old text',1)", (story,))
            db.execute("INSERT INTO storytelling.rounds(id,story_id,base_version,request,status,request_key,request_payload) VALUES (%s,%s,0,'Old request','committed','old-key',%s)", (done,story,Jsonb({'prompt':'Old request'})))
            db.execute("INSERT INTO storytelling.rounds(id,story_id,base_version,request,status) VALUES (%s,%s,1,'Active','running')", (active,story))
            db.execute("INSERT INTO storytelling.story_versions(story_id,version,content,facts,round_id) VALUES (%s,0,'Seed','[]',NULL),(%s,1,'Old text','[]',%s)", (story,story,done))
            db.execute("INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,status,worker_id,lease_id,lease_expires_at) VALUES (%s,%s,'propose',0,'{}','Old','completed','legacy-worker',%s,clock_timestamp()-interval '1 second')", (task,done,lease))
            db.execute("INSERT INTO storytelling.submissions(id,task_id,worker_id,lease_id,base_version,request_body,acknowledgement) VALUES (%s,%s,'legacy-worker',%s,0,%s,%s)", (submission,task,lease,Jsonb(payload),Jsonb(receipt)))
            db.execute("INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,status,worker_id,lease_id,lease_expires_at) VALUES (%s,%s,'propose',1,'{}','Active','leased','active-worker',%s,clock_timestamp()+interval '300 seconds')", (active_task,active,active_lease))
            db.execute("INSERT INTO storytelling.task_leases(id,task_id,worker_id,expires_at) VALUES (%s,%s,'active-worker',clock_timestamp()+interval '300 seconds')", (active_lease,active_task))
            db.execute("INSERT INTO storytelling.round_events(id,round_id,kind,payload) VALUES (%s,%s,'proposal_recorded','{}')", (event,done))
        apply(ROOT / 'migrations/005_three_role_v2.sql')
        apply(ROOT / 'migrations/005_three_role_v2.sql')
        apply(ROOT / 'scripts/bootstrap_runtime_role.sql')
        with psycopg.connect(**config, autocommit=True) as db:
            assert db.execute('SELECT workflow,status FROM storytelling.rounds WHERE id=%s',(done,)).fetchone()==('v1','committed')
            assert db.execute('SELECT workflow,status FROM storytelling.rounds WHERE id=%s',(active,)).fetchone()==('v1','running')
            assert db.execute('SELECT version,content,round_id FROM storytelling.story_versions WHERE story_id=%s ORDER BY version',(story,)).fetchall()==[(0,'Seed',None),(1,'Old text',done)]
            assert db.execute('SELECT status,worker_id,lease_id FROM storytelling.tasks WHERE id=%s',(active_task,)).fetchone()==('leased','active-worker',active_lease)
            assert db.execute('SELECT count(*) FROM storytelling.task_leases WHERE id=%s',(active_lease,)).fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM storytelling.round_events WHERE id=%s',(event,)).fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM storytelling.schema_migrations WHERE version=5').fetchone()[0]==1
            assert db.execute("SELECT has_table_privilege('story_app','storytelling.v2_results','INSERT'),has_table_privilege('story_app','storytelling.v2_results','UPDATE')").fetchone()==(True,False)
        with servers(PGDATABASE=name) as client:
            replay=client.post(f'/v1/tasks/{task}/result',json=payload)
            assert replay.status_code==200 and replay.json()==receipt, replay.text
            fresh=client.post('/api/stories',json={'title':'Default','content':'Start','facts':[]}).json()
            response=client.post(f'/api/stories/{fresh["id"]}/rounds',headers={'Idempotency-Key':str(uuid4())},json={'prompt':'Continue.'})
            assert response.status_code==202, response.text
            with psycopg.connect(**config) as db:
                assert db.execute('SELECT workflow FROM storytelling.rounds WHERE id=%s',(response.json()['id'],)).fetchone()[0]=='v1'
    finally:
        admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
