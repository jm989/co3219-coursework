"""Independent browser regressions for pending request workflow identity."""
import json
import os
import socket
from threading import Thread

import httpx
import pytest
import uvicorn

from storytelling.persistent import create_app

playwright = pytest.importorskip("playwright.sync_api")
STORY = "10000000-0000-4000-8000-000000000001"
ROUND = "10000000-0000-4000-8000-000000000002"


@pytest.fixture
def ui(monkeypatch):
    requests = []
    state = {"mode": "timeout"}

    def upstream(request):
        if request.method == "GET":
            if request.url.path.endswith("/rounds"):
                return httpx.Response(200, json=[])
            return httpx.Response(200, json={"id": STORY, "version": 0, "content": "A station."})
        requests.append((request.headers["Idempotency-Key"], request.content))
        if state["mode"] == "timeout":
            raise httpx.ReadTimeout("lost response", request=request)
        if state["mode"] == "busy":
            return httpx.Response(409, json={"error": {"code": "story_busy", "message": "Story busy"}})
        return httpx.Response(202, json={"id": ROUND, "status": "queued"})

    def start(workflow):
        monkeypatch.setenv("STORY_WORKFLOW", workflow)
        app = create_app("http://story-api:8000", transport=httpx.MockTransport(upstream))
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        return server, thread, f"http://127.0.0.1:{listener.getsockname()[1]}"

    yield start, requests, state


@pytest.mark.parametrize("workflow,expected", [
    ("v1", {"prompt": "Find the drive."}),
    ("three-role-v2", {"prompt": "Find the drive.", "workflow": "three-role-v2"}),
])
def test_frozen_request_survives_reload(ui, workflow, expected):
    start, requests, state = ui
    server, thread, origin = start(workflow)
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=os.getenv("WORKSHOP_BROWSER_EXECUTABLE"))
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            playwright.expect(page.locator("#version")).to_have_text("· v0")
            page.locator("#prompt").fill("Find the drive.")
            page.get_by_role("button", name="Send request").click()
            playwright.expect(page.locator("#status")).to_contain_text("may already have been queued")
            assert json.loads(requests[0][1]) == expected
            page.reload()
            playwright.expect(page.locator("#prompt")).to_have_value("Find the drive.")
            state["mode"] = "ok"
            page.get_by_role("button", name="Retry request").click()
            playwright.expect(page.locator("#status")).to_contain_text("Request recorded")
            assert requests[0] == requests[1]
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)


def test_invalid_workflow_rejected(monkeypatch):
    monkeypatch.setenv("STORY_WORKFLOW", "unsupported")
    with pytest.raises(ValueError):
        create_app("http://story-api:8000")


def test_legacy_pending_is_replayed_as_v1_when_v2_enabled(ui):
    start, requests, state = ui
    server, thread, origin = start("three-role-v2")
    state["mode"] = "ok"
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            page.evaluate("""([story]) => sessionStorage.setItem(
                "story-workshop:pending:" + story,
                JSON.stringify({key: "a".repeat(32), prompt: "Old request."}))""", [STORY])
            page.reload()
            playwright.expect(page.locator("#prompt")).to_have_value("Old request.")
            page.get_by_role("button", name="Retry request").click()
            playwright.expect(page.locator("#status")).to_contain_text("Request recorded")
            assert requests == [("a" * 32, b'{"prompt":"Old request."}')]
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)


def test_busy_result_clears_saved_request(ui):
    start, requests, state = ui
    server, thread, origin = start("three-role-v2")
    state["mode"] = "busy"
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            playwright.expect(page.locator("#version")).to_have_text("· v0")
            page.locator("#prompt").fill("Try once.")
            page.get_by_role("button", name="Send request").click()
            playwright.expect(page.locator("#status")).to_contain_text("Story busy")
            assert page.evaluate("(story) => sessionStorage.getItem('story-workshop:pending:' + story)", STORY) is None
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)


def test_corrupt_modern_pending_cannot_be_migrated_as_legacy(ui):
    start, requests, state = ui
    server, thread, origin = start("three-role-v2")
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            page.evaluate("""(story) => sessionStorage.setItem(
                "story-workshop:pending:" + story,
                JSON.stringify({key: "b".repeat(32), prompt: "Old", payload: null}))""", STORY)
            page.reload()
            playwright.expect(page.get_by_role("button", name="Send request")).to_be_disabled()
            assert requests == []
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)


def test_storage_removal_error_preserves_error_feedback(ui):
    start, requests, state = ui
    server, thread, origin = start("three-role-v2")
    state["mode"] = "busy"
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            playwright.expect(page.locator("#version")).to_have_text("· v0")
            page.evaluate("""() => {
                Storage.prototype.removeItem = function () { throw new Error("denied"); };
            }""")
            page.locator("#prompt").fill("Try once.")
            page.get_by_role("button", name="Send request").click()
            playwright.expect(page.locator("#status")).to_contain_text("storage")
            assert len(requests) == 1
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)


@pytest.mark.parametrize("initial,next_mode", [("v1", "three-role-v2"), ("three-role-v2", "v1")])
def test_saved_request_survives_served_workflow_change(ui, initial, next_mode):
    start, requests, state = ui
    server, thread, origin = start(initial)
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.goto(f"{origin}/?story={STORY}")
            playwright.expect(page.locator("#version")).to_have_text("· v0")
            page.locator("#prompt").fill("Uncertain request.")
            page.get_by_role("button", name="Send request").click()
            playwright.expect(page.locator("#status")).to_contain_text("may already have been queued")

            def change_workflow(route):
                response = route.fetch()
                body = response.text()
                old = f'data-workflow="{initial}"'
                assert old in body
                route.fulfill(response=response, body=body.replace(old, f'data-workflow="{next_mode}"'))

            page.route("**/?story=*", change_workflow)
            page.reload()
            assert page.locator("html").get_attribute("data-workflow") == next_mode
            state["mode"] = "ok"
            page.get_by_role("button", name="Retry request").click()
            playwright.expect(page.locator("#status")).to_contain_text("Request recorded")
            assert requests[0] == requests[1]
            expected = {"prompt": "Uncertain request."}
            if initial == "three-role-v2":
                expected["workflow"] = initial
            assert json.loads(requests[1][1]) == expected
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
