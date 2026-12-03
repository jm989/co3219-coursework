"""Real local backend coverage for a browser-originated v2 round."""
import os
import socket
import sys
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from threading import Thread

import pytest
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototypes/story-workshop"))
from storytelling.persistent import create_app

playwright = pytest.importorskip("playwright.sync_api")


def test_browser_creates_v2_round_against_real_backend(client, admin, monkeypatch):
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
            browser = runtime.chromium.launch(executable_path=os.getenv("WORKSHOP_BROWSER_EXECUTABLE"))
            page = browser.new_page()
            page.goto(origin)
            page.get_by_label("Title", exact=True).fill("UI integration")
            page.get_by_label("Opening text").fill("At the station.")
            page.get_by_role("button", name="Create story").click()
            playwright.expect(page.locator("#version")).to_have_text("· v0")
            page.locator("#prompt").fill("Find the drive.")
            page.get_by_role("button", name="Send request").click()
            playwright.expect(page.locator("#status")).to_contain_text("Request recorded")
            story_id = parse_qs(urlsplit(page.url).query)["story"][0]
            rows = admin.execute(
                "SELECT workflow FROM storytelling.rounds WHERE story_id = %s", (story_id,),
            ).fetchall()
            assert rows == [("three-role-v2",)]
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        assert not thread.is_alive()
