"""The real v2 polling worker against local HTTP, coordinator and disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

from worker.v2 import V2State, V2TaskApi, process_next_task


ROOT = Path(__file__).resolve().parents[2]
STAGES = json.loads((ROOT / "docs/contracts/three-role-v2-proposed.json").read_text())["stages"]


def tick(postgres, round_id):
    result = subprocess.run(
        [sys.executable, "-m", "story_api.coordinator", "--once", "--round", round_id],
        cwd=ROOT, env=postgres["env"] | {"PYTHONPATH": str(ROOT)},
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("outcome", ["revision_approval", "revision_rejection"])
def test_real_worker_seven_stage_path(client, postgres, admin, tmp_path, outcome):
    admin.execute("TRUNCATE storytelling.stories CASCADE")
    created = client.post("/api/stories", json={
        "title": "Worker integration", "content": "At the station.", "facts": ["The drive is locked."],
    })
    assert created.status_code == 201, created.text
    story = created.json()
    created = client.post(
        f'/api/stories/{story["id"]}/rounds',
        headers={"Idempotency-Key": str(uuid4())},
        json={"workflow": "three-role-v2", "prompt": "Find the drive."},
    )
    assert created.status_code == 202, created.text
    round_id = created.json()["id"]
    roles = {
        "worker-plot": ["contribute:plot", "synthesize", "review:candidate"],
        "worker-character": ["contribute:character_dialogue", "synthesize", "review:candidate"],
        "worker-continuity": ["contribute:continuity", "synthesize", "review:candidate"],
    }
    prompts = []
    with ExitStack() as stack:
        workers = {}
        for name, capabilities in roles.items():
            directory = tmp_path / name
            directory.mkdir()
            state = stack.enter_context(V2State(str(directory), name, capabilities))
            api = V2TaskApi(str(client.base_url), name, capabilities)
            workers[name] = (api, state)
        for index, stage in enumerate(STAGES):
            tick(postgres, round_id)
            name = stage["claim"]["request"]["worker_id"]
            result = stage["submission"]["request"]["result"]
            if result["type"] == "review":
                approve = index == 6 and outcome == "revision_approval"
                answer = {"verdict": "accept" if approve else "revise",
                          "rationale": "Accepted after revision." if approve else "Please revise."}
            else:
                answer = {"continuation": result["text"], "rationale": "Fixed test output."}

            def generate(prompt):
                prompts.append(prompt)
                return json.dumps(answer)

            api, state = workers[name]
            assert process_next_task(api, state, generate), f"failed stage {stage['stage_key']}"
    assert len(prompts) == 7
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: tick(postgres, round_id), range(3)))
    tick(postgres, round_id)
    expected = int(outcome == "revision_approval")
    assert admin.execute(
        "SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s", (round_id,)
    ).fetchone()[0] == expected
    view = client.get(f'/api/stories/{story["id"]}/rounds/{round_id}').json()
    assert view["status"] == ("completed" if expected else "rejected")
    actual_story = client.get(f'/api/stories/{story["id"]}').json()
    assert actual_story["version"] == expected
    if expected:
        assert STAGES[5]["submission"]["request"]["result"]["text"] in actual_story["content"]
        assert STAGES[3]["submission"]["request"]["result"]["text"] not in actual_story["content"]


def test_worker_replays_recorded_result_after_expiry_and_lost_ack(client, postgres, admin, tmp_path):
    admin.execute("TRUNCATE storytelling.stories CASCADE")
    story = client.post("/api/stories", json={
        "title": "Replay", "content": "At the station.", "facts": [],
    }).json()
    created = client.post(
        f'/api/stories/{story["id"]}/rounds',
        headers={"Idempotency-Key": str(uuid4())},
        json={"workflow": "three-role-v2", "prompt": "Find the drive."},
    )
    assert created.status_code == 202
    round_id = created.json()["id"]
    tick(postgres, round_id)
    calls = []
    generated = []

    def generate(prompt):
        generated.append(prompt)
        return json.dumps({"continuation": "A light returns.", "rationale": "Fixed output."})

    with V2State(str(tmp_path), "replay-plot", ["contribute:plot"]) as state:
        api = V2TaskApi(str(client.base_url), "replay-plot", ["contribute:plot"])
        submit = api.submit

        def record_then_lose_ack(task_id, payload):
            receipt = submit(task_id, payload)
            calls.append((task_id, payload.copy(), receipt))
            raise TimeoutError("Simulated lost acknowledgement")

        api.submit = record_then_lose_ack
        with pytest.raises(TimeoutError):
            process_next_task(api, state, generate)
        assert state.data["status"] == "result"
        task_id = state.data["task_id"]
    admin.execute(
        "UPDATE storytelling.rounds SET deadline=clock_timestamp()-interval '1 second' WHERE id=%s",
        (round_id,),
    )
    admin.execute(
        "UPDATE storytelling.tasks SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
        (task_id,),
    )
    with V2State(str(tmp_path), "replay-plot", ["contribute:plot"]) as state:
        api = V2TaskApi(str(client.base_url), "replay-plot", ["contribute:plot"])
        submit = api.submit

        def record_replay(task_id, payload):
            receipt = submit(task_id, payload)
            calls.append((task_id, payload.copy(), receipt))
            return receipt

        api.submit = record_replay
        assert process_next_task(api, state, generate)
    assert len(generated) == 1
    assert len(calls) == 2 and calls[0] == calls[1]
    assert admin.execute(
        "SELECT count(*) FROM storytelling.submissions WHERE task_id=%s", (task_id,)
    ).fetchone()[0] == 1
