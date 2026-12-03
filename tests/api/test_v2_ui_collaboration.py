"""Local browser-to-worker rehearsal using fixed model responses."""
from contextlib import ExitStack
import json
import socket
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import uvicorn

from test_v2_polling_worker import STAGES, tick
from test_v2_ui_round import create_app, playwright
from worker.v2 import V2State, V2TaskApi, process_next_task


def test_browser_round_revision_and_new_observer(client, admin, postgres, tmp_path, monkeypatch):
    monkeypatch.setenv("STORY_WORKFLOW", "three-role-v2")
    app = create_app(str(client.base_url))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            first, second = browser.new_page(), browser.new_page()
            first.goto(origin)
            first.get_by_label("Title", exact=True).fill("Rehearsal")
            first.get_by_label("Opening text").fill("At the station.")
            first.get_by_role("button", name="Create story").click()
            playwright.expect(first.locator("#version")).to_have_text("· v0")
            url = first.url
            story_id = parse_qs(urlsplit(url).query)["story"][0]
            second.goto(url)
            playwright.expect(second.locator("#version")).to_have_text("· v0")
            first.locator("#prompt").fill("Find the drive.")
            second.locator("#prompt").fill("Find another route.")
            def round_submission(response):
                return response.request.method == "POST" and urlsplit(response.url).path.endswith("/rounds")

            with first.expect_response(round_submission) as accepted:
                first.get_by_role("button", name="Send request").click()
            assert accepted.value.status == 202
            playwright.expect(first.locator("#status")).to_contain_text("Request recorded")
            with second.expect_response(round_submission) as busy:
                second.get_by_role("button", name="Send request").click()
            assert busy.value.status == 409
            assert busy.value.json()["error"]["code"] == "story_busy"
            playwright.expect(second.locator("#status")).to_contain_text("active")
            row = admin.execute("SELECT id FROM storytelling.rounds WHERE story_id=%s", (story_id,)).fetchall()
            assert len(row) == 1
            round_id = str(row[0][0])
            roles = {
                "worker-plot": ["contribute:plot", "synthesize", "review:candidate"],
                "worker-character": ["contribute:character_dialogue", "synthesize", "review:candidate"],
                "worker-continuity": ["contribute:continuity", "synthesize", "review:candidate"],
            }
            with ExitStack() as stack:
                workers = {}
                for name, capabilities in roles.items():
                    directory = tmp_path / name
                    directory.mkdir()
                    state = stack.enter_context(V2State(directory, name, capabilities))
                    workers[name] = (V2TaskApi(str(client.base_url), name, capabilities), state)
                for index, stage in enumerate(STAGES):
                    tick(postgres, round_id)
                    name = stage["claim"]["request"]["worker_id"]
                    result = stage["submission"]["request"]["result"]
                    answer = ({"verdict": "accept" if index == 6 else "revise", "rationale": "Fixed review."}
                              if result["type"] == "review"
                              else {"continuation": result["text"], "rationale": "Fixed output."})
                    api, state = workers[name]
                    assert process_next_task(api, state, lambda prompt: json.dumps(answer))
            tick(postgres, round_id)
            assert admin.execute("SELECT count(*) FROM storytelling.story_versions WHERE round_id=%s", (round_id,)).fetchone()[0] == 1
            newcomer = browser.new_page()
            newcomer.goto(url)
            corrected = STAGES[5]["submission"]["request"]["result"]["text"]
            rejected = STAGES[3]["submission"]["request"]["result"]["text"]
            canonical = client.get(f"/api/stories/{story_id}").json()
            assert canonical["version"] == 1
            assert corrected in canonical["content"] and rejected not in canonical["content"]
            for page in (first, second, newcomer):
                playwright.expect(page.locator("#version")).to_have_text("· v1")
                playwright.expect(page.locator("#prose")).to_have_text(canonical["content"])
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        assert not thread.is_alive()
