from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest


def create(client):
    response = client.post("/api/stories", json={"title": "Station", "content": "Two students enter.",
                                               "facts": ["There is one archive key."]})
    assert response.status_code == 201, response.text
    return response.json()


def submit(client, sid, key="request-1", prompt="Find the archive."):
    return client.post(f"/api/stories/{sid}/rounds", headers={"Idempotency-Key": key}, json={"prompt": prompt})


def test_story_initial_history_and_readiness(client, admin):
    seed = create(client)
    assert seed["version"] == 0
    assert client.get(f'/api/stories/{seed["id"]}').json() == seed
    history = admin.execute("SELECT content,facts,version FROM storytelling.story_versions WHERE story_id=%s",
                            (seed["id"],)).fetchone()
    assert history == (seed["content"], seed["facts"], 0)
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get(f'/api/stories/{seed["id"]}/rounds').json() == []


def test_process_restart_preserves_story_round_and_receipt(servers):
    with servers() as first:
        seed = create(first)
        receipt = submit(first, seed["id"]).json()
    with servers() as restarted:
        sid, rid = seed["id"], receipt["id"]
        assert restarted.get(f"/api/stories/{sid}").json() == seed
        assert submit(restarted, sid).json() == receipt
        view = restarted.get(f"/api/stories/{sid}/rounds/{rid}").json()
        assert view["status"] == "queued" and view["base_version"] == 0
        assert view["version"] is None and view["events"] == [] and view["error"] is None
        assert view["created_at"] and view["finished_at"] is None
        assert restarted.get(f"/api/stories/{sid}/rounds").json() == [view]


def test_round_replay_conflict_busy_and_story_scope(client, admin):
    sid = create(client)["id"]
    original = submit(client, sid)
    assert original.status_code == 202
    assert submit(client, sid).json() == original.json()
    changed = submit(client, sid, prompt="Different instruction.")
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "idempotency_conflict"
    busy = submit(client, sid, key="other-key")
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "story_busy"
    assert submit(client, create(client)["id"]).status_code == 202
    assert admin.execute("SELECT count(*) FROM storytelling.rounds WHERE story_id=%s", (sid,)).fetchone()[0] == 1


def test_replay_after_progress_returns_original_receipt(client, admin):
    sid = create(client)["id"]
    receipt = submit(client, sid).json()
    # Coordinator is not implemented in #9; simulate its durable state change explicitly.
    admin.execute("UPDATE storytelling.rounds SET status='committed',finished_at=now() WHERE id=%s", (receipt["id"],))
    admin.execute("UPDATE storytelling.stories SET version=1 WHERE id=%s", (sid,))
    admin.execute("""INSERT INTO storytelling.story_versions(story_id,version,content,facts,round_id)
                     VALUES (%s,1,'Continued.','[]',%s)""", (sid, receipt["id"]))
    assert submit(client, sid).json() == receipt
    view = client.get(f'/api/stories/{sid}/rounds/{receipt["id"]}').json()
    assert view["status"] == "completed" and view["version"] == 1
    next_round = submit(client, sid, key="round-2")
    assert next_round.status_code == 202
    assert client.get(f'/api/stories/{sid}/rounds/{next_round.json()["id"]}').json()["base_version"] == 1


def test_two_processes_concurrent_same_key_replay(servers, admin):
    with servers() as a, servers() as b:
        sid = create(a)["id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda i: submit([a, b][i % 2], sid), range(8)))
        assert {r.status_code for r in responses} == {202}
        assert len({r.json()["id"] for r in responses}) == 1
        assert admin.execute("SELECT count(*) FROM storytelling.rounds WHERE story_id=%s", (sid,)).fetchone()[0] == 1


def test_two_processes_concurrent_different_keys_busy(servers):
    with servers() as a, servers() as b:
        sid = create(a)["id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: submit([a, b][i % 2], sid, key=f"key-{i}"), range(8)))
        assert sum(r.status_code == 202 for r in results) == 1
        assert sum(r.status_code == 409 and r.json()["error"]["code"] == "story_busy" for r in results) == 7


def test_seed_history_failure_rolls_back_story(client, admin):
    admin.execute("""CREATE FUNCTION storytelling.fail_history() RETURNS trigger LANGUAGE plpgsql AS $$
                     BEGIN RAISE EXCEPTION 'test-private-database-detail'; END $$""")
    admin.execute("CREATE TRIGGER fail_history BEFORE INSERT ON storytelling.story_versions FOR EACH ROW EXECUTE FUNCTION storytelling.fail_history()")
    try:
        title = str(uuid4())
        response = client.post("/api/stories", json={"title": title})
        assert response.status_code == 503
        assert "test-private" not in response.text
        assert admin.execute("SELECT count(*) FROM storytelling.stories WHERE title=%s", (title,)).fetchone()[0] == 0
    finally:
        admin.execute("DROP TRIGGER fail_history ON storytelling.story_versions")
        admin.execute("DROP FUNCTION storytelling.fail_history()")


@pytest.mark.parametrize("setting", ["unreachable", "wrong_password", "admin_login"])
def test_readiness_fails_without_credentials_leaking(servers, postgres, setting):
    overrides = {"PGHOST": "/tmp/co3219-missing-socket"} if setting == "unreachable" else (
        {"PGPASSWORD": "test-private-password"} if setting == "wrong_password" else {"PGUSER": postgres["admin"]["user"]})
    with servers(**overrides) as client:
        assert client.get("/health").status_code == 200
        for response in [client.get("/ready"), client.post("/api/stories", json={"title": "Unavailable"})]:
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "database_unavailable"
            assert postgres["env"]["PGPASSWORD"] not in response.text
            assert "test-private-password" not in response.text
            assert postgres["env"]["PGHOST"] not in response.text


def test_bad_input_and_missing_resources(client):
    for body in [{"title": " "}, {"title": "Valid", "extra": True}, {"title": "Valid", "facts": [4]}]:
        assert client.post("/api/stories", json=body).status_code == 422
    sid = create(client)["id"]
    path = f"/api/stories/{sid}/rounds"
    assert client.post(path, json={"prompt": "Next"}).status_code == 422
    assert submit(client, sid, key="bad key").status_code == 422
    assert submit(client, sid, prompt=" ").status_code == 422
    assert client.get("/api/stories/not-a-uuid").status_code == 422
    assert client.get(f"/api/stories/{uuid4()}").status_code == 404
    assert client.get(f"/api/stories/{sid}/rounds/{uuid4()}").status_code == 404


def test_round_status_mapping_and_recent_eight(client, admin):
    sid = create(client)["id"]
    states = {"pending": "queued", "running": "running", "committed": "completed",
              "rejected": "rejected", "stale": "stale", "failed": "failed"}
    for i in range(10):
        rid = submit(client, sid, key=f"round-{i}").json()["id"]
        for sql, api in states.items():
            admin.execute("UPDATE storytelling.rounds SET status=%s WHERE id=%s", (sql, rid))
            assert client.get(f"/api/stories/{sid}/rounds/{rid}").json()["status"] == api
        # Last simulated state is terminal failed, permitting another request.
    recent = client.get(f"/api/stories/{sid}/rounds").json()
    assert len(recent) == 8 and recent[0]["id"] == rid


def test_missing_schema_column_fails_readiness(client, admin):
    admin.execute("ALTER TABLE storytelling.rounds RENAME COLUMN request_payload TO unavailable_payload")
    try:
        response = client.get("/ready")
        assert response.status_code == 503
        assert "unavailable_payload" not in response.text
        assert client.get("/health").status_code == 200
    finally:
        admin.execute("ALTER TABLE storytelling.rounds RENAME COLUMN unavailable_payload TO request_payload")


def test_published_story_examples_match_http_shape(client):
    import json
    from pathlib import Path
    fixtures = json.loads((Path(__file__).resolve().parents[2] /
                           "docs/contracts/story-round-examples.json").read_text())["examples"]
    expected = fixtures["create_story"]
    response = client.post(expected["path"], json=expected["request"])
    assert response.status_code == expected["status"]
    story = response.json()
    assert {k: v for k, v in story.items() if k != "id"} == {k: v for k, v in expected["response"].items() if k != "id"}
    round_example = fixtures["create_round"]
    response = client.post(f'/api/stories/{story["id"]}/rounds',
                           headers=round_example["headers"], json=round_example["request"])
    assert response.status_code == round_example["status"]
    receipt = response.json()
    assert set(receipt) == set(round_example["response"])
    assert receipt["status"] == round_example["response"]["status"]
    view = client.get(f'/api/stories/{story["id"]}/rounds/{receipt["id"]}').json()
    assert set(view) == set(fixtures["get_round"]["response"])
    for field in ["base_version", "prompt", "status", "version", "finished_at", "events", "error"]:
        assert view[field] == fixtures["get_round"]["response"][field]


def test_published_worker_fixtures_work_with_existing_builder():
    import json
    from pathlib import Path
    from worker.task_result import build_task_result
    fixtures = json.loads((Path(__file__).resolve().parents[2] /
                           "docs/contracts/worker-api-examples.json").read_text())["examples"]
    proposal = build_task_result(fixtures["proposal_claim"], "plot-cloud3-01",
                                 lambda prompt: json.dumps({"continuation": fixtures["proposal_result"]["result"]["text"],
                                                            "rationale": "Advances the goal."}))
    review = build_task_result(fixtures["review_claim"], "continuity-cloud3-02",
                               lambda prompt: json.dumps({"verdict": "accept", "rationale": fixtures["review_result"]["result"]["reason"]}))
    for actual, name in [(proposal, "proposal_result"), (review, "review_result")]:
        from uuid import UUID
        UUID(actual.pop("submission_id"))
        assert actual == {k: v for k, v in fixtures[name].items() if k != "submission_id"}


@pytest.mark.parametrize("field", ["title", "content", "facts", "prompt"])
def test_nul_input_returns_validation_error_without_persistence(client, admin, field):
    sid = create(client)["id"]
    before = tuple(admin.execute(f"SELECT count(*) FROM storytelling.{table}").fetchone()[0]
                   for table in ["stories", "story_versions", "rounds"])
    if field == "prompt":
        # Use an existing story so a valid request would reach PostgreSQL.
        response = submit(client, str(sid), key=str(uuid4()), prompt="Find\x00the drive.")
    else:
        body = {"title": "Station", "content": "Two students enter.", "facts": ["One key."]}
        body[field] = ["One\x00key."] if field == "facts" else "invalid\x00text"
        response = client.post("/api/stories", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_request"
    assert client.get("/ready").status_code == 200
    after = tuple(admin.execute(f"SELECT count(*) FROM storytelling.{table}").fetchone()[0]
                  for table in ["stories", "story_versions", "rounds"])
    assert after == before


def test_round_timestamps_are_utc_with_non_utc_database_session(servers, admin, postgres):
    from datetime import datetime, timedelta
    import psycopg
    admin.execute("ALTER ROLE story_app SET timezone TO 'Asia/Kolkata'")
    try:
        config = postgres["admin"] | {"user": "story_app", "password": postgres["env"]["PGPASSWORD"]}
        with psycopg.connect(**config) as db:
            assert db.execute("SHOW timezone").fetchone()[0] == "Asia/Kolkata"
        with servers() as client:
            sid = create(client)["id"]
            rid = submit(client, sid).json()["id"]
            admin.execute("UPDATE storytelling.rounds SET status='rejected',finished_at=now() WHERE id=%s", (rid,))
            single = client.get(f"/api/stories/{sid}/rounds/{rid}").json()
            listed = client.get(f"/api/stories/{sid}/rounds").json()[0]
            for record in [single, listed]:
                for field in ["created_at", "finished_at"]:
                    assert datetime.fromisoformat(record[field].replace("Z", "+00:00")).utcoffset() == timedelta(0)
    finally:
        admin.execute("ALTER ROLE story_app RESET timezone")


def test_shared_story_and_worker_fixtures_describe_same_seed():
    import json
    from pathlib import Path
    fixtures = Path(__file__).resolve().parents[2] / "docs/contracts"
    stories = json.loads((fixtures / "story-round-examples.json").read_text())["examples"]
    workers = json.loads((fixtures / "worker-api-examples.json").read_text())["examples"]
    seed = stories["create_story"]["response"]
    assert stories["get_story"]["response"] == seed
    for kind in ["proposal_claim", "review_claim"]:
        claim = workers[kind]
        assert claim["story_id"] == seed["id"]
        assert claim["base_version"] == seed["version"]
        assert claim["story_context"] == {"text": seed["content"], "facts": seed["facts"]}
        assert claim["round_id"] == stories["create_round"]["response"]["id"]
