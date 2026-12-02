"""Persistent round integration: actual API, coordinator processes and fixed workers."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import pytest
from worker.task_api import TaskApi
from worker.task_result import build_task_result

ROOT = Path(__file__).resolve().parents[2]
PASSAGE = json.loads((ROOT / "docs/contracts/worker-api-examples.json").read_text())["examples"]["proposal_result"]["result"]["text"]


@pytest.fixture(autouse=True)
def clean_state(admin):
    admin.execute("TRUNCATE storytelling.stories CASCADE")


def start_round(client):
    seed = json.loads((ROOT / "docs/contracts/story-round-examples.json").read_text())["examples"]["create_story"]["request"]
    response = client.post("/api/stories",json=seed)
    assert response.status_code == 201,response.text
    story = response.json()
    response = client.post(f'/api/stories/{story["id"]}/rounds',headers={"Idempotency-Key":"round-one"},
                           json={"prompt":"Recover the research drive."})
    assert response.status_code == 202,response.text
    return story,response.json()["id"]


def command(postgres, rid=None):
    args = [sys.executable,"-m","story_api.coordinator","--once"]
    if rid:
        args += ["--round",rid]
    return args, postgres["env"] | {"PYTHONPATH":str(ROOT)}


def tick(postgres, rid=None, batch_size=None):
    args,env = command(postgres,rid)
    if batch_size:
        args += ["--batch-size",str(batch_size)]
    result = subprocess.run(args,env=env,cwd=ROOT,capture_output=True,text=True,timeout=15)
    assert result.returncode == 0,result.stderr
    return json.loads(result.stdout)


def write_proposal(client):
    api = TaskApi(str(client.base_url),"writer")
    task = api.claim()
    assert task is not None and task["type"] == "propose"
    payload = build_task_result(task,api.worker_id,lambda prompt:json.dumps({"continuation":PASSAGE,"rationale":"Advances the retrieval goal."}))
    ack = api.submit(task["task_id"],payload)
    return task,payload,ack


def write_review(client, *, approve=True):
    assert TaskApi(str(client.base_url),"writer").claim() is None
    api = TaskApi(str(client.base_url),"reviewer")
    task = api.claim()
    assert task is not None and task["type"] == "review"
    payload = build_task_result(task,api.worker_id,lambda prompt:json.dumps({"verdict":"accept" if approve else "revise","rationale":"Consistent." if approve else "Contradicts facts."}))
    ack = api.submit(task["task_id"],payload)
    return task,payload,ack


def approved_round(client,postgres):
    story,rid = start_round(client)
    tick(postgres,rid)
    prop = write_proposal(client)
    tick(postgres,rid)
    review = write_review(client)
    return story,rid,prop,review


def assert_single_commit(client, admin, story, rid):
    current = client.get(f'/api/stories/{story["id"]}').json()
    assert current["content"] == story["content"]+"\n\n"+PASSAGE
    assert current["version"] == 1 and current["facts"] == story["facts"]
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s",(rid,)).fetchone()[0] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE story_id=%s",(story["id"],)).fetchone()[0] == 2
    view = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert view["status"] == "completed" and view["version"] == 1 and view["error"] is None
    assert view["finished_at"]
    assert [e["kind"] for e in view["events"]] == ["proposal_requested","proposal_recorded","review_requested","review_recorded","round_committed"]
    assert all(e["id"] and e["created_at"] for e in view["events"])
    data = {e["kind"]:e["payload"] for e in view["events"]}
    assert data["proposal_requested"]["task_id"]
    assert data["proposal_recorded"]["submission_id"] and data["proposal_recorded"]["proposal_id"]
    assert data["review_recorded"]["review_id"] and data["review_recorded"]["submission_id"]
    assert current["content"].count(PASSAGE) == 1
    return current,view


def test_fake_worker_complete_round_and_commit_receipt_replay(client,admin,postgres):
    story,rid,prop,review = approved_round(client,postgres)
    assert client.get(f'/api/stories/{story["id"]}').json() == story
    result = tick(postgres,rid)
    assert result[0]["status"] == "committed" and result[0]["version"] == 1
    expected = assert_single_commit(client,admin,story,rid)
    # Simulate a lost commit response: discard stdout, then repeat the same round step.
    assert tick(postgres,rid) == result
    assert tick(postgres,rid) == result
    assert assert_single_commit(client,admin,story,rid) == expected
    for task,body,ack in [prop,review]:
        response = client.post(f'/v1/tasks/{task["task_id"]}/result',json=body)
        assert response.status_code == 200 and response.json() == ack
    assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 2
    receipt = client.post(f'/api/stories/{story["id"]}/rounds',headers={"Idempotency-Key":"round-one"},json={"prompt":"Recover the research drive."})
    assert receipt.json() == {"id":rid,"status":"queued"}


def test_independent_rejection_does_not_mutate_story(client,admin,postgres):
    story,rid = start_round(client)
    tick(postgres,rid);write_proposal(client);tick(postgres,rid);write_review(client,approve=False)
    result = tick(postgres,rid)
    assert result[0]["status"] == "rejected" and result[0]["version"] is None
    assert client.get(f'/api/stories/{story["id"]}').json() == story
    view = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert view["error"] == "Proposal rejected by independent review."
    assert view["events"][-1]["kind"] == "round_rejected"
    assert tick(postgres,rid) == result
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions").fetchone()[0] == 1


def test_process_restarts_between_all_stages(servers,admin,postgres):
    with servers() as client:
        story,rid = start_round(client)
        tick(postgres,rid)
        task = TaskApi(str(client.base_url),"writer").claim()
    # Both the API and coordinator are new OS processes at every stage.
    with servers() as client:
        api = TaskApi(str(client.base_url),"writer")
        assert api.claim() == task
        body = build_task_result(task,"writer",lambda prompt:json.dumps({"continuation":PASSAGE,"rationale":"Goal."}))
        api.submit(task["task_id"],body)
        tick(postgres,rid)
    with servers() as client:
        write_review(client)
    tick(postgres,rid)
    with servers() as client:
        assert_single_commit(client,admin,story,rid)


def test_concurrent_coordinators_create_one_task_and_commit_once(client,admin,postgres):
    story,rid = start_round(client)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _:tick(postgres,rid),range(4)))
    assert admin.execute("SELECT count(*) FROM storytelling.tasks").fetchone()[0] == 1
    write_proposal(client)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _:tick(postgres,rid),range(4)))
    assert admin.execute("SELECT count(*) FROM storytelling.tasks").fetchone()[0] == 2
    write_review(client)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _:tick(postgres,rid),range(4)))
    assert_single_commit(client,admin,story,rid)


def test_commit_crash_rolls_back_and_restart_commits_once(client,admin,postgres):
    story,rid,_,_ = approved_round(client,postgres)
    admin.execute("""CREATE FUNCTION storytelling.pause_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN IF NEW.version>0 THEN PERFORM pg_sleep(20); END IF; RETURN NEW; END $$""")
    admin.execute("CREATE TRIGGER pause_history BEFORE INSERT ON storytelling.story_versions FOR EACH ROW EXECUTE FUNCTION storytelling.pause_history()")
    args,env = command(postgres,rid)
    process = subprocess.Popen(args,env=env,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        # Terminate this transaction's actual DB backend after story UPDATE but
        # before history INSERT/COMMIT. No shared or system PostgreSQL is touched.
        pid = None
        for _ in range(100):
            row = admin.execute("""SELECT pid FROM pg_stat_activity WHERE application_name='co3219-coordinator'
                                   AND wait_event='PgSleep'""").fetchone()
            if row:
                pid=row[0];break
            time.sleep(0.05)
        assert pid is not None,"Coordinator did not reach the pre-commit fault point"
        admin.execute("SELECT pg_terminate_backend(%s)",(pid,))
        stdout,stderr = process.communicate(timeout=10)
        assert process.returncode == 1 and "unavailable" in stderr
        assert postgres["env"]["PGPASSWORD"] not in stderr
        assert client.get(f'/api/stories/{story["id"]}').json() == story
        assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s",(rid,)).fetchone()[0] == 0
        assert admin.execute("SELECT status FROM storytelling.rounds WHERE id=%s",(rid,)).fetchone()[0] == "running"
        assert admin.execute("SELECT count(*) FROM storytelling.round_events WHERE round_id=%s AND kind='review_recorded'",(rid,)).fetchone()[0] == 0
    finally:
        if process.poll() is None:
            process.kill();process.communicate()
        admin.execute("DROP TRIGGER pause_history ON storytelling.story_versions")
        admin.execute("DROP FUNCTION storytelling.pause_history()")
    tick(postgres,rid)
    assert_single_commit(client,admin,story,rid)


def test_stale_version_cannot_overwrite_concurrent_commit(client,admin,postgres):
    story,rid,_,_ = approved_round(client,postgres)
    # A separate transaction advances the canonical story before coordinator lock.
    with admin.transaction():
        admin.execute("UPDATE storytelling.stories SET content='Concurrent update',version=1 WHERE id=%s",(story["id"],))
        admin.execute("INSERT INTO storytelling.story_versions(story_id,version,content,facts) VALUES (%s,1,'Concurrent update',%s::jsonb)",(story["id"],json.dumps(story["facts"])))
    assert tick(postgres,rid)[0]["status"] == "stale"
    current = client.get(f'/api/stories/{story["id"]}').json()
    assert current["content"] == "Concurrent update" and current["version"] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s",(rid,)).fetchone()[0] == 0
    view = client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()
    assert view["error"] == "Story advanced; round discarded."
    assert view["events"][-1]["kind"] == "round_stale"


def test_snapshot_corruption_fails_without_model_work(client,admin,postgres):
    story,rid = start_round(client)
    admin.execute("UPDATE storytelling.stories SET content='Unversioned edit' WHERE id=%s",(story["id"],))
    assert tick(postgres,rid)[0]["status"] == "failed"
    assert admin.execute("SELECT count(*) FROM storytelling.tasks").fetchone()[0] == 0
    assert client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()["error"]


def test_failed_task_is_durable_failed_outcome(client,admin,postgres):
    story,rid = start_round(client)
    tick(postgres,rid)
    admin.execute("UPDATE storytelling.tasks SET status='failed'")
    assert tick(postgres,rid)[0]["status"] == "failed"
    assert client.get(f'/api/stories/{story["id"]}').json() == story
    assert tick(postgres,rid)[0]["status"] == "failed"


def test_waiting_rounds_are_checked_fairly_in_bounded_scans(client,admin,postgres):
    first = start_round(client)
    second = start_round(client)
    # Default CLI scans only DB state; a running first round cannot starve the second.
    tick(postgres,batch_size=1)
    assert admin.execute("SELECT count(*) FROM storytelling.tasks").fetchone()[0] == 1
    tick(postgres,batch_size=1)
    assert admin.execute("SELECT count(*) FROM storytelling.tasks").fetchone()[0] == 2
    for _,rid in [first,second]:
        assert admin.execute("SELECT last_checked_at IS NOT NULL FROM storytelling.rounds WHERE id=%s",(rid,)).fetchone()[0]


def test_late_cancelled_task_does_not_rewrite_terminal_round(client,admin,postgres):
    story,rid,prop,_ = approved_round(client,postgres)
    tick(postgres,rid)
    # Trusted legacy/admin data: unfinished task that was cancelled at commit.
    tid=str(uuid4());lease=str(uuid4())
    admin.execute("""INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,status,worker_id,lease_id,lease_expires_at)
        VALUES (%s,%s,'propose',0,'{}','Legacy','cancelled','late',%s,clock_timestamp()+interval '300 seconds')""",(tid,rid,lease))
    response=client.post(f"/v1/tasks/{tid}/result",json={"worker_id":"late","lease_id":lease,"submission_id":str(uuid4()),"base_version":0,"result":{"type":"proposal","text":"Late"}})
    assert response.status_code == 409
    assert admin.execute("SELECT status FROM storytelling.rounds WHERE id=%s",(rid,)).fetchone()[0] == "committed"
    assert_single_commit(client,admin,story,rid)


def test_saved_self_review_is_rechecked_at_commit(client,admin,postgres):
    story,rid,_,review = approved_round(client,postgres)
    admin.execute("UPDATE storytelling.submissions SET worker_id='writer' WHERE id=%s",(review[1]["submission_id"],))
    assert tick(postgres,rid)[0]["status"] == "failed"
    assert client.get(f'/api/stories/{story["id"]}').json() == story
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s",(rid,)).fetchone()[0] == 0


def test_second_round_uses_committed_snapshot(client,admin,postgres):
    story,rid,_,_ = approved_round(client,postgres)
    tick(postgres,rid)
    current,_ = assert_single_commit(client,admin,story,rid)
    next_round = client.post(f'/api/stories/{story["id"]}/rounds',headers={"Idempotency-Key":"round-two"},json={"prompt":"Leave the station."}).json()["id"]
    tick(postgres,next_round)
    task = TaskApi(str(client.base_url),"second-writer").claim()
    assert task["base_version"] == 1
    assert task["story_context"] == {"text":current["content"],"facts":current["facts"]}


def test_continuous_coordinator_and_shared_fixture_cli(client,admin,postgres):
    env=postgres["env"] | {"PYTHONPATH":str(ROOT)}
    background=subprocess.Popen([sys.executable,"-m","story_api.coordinator","--interval","0.05"],
                                env=env,cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
    try:
        result=subprocess.run([sys.executable,"-m","story_api.fake_round","--api",str(client.base_url)],
                              env=env,cwd=ROOT,capture_output=True,text=True,timeout=20)
        assert result.returncode == 0,result.stderr
        payload=json.loads(result.stdout)
        print(json.dumps(payload))
        assert payload["status"] == "completed" and payload["version"] == 1
        assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s",(payload["round_id"],)).fetchone()[0] == 1
    finally:
        background.terminate()
        _,stderr=background.communicate(timeout=10)
        assert postgres["env"]["PGPASSWORD"] not in stderr


@pytest.mark.parametrize("leased",[False,True])
def test_round_deadline_fails_and_releases_work(client,admin,postgres,leased):
    story,rid=start_round(client)
    if leased:
        tick(postgres,rid)
        worker=TaskApi(str(client.base_url),"writer")
        task=worker.claim()
    admin.execute("UPDATE storytelling.rounds SET created_at=clock_timestamp()-interval '901 seconds' WHERE id=%s",(rid,))
    result=tick(postgres,rid)
    assert result[0]["status"] == "failed" and result[0]["outcome_code"] == "round_timeout"
    assert client.get(f'/api/stories/{story["id"]}').json() == story
    assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE status IN ('pending','leased')").fetchone()[0] == 0
    assert "15-minute" in client.get(f'/api/stories/{story["id"]}/rounds/{rid}').json()["error"]
    if leased:
        body=build_task_result(task,"writer",lambda prompt:json.dumps({"continuation":PASSAGE,"rationale":"Goal."}))
        response=client.post(f'/v1/tasks/{task["task_id"]}/result',json=body)
        assert response.status_code == 409 and response.json()["error"]["code"] == "lease_expired"


def test_locked_oldest_story_does_not_consume_batch(client,admin,postgres):
    import psycopg
    old,old_round=start_round(client)
    free,free_round=start_round(client)
    with psycopg.connect(**postgres["admin"]) as locker:
        locker.execute("SELECT id FROM storytelling.stories WHERE id=%s FOR UPDATE",(old["id"],))
        for _ in range(2):
            results=tick(postgres,batch_size=1)
            assert len(results)==1 and results[0]["id"]==free_round
        assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE round_id=%s",(free_round,)).fetchone()[0]==1
        assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE round_id=%s",(old_round,)).fetchone()[0]==0
    tick(postgres,batch_size=1)
    assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE round_id=%s",(old_round,)).fetchone()[0]==1


@pytest.mark.parametrize("route",["detail","list"])
def test_round_metadata_and_events_share_snapshot(client,admin,postgres,monkeypatch,route):
    from fastapi.testclient import TestClient
    import psycopg
    from story_api.app import create_app
    story,rid,_,_=approved_round(client,postgres)
    config=postgres["admin"] | {"user":"story_app","password":postgres["env"]["PGPASSWORD"]}
    from psycopg.conninfo import make_conninfo
    api=create_app(make_conninfo(**config))
    original=psycopg.Connection.execute
    intercepted=[]
    def interleaved(connection,query,*args,**kwargs):
        if isinstance(query,str) and query.startswith("SELECT id,kind,payload,created_at FROM storytelling.round_events") and not intercepted:
            intercepted.append(True)
            # The real coordinator commits after the route's round SELECT and
            # before its audit SELECT. Both reads must still describe one snapshot.
            assert tick(postgres,rid)[0]["status"]=="committed"
        return original(connection,query,*args,**kwargs)
    monkeypatch.setattr(psycopg.Connection,"execute",interleaved)
    path=f'/api/stories/{story["id"]}/rounds'+(f'/{rid}' if route=="detail" else '')
    with TestClient(api) as http:
        response=http.get(path)
        assert response.status_code==200,response.text
        view=response.json() if route=="detail" else response.json()[0]
        assert intercepted
        assert view["status"]=="running" and view["version"] is None
        assert "round_committed" not in {e["kind"] for e in view["events"]}
        assert "review_recorded" not in {e["kind"] for e in view["events"]}
        latest=http.get(path).json()
        latest=latest if route=="detail" else latest[0]
        assert latest["status"]=="completed" and latest["version"]==1
        assert latest["events"][-1]["kind"]=="round_committed"
