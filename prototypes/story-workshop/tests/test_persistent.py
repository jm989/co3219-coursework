import json

import httpx
import pytest
from fastapi.testclient import TestClient

from storytelling.persistent import create_app


STORY = "10000000-0000-0000-0000-000000000001"
ROUND = "10000000-0000-0000-0000-000000000002"
STORY_PATH = f"/api/stories/{STORY}"


def test_persistent_mode_proxies_only_story_and_round_routes():
    requests = []

    def upstream(request):
        requests.append(request)
        match request.method, request.url.path:
            case "POST", "/api/stories":
                assert json.loads(request.content) == {"title": "Station", "content": "Opening", "facts": []}
                return httpx.Response(201, json={"id": STORY, "version": 0})
            case "GET", path if path == STORY_PATH:
                return httpx.Response(200, json={"id": STORY, "version": 1, "content": "<b>Literal text</b>"})
            case "GET", path if path == STORY_PATH + "/rounds":
                return httpx.Response(200, json=[{"id": ROUND, "status": "completed", "version": 1}])
            case "POST", path if path == STORY_PATH + "/rounds":
                assert request.headers["Idempotency-Key"] == "client-1"
                assert "Authorization" not in request.headers and "Cookie" not in request.headers
                assert json.loads(request.content) == {"prompt": "Find the archive."}
                return httpx.Response(202, json={"id": ROUND, "status": "queued"})
        raise AssertionError(f"Unexpected upstream path {request.url.path}")

    with TestClient(create_app("http://private-api:8000", transport=httpx.MockTransport(upstream))) as browser:
        assert 'data-backend="persistent"' in browser.get("/").text
        assert browser.post("/api/stories", json={"title": "Station", "content": "Opening", "facts": []}).status_code == 201
        response = browser.get(STORY_PATH)
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["content"] == "<b>Literal text</b>"
        response = browser.post(STORY_PATH + "/rounds", json={"prompt": "Find the archive."},
                                headers={"Idempotency-Key": "client-1", "Authorization": "test", "Cookie": "test"})
        assert response.status_code == 202 and response.json()["id"] == ROUND
        assert browser.get(STORY_PATH + "/rounds").json()[0]["status"] == "completed"
        assert browser.post("/v1/tasks/claim", json={}).status_code == 404
        assert browser.get("/api/stories/demo").status_code == 422
        assert browser.post("/api/stories", content=b"{}").status_code == 415

    assert len(requests) == 4


@pytest.mark.parametrize("outcome", ["busy", "offline", "unexpected"])
def test_errors_preserve_story_api_semantics_without_retry_or_demo_fallback(outcome):
    requests = []

    def upstream(request):
        requests.append(request)
        if outcome == "offline":
            raise httpx.ReadTimeout("fixture timeout", request=request)
        if outcome == "unexpected":
            return httpx.Response(200, text="<html>Wrong upstream</html>")
        return httpx.Response(409, json={"error": {"code": "story_busy", "message": "Story already has an active round."}})

    with TestClient(create_app("http://story-api:8000", transport=httpx.MockTransport(upstream))) as browser:
        result = browser.post(STORY_PATH + "/rounds", json={"prompt": "Follow the signal."},
                              headers={"Idempotency-Key": "stable"})

    assert len(requests) == 1
    if outcome == "busy":
        assert result.status_code == 409 and result.json()["error"]["code"] == "story_busy"
    elif outcome == "offline":
        assert result.status_code == 503 and result.json()["error"]["code"] == "story_api_unavailable"
    else:
        assert result.status_code == 502 and result.json()["error"]["code"] == "invalid_story_api_response"


@pytest.mark.parametrize("url", ["file:///tmp/api", "http://user@api:8000", "http://api:8000/nested"])
def test_persistent_mode_requires_an_api_origin(url):
    with pytest.raises(ValueError, match="STORY_API_URL"):
        create_app(url)
