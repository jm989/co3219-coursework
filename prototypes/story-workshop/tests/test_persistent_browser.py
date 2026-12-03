"""Run with Playwright to exercise real browser sessions against fixed API replies."""

import json
from os import getenv
import socket
from threading import Thread

import httpx
import pytest
import uvicorn

from storytelling.persistent import create_app


playwright = pytest.importorskip("playwright.sync_api")
STORY = "10000000-0000-0000-0000-000000000001"
FIRST = "10000000-0000-0000-0000-000000000002"
SECOND = "10000000-0000-0000-0000-000000000003"


@pytest.fixture
def workshop():
    story = {"id": STORY, "version": 0, "content": "They reached the station."}
    rounds = {}
    submitted = []
    outage = [False]

    def upstream(request):
        if outage[0]:
            raise httpx.ReadTimeout("fixture API unavailable", request=request)
        if request.method == "POST" and request.url.path == "/api/stories":
            return httpx.Response(201, json=story)
        if request.url.path == f"/api/stories/{STORY}":
            return httpx.Response(200, json=story)
        assert request.url.path == f"/api/stories/{STORY}/rounds"
        if request.method == "GET":
            return httpx.Response(200, json=list(reversed(rounds.values())))
        key = request.headers["Idempotency-Key"]
        prompt = json.loads(request.content)["prompt"]
        submitted.append((key, prompt))
        if key in rounds:
            return httpx.Response(202, json={"id": rounds[key]["id"], "status": "queued"})
        if not rounds:
            rounds[key] = {"id": FIRST, "status": "queued", "version": None,
                           "events": [{"kind": "proposal_requested"}]}
            raise httpx.ReadTimeout("fixture lost acceptance response", request=request)
        rounds[key] = {"id": SECOND, "status": "rejected", "version": None,
                       "events": [{"kind": "review_recorded"}, {"kind": "round_rejected"}]}
        return httpx.Response(202, json={"id": SECOND, "status": "queued"})

    app = create_app("http://story-api:8000", transport=httpx.MockTransport(upstream))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        runner = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        runner.start()
        try:
            yield origin, story, rounds, submitted, outage
        finally:
            server.should_exit = True
            runner.join(timeout=8)
            assert not runner.is_alive()


def test_browser_reload_retry_and_shared_persistent_view(workshop):
    origin, story, rounds, submitted, outage = workshop
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=getenv("WORKSHOP_BROWSER_EXECUTABLE"))
        first = browser.new_page()
        first.goto(origin)
        first.get_by_label("Title", exact=True).fill("Station")
        first.get_by_label("Opening text").fill(story["content"])
        first.get_by_role("button", name="Create story").click()
        playwright.expect(first.locator("#version")).to_have_text("· v0")
        url = first.url
        second = browser.new_page()
        second.goto(url)
        playwright.expect(second.locator("#version")).to_have_text("· v0")

        first.get_by_label("What should happen next?").fill("Find the drive.")
        first.get_by_role("button", name="Send request").click()
        playwright.expect(first.locator("#status")).to_contain_text("may already have been queued")
        playwright.expect(second.locator("#activity")).to_contain_text("in progress")
        first.reload()
        playwright.expect(first.locator("#prompt")).to_have_value("Find the drive.")
        first.get_by_role("button", name="Retry request").click()
        playwright.expect(first.locator("#status")).to_contain_text("Request recorded")
        assert len(rounds) == 1
        assert submitted[0] == submitted[1] and submitted[0][1] == "Find the drive."

        passage = "<strong>They found the drive.</strong>"
        story.update(version=1, content=passage)
        rounds[submitted[0][0]].update(status="completed", version=1, events=[
            {"kind": "review_recorded"}, {"kind": "round_committed"},
        ])
        for page in (first, second):
            playwright.expect(page.locator("#version")).to_have_text("· v1")
            playwright.expect(page.locator("#prose")).to_have_text(passage)
            playwright.expect(page.locator("#prose strong")).to_have_count(0)
        playwright.expect(first.get_by_text("Independent review saved")).to_be_visible()

        second.get_by_label("What should happen next?").fill("Leave the station.")
        second.get_by_role("button", name="Send request").click()
        playwright.expect(first.locator("#rounds")).to_contain_text("Rejected")
        assert submitted[2][0] != submitted[0][0]
        playwright.expect(first.locator("#version")).to_have_text("· v1")

        outage[0] = True
        playwright.expect(first.locator("#activity")).to_contain_text("unavailable")
        playwright.expect(first.locator("#prose")).to_have_text(passage)
        outage[0] = False
        third = browser.new_page()
        third.goto(url)
        playwright.expect(third.locator("#version")).to_have_text("· v1")
        playwright.expect(third.locator("#prose")).to_have_text(passage)
        playwright.expect(third.locator("#rounds")).to_contain_text("Rejected")
        browser.close()
