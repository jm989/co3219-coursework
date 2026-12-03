"""Real DB/HTTP task protocol tests. Admin seeds stand in for future coordinator."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
import pytest

from worker.task_api import TaskApi
from worker.task_result import build_task_result


@pytest.fixture(autouse=True)
def clean_queue(admin):
    # Private disposable cluster only; production runtime cannot TRUNCATE.
    admin.execute("TRUNCATE storytelling.stories CASCADE")


def seed_task(client, admin, *, story=None, round_id=None, kind="propose", proposal_id=None):
    fixture = json.loads((Path(__file__).resolve().parents[2] /
                          "docs/contracts/story-round-examples.json").read_text())["examples"]["create_story"]["request"]
    if story is None:
        response = client.post("/api/stories", json=fixture)
        assert response.status_code == 201, response.text
        story = response.json()
    if round_id is None:
        response = client.post(f'/api/stories/{story["id"]}/rounds', headers={"Idempotency-Key": str(uuid4())},
                               json={"prompt": "Recover the research drive."})
        assert response.status_code == 202, response.text
        round_id = response.json()["id"]
    task_id = str(uuid4())
    context = {"text": story["content"], "facts": story["facts"]}
    admin.execute("""INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,proposal_id)
                     VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                  (task_id, round_id, kind, story["version"], Jsonb(context), "Preserve facts.", proposal_id))
    return {"id": task_id, "round_id": round_id, "story": story}


def claim(client, worker="writer", capabilities=None):
    return client.post("/v1/tasks/claim", json={"worker_id": worker, "capabilities": capabilities or ["propose", "review"]})


def proposal(task, worker="writer", submission=None):
    return {"worker_id": worker, "lease_id": task["lease_id"], "submission_id": submission or str(uuid4()),
            "base_version": task["base_version"], "result": {"type": "proposal", "text": "Leo finds the research drive."}}


def review(task, worker="reviewer"):
    return {"worker_id": worker, "lease_id": task["lease_id"], "submission_id": str(uuid4()),
            "base_version": task["base_version"], "result": {"type": "review", "proposal_id": task["proposal"]["proposal_id"],
            "decision": "approve", "reason": "Preserves the facts and advances the goal."}}


def submit(client, task, body):
    return client.post(f'/v1/tasks/{task["task_id"]}/result', json=body)


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code, response.text


def expire(admin, task):
    admin.execute("UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (task["task_id"],))
    admin.execute("""UPDATE storytelling.task_leases SET created_at=clock_timestamp()-interval '301 seconds',
                     expires_at=clock_timestamp()-interval '1 second' WHERE id=%s""", (task["lease_id"],))


def prepare_review(client, admin):
    initial = seed_task(client, admin)
    writer_task = claim(client).json()
    ack = submit(client, writer_task, proposal(writer_task))
    assert ack.status_code == 200, ack.text
    seeded = seed_task(client, admin, story=initial["story"], round_id=initial["round_id"], kind="review", proposal_id=ack.json()["proposal_id"])
    return initial, seeded, writer_task


def test_empty_claim_is_empty_and_input_validation(client):
    response = claim(client)
    assert response.status_code == 204 and response.content == b""
    for body in [{"worker_id": "writer", "capabilities": []}, {"worker_id": " ", "capabilities": ["propose"]},
                 {"worker_id": "writer", "capabilities": ["unknown"]}, {"worker_id": "bad\x00id", "capabilities": ["review"]}]:
        assert_error(client.post("/v1/tasks/claim", json=body), 422, "invalid_request")
    assert_error(client.post("/v1/tasks/claim", content=b'{"broken":', headers={"Content-Type": "application/json"}), 422, "invalid_request")
    assert_error(client.post(f"/v1/tasks/{uuid4()}/result", json={}), 422, "invalid_request")


def test_claim_shape_lost_claim_replay_and_attempts(client, admin):
    seeded = seed_task(client, admin)
    task = claim(client).json()
    assert task["task_id"] == seeded["id"] and task["proposal"] is None
    assert task["story_context"] == {"text": seeded["story"]["content"], "facts": seeded["story"]["facts"]}
    assert task["story_id"] == seeded["story"]["id"] and task["base_version"] == 0
    expiry = datetime.fromisoformat(task["lease_expires_at"].replace("Z", "+00:00"))
    assert timedelta(seconds=290) < expiry - datetime.now(timezone.utc) <= timedelta(seconds=300)
    assert claim(client).json() == task
    assert admin.execute("SELECT attempts FROM storytelling.tasks WHERE id=%s", (seeded["id"],)).fetchone()[0] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 1


def test_two_claimers_and_same_identity_across_processes(servers, admin):
    with servers() as a, servers() as b:
        seed_task(a, admin)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda i: claim([a,b][i], worker=f"worker-{i}"), range(2)))
        assert sorted(r.status_code for r in results) == [200,204]
        winner = next(i for i,r in enumerate(results) if r.status_code == 200)
        original = results[winner].json()
        with ThreadPoolExecutor(max_workers=8) as pool:
            repeats = list(pool.map(lambda i: claim([a,b][i % 2], worker=f"worker-{winner}"), range(8)))
        assert all(r.status_code == 200 and r.json() == original for r in repeats)
        assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 1


def test_one_worker_cannot_hold_two_tasks(client, admin):
    seed_task(client, admin)
    seed_task(client, admin)
    first = claim(client).json()
    assert claim(client).json() == first
    second = claim(client, "other").json()
    assert first["task_id"] != second["task_id"]
    assert admin.execute("SELECT count(*) FROM storytelling.tasks WHERE worker_id='writer' AND status='leased'").fetchone()[0] == 1


def test_locked_story_does_not_block_other_story(client, admin, postgres):
    locked = seed_task(client, admin)
    free = seed_task(client, admin)
    with psycopg.connect(**postgres["admin"]) as blocker:
        blocker.execute("SELECT id FROM storytelling.stories WHERE id=%s FOR UPDATE", (locked["story"]["id"],))
        response = claim(client)
        assert response.status_code == 200 and response.json()["task_id"] == free["id"]


def test_expired_lease_reassignment_rejects_old_holder(client, admin):
    seed_task(client, admin)
    old = claim(client).json()
    old_body = proposal(old)
    expire(admin, old)
    assert_error(submit(client, old, old_body), 409, "lease_expired")
    new = claim(client, "replacement").json()
    assert new["task_id"] == old["task_id"] and new["lease_id"] != old["lease_id"]
    assert_error(submit(client, old, old_body), 409, "lease_expired")
    assert submit(client, new, proposal(new, "replacement")).status_code == 200
    assert admin.execute("SELECT attempts FROM storytelling.tasks").fetchone()[0] == 2
    assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 2


def test_expired_same_worker_gets_new_lease(client, admin):
    seed_task(client, admin)
    old = claim(client).json()
    expire(admin, old)
    new = claim(client).json()
    assert old["task_id"] == new["task_id"] and old["lease_id"] != new["lease_id"]


def test_result_replay_first_after_expiry_and_story_advance(client, admin):
    seeded = seed_task(client, admin)
    task = claim(client).json()
    body = proposal(task)
    response = submit(client, task, body)
    assert response.status_code == 200, response.text
    ack = response.json()
    expire(admin, task)
    admin.execute("UPDATE storytelling.stories SET version=1 WHERE id=%s", (seeded["story"]["id"],))
    assert submit(client, task, body).json() == ack
    changed = body | {"result": {"type": "proposal", "text": "Changed passage."}}
    assert_error(submit(client, task, changed), 409, "submission_conflict")
    whitespace = body | {"result": body["result"] | {"text": " " + body["result"]["text"]}}
    assert_error(submit(client, task, whitespace), 409, "submission_conflict")
    assert submit(client, task, dict(reversed(list(body.items())))).json() == ack
    assert_error(submit(client, task, body | {"submission_id": str(uuid4())}), 409, "task_completed")
    assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.proposals").fetchone()[0] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.story_versions").fetchone()[0] == 1


def test_concurrent_identical_results_across_processes(servers, admin):
    with servers() as a, servers() as b:
        seed_task(a, admin)
        task = claim(a).json()
        body = proposal(task)
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda i: submit([a,b][i % 2], task, body), range(8)))
        assert all(r.status_code == 200 for r in responses)
        assert all(r.json() == responses[0].json() for r in responses)
        assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 1
        assert admin.execute("SELECT count(*) FROM storytelling.proposals").fetchone()[0] == 1


def test_concurrent_different_result_ids_for_same_task(servers, admin):
    with servers() as a, servers() as b:
        seed_task(a, admin)
        task = claim(a).json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda i: submit([a,b][i], task, proposal(task)), range(2)))
        assert sorted(r.status_code for r in responses) == [200,409]
        assert_error(next(r for r in responses if r.status_code == 409), 409, "task_completed")


def test_submission_id_is_global_across_tasks(servers, admin):
    with servers() as a, servers() as b:
        seed_task(a, admin)
        seed_task(a, admin)
        tasks = [claim(a,"a").json(), claim(b,"b").json()]
        submission = str(uuid4())
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda i: submit([a,b][i], tasks[i], proposal(tasks[i], ["a","b"][i], submission)), range(2)))
        assert sorted(r.status_code for r in responses) == [200,409]
        assert_error(next(r for r in responses if r.status_code == 409), 409, "submission_conflict")
        assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 1


def test_invalid_identity_type_version_and_body(client, admin):
    seed_task(client, admin)
    task = claim(client).json()
    body = proposal(task)
    for changed in [body | {"worker_id": "imposter"}, body | {"lease_id": str(uuid4())}]:
        assert_error(submit(client, task, changed), 409, "lease_mismatch")
    assert_error(submit(client, task, body | {"base_version": 1}), 409, "stale_version")
    assert admin.execute("SELECT status FROM storytelling.rounds").fetchone()[0] == "pending"
    wrong_type = body | {"result": {"type": "review", "proposal_id": str(uuid4()), "decision": "approve", "reason": "Fine."}}
    assert_error(submit(client, task, wrong_type), 422, "invalid_request")
    for result in [{"type": "proposal", "text": " "}, {"type": "proposal", "text": "bad\x00text"},
                   {"type": "proposal", "text": "a" * 8001}]:
        assert_error(submit(client, task, body | {"result": result}), 422, "invalid_request")
    assert_error(submit(client, task, body | {"base_version": True}), 422, "invalid_request")
    assert_error(submit(client, task, body | {"lease_id": "not-uuid"}), 422, "invalid_request")
    assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 0
    assert_error(client.post(f"/v1/tasks/{uuid4()}/result", json=body), 404, "task_not_found")


def test_independent_review_claim_and_result(client, admin):
    _, seeded, _ = prepare_review(client, admin)
    assert claim(client, "writer", ["review"]).status_code == 204
    task = claim(client, "reviewer", ["review"]).json()
    assert task["task_id"] == seeded["id"] and task["proposal"]["text"] == "Leo finds the research drive."
    body = review(task)
    wrong = body | {"result": body["result"] | {"proposal_id": str(uuid4())}}
    assert_error(submit(client, task, wrong), 422, "invalid_request")
    response = submit(client, task, body)
    assert response.status_code == 200, response.text
    assert response.json()["proposal_id"] == task["proposal"]["proposal_id"]
    assert submit(client, task, body).json() == response.json()
    assert admin.execute("SELECT decision FROM storytelling.reviews").fetchone()[0] == "approve"
    assert admin.execute("SELECT version FROM storytelling.stories").fetchone()[0] == 0


def test_self_review_rejected_even_with_bad_legacy_assignment(client, admin):
    prepare_review(client, admin)
    task = claim(client, "reviewer", ["review"]).json()
    # Simulate bad trusted seed data; normal claim already prevents this assignment.
    admin.execute("UPDATE storytelling.tasks SET worker_id='writer' WHERE id=%s", (task["task_id"],))
    admin.execute("UPDATE storytelling.task_leases SET worker_id='writer' WHERE id=%s", (task["lease_id"],))
    assert_error(submit(client, task, review(task, "writer")), 409, "lease_mismatch")
    assert admin.execute("SELECT count(*) FROM storytelling.reviews").fetchone()[0] == 0


def test_stale_result_cancels_round_durably(client, admin):
    seeded = seed_task(client, admin)
    seed_task(client, admin, story=seeded["story"], round_id=seeded["round_id"])
    task = claim(client).json()
    admin.execute("UPDATE storytelling.stories SET version=1 WHERE id=%s", (seeded["story"]["id"],))
    response = submit(client, task, proposal(task))
    assert_error(response, 409, "stale_version")
    assert response.json()["error"]["current_version"] == 1
    assert admin.execute("SELECT status FROM storytelling.rounds").fetchone()[0] == "stale"
    assert set(r[0] for r in admin.execute("SELECT status FROM storytelling.tasks").fetchall()) == {"cancelled"}
    assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 0


def test_stale_pending_claim_is_cancelled(client, admin):
    seeded = seed_task(client, admin)
    admin.execute("UPDATE storytelling.stories SET version=1 WHERE id=%s", (seeded["story"]["id"],))
    assert claim(client).status_code == 204
    assert admin.execute("SELECT status FROM storytelling.tasks").fetchone()[0] == "cancelled"
    assert admin.execute("SELECT status FROM storytelling.rounds").fetchone()[0] == "stale"


def test_result_db_failure_rolls_back_all_writes(client, admin):
    seed_task(client, admin)
    task = claim(client).json()
    body = proposal(task)
    admin.execute("""CREATE FUNCTION storytelling.fail_proposal() RETURNS trigger LANGUAGE plpgsql AS $$
                     BEGIN RAISE EXCEPTION 'private-driver-detail'; END $$""")
    admin.execute("CREATE TRIGGER fail_proposal BEFORE INSERT ON storytelling.proposals FOR EACH ROW EXECUTE FUNCTION storytelling.fail_proposal()")
    try:
        response = submit(client, task, body)
        assert_error(response, 503, "database_unavailable")
        assert "private-driver-detail" not in response.text
        assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 0
        assert admin.execute("SELECT status FROM storytelling.tasks").fetchone()[0] == "leased"
    finally:
        admin.execute("DROP TRIGGER fail_proposal ON storytelling.proposals")
        admin.execute("DROP FUNCTION storytelling.fail_proposal()")
    assert submit(client, task, body).status_code == 200


def test_process_restart_keeps_claim_and_result(servers, admin):
    with servers() as first:
        seed_task(first, admin)
        task = claim(first).json()
    with servers() as second:
        assert claim(second).json() == task
        body = proposal(task)
        ack = submit(second, task, body).json()
    with servers() as third:
        assert submit(third, task, body).json() == ack
        assert claim(third).status_code == 204


def test_db_outage_never_returns_recorded(servers):
    with servers(PGHOST="/tmp/co3219-no-such-socket") as client:
        assert_error(claim(client), 503, "database_unavailable")
        task = {"task_id": str(uuid4()), "lease_id": str(uuid4()), "base_version": 0}
        assert_error(submit(client, task, proposal(task)), 503, "database_unavailable")


def test_real_worker_retries_lost_ack_against_persistent_api(client, admin):
    seed_task(client, admin)
    worker = TaskApi(str(client.base_url), "fixture-worker")
    task = worker.claim()
    generations = []
    def generate(prompt):
        generations.append(prompt)
        return json.dumps({"continuation": "Leo finds the research drive.", "rationale": "Advances the goal."})
    body = build_task_result(task, worker.worker_id, generate)
    received = []
    class LostAck(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            payload = self.rfile.read(int(self.headers["Content-Length"]))
            received.append(payload)
            response = client.post(self.path, content=payload, headers={"Content-Type": "application/json"})
            if len(received) == 1:
                self.close_connection = True
                return
            self.send_response(response.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)
    server = ThreadingHTTPServer(("127.0.0.1",0), LostAck)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        worker.base_url = f"http://127.0.0.1:{server.server_port}"
        ack = worker.submit(task["task_id"], body)
        assert ack["status"] == "recorded"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert len(received) == 2 and received[0] == received[1]
    assert len(generations) == 1
    assert admin.execute("SELECT count(*) FROM storytelling.submissions").fetchone()[0] == 1
    assert admin.execute("SELECT count(*) FROM storytelling.proposals").fetchone()[0] == 1


def test_active_lease_replay_respects_current_capabilities(client, admin):
    seed_task(client, admin)
    original = claim(client, "writer", ["propose"]).json()
    incompatible = claim(client, "writer", ["review"])
    assert incompatible.status_code == 204 and incompatible.content == b""
    # No revocation, renewal or replacement when capabilities change.
    assert claim(client, "writer", ["propose"]).json() == original
    assert admin.execute("SELECT attempts,status FROM storytelling.tasks").fetchone() == (1,"leased")
    assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 1


def test_migration_backfills_schema_002_active_and_expired_leases(client, admin, postgres):
    import os
    import subprocess
    root = Path(__file__).resolve().parents[2]
    pg_bin = Path(os.environ.get("POSTGRES_BIN", "/opt/homebrew/opt/postgresql@17/bin"))
    active = seed_task(client, admin)
    expired = seed_task(client, admin)
    identities = [(active,"legacy-active",str(uuid4()),"300 seconds"),
                  (expired,"legacy-expired",str(uuid4()),"-1 second")]
    # Recreate the pre-003 schema shape with actual leased rows, before any API claims.
    admin.execute("ALTER TABLE storytelling.v2_generation_starts DROP CONSTRAINT v2_generation_starts_lease_id_fkey")
    admin.execute("DROP TABLE storytelling.task_leases")
    admin.execute("DELETE FROM storytelling.schema_migrations WHERE version=3")
    for seed,worker,lease,remaining in identities:
        admin.execute("""UPDATE storytelling.tasks SET status='leased',worker_id=%s,lease_id=%s,
                         lease_expires_at=clock_timestamp()+%s::interval,attempts=1 WHERE id=%s""",
                      (worker,lease,remaining,seed["id"]))
    env = postgres["env"] | {"PGUSER": postgres["admin"]["user"]}
    def apply(path):
        subprocess.run([str(pg_bin / "psql"),"-X","-v","ON_ERROR_STOP=1","-f",str(root/path)],
                       env=env, check=True, capture_output=True, text=True)
    apply("migrations/003_task_leases.sql")
    admin.execute("ALTER TABLE storytelling.v2_generation_starts ADD CONSTRAINT v2_generation_starts_lease_id_fkey FOREIGN KEY (lease_id) REFERENCES storytelling.task_leases(id)")
    apply("scripts/bootstrap_runtime_role.sql")
    assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 2
    active_claim = claim(client,"legacy-active",["propose"]).json()
    assert active_claim["lease_id"] == identities[0][2]
    old = {"task_id":expired["id"],"lease_id":identities[1][2],"base_version":0}
    body = proposal(old,"legacy-expired")
    assert_error(submit(client,old,body),409,"lease_expired")
    replacement = claim(client,"replacement",["propose"]).json()
    assert replacement["task_id"] == expired["id"] and replacement["lease_id"] != old["lease_id"]
    assert_error(submit(client,old,body),409,"lease_expired")
    apply("migrations/003_task_leases.sql")
    assert admin.execute("SELECT count(*) FROM storytelling.task_leases").fetchone()[0] == 3
