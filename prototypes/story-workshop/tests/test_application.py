import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from storytelling.backend import DemoBackend, StaleVersion
from storytelling.contracts import Contribution, ROLES, Task
from storytelling.coordinator import Coordinator, create_app
from storytelling.inference import InferenceError, MockInference, Ollama
from storytelling.worker import Worker


@pytest.mark.parametrize("failure", [None, "offline", "timeout", "invalid"])
def test_ollama(monkeypatch, failure):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.setenv("OLLAMA_TIMEOUT", "0.01")
    attempts = []

    async def handler(request):
        attempts.append(request)
        if failure == "offline":
            raise httpx.ConnectError("offline", request=request)
        if failure == "timeout":
            await asyncio.sleep(1)
        if failure == "invalid":
            return httpx.Response(200, json={"response": "invalid JSON"})
        return httpx.Response(200, json={
            "response": '{"proposal":"A new event","reasoning_summary":"Advances the plot"}',
            "eval_count": 20,
        })

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            task = Task(id="test", role="plot", phase="propose", story=await DemoBackend().get("demo"),
                        request="Continue the story.")
            if failure:
                with pytest.raises(InferenceError):
                    await Ollama(client).generate(task)
            else:
                assert isinstance(await Ollama(client).generate(task), Contribution)

    asyncio.run(scenario())
    assert len(attempts) == (2 if failure in ("offline", "timeout") else 1)
    assert attempts[0].url.path == "/api/generate"


def test_worker_duplicate():
    async def scenario():
        worker = Worker("plot", MockInference())
        task = Task(id="same", role="plot", phase="propose", story=await DemoBackend().get("demo"),
                    request="Continue the story.")
        one, two = await asyncio.gather(worker.execute(task), worker.execute(task))
        assert one is two
        with pytest.raises(HTTPException) as error:
            await worker.execute(task.model_copy(update={"request": "Different"}))
        assert error.value.status_code == 409

    asyncio.run(scenario())


@pytest.mark.parametrize("valid", [True, False])
def test_ollama_plain_fallback_keeps_validation(monkeypatch, valid):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    requests = []

    async def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if "format" in payload:
            return httpx.Response(501, json={"error": "structured output is unavailable"})
        assert "must match this schema:" in payload["system"]
        assert '"reasoning_summary"' in payload["system"]
        output = {"proposal": "A valid continuation"}
        if valid:
            output["reasoning_summary"] = "Preserves established facts"
        return httpx.Response(200, json={"response": json.dumps(output)})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            inference = Ollama(client)
            task = Task(id="fallback", role="plot", phase="propose",
                        story=await DemoBackend().get("demo"), request="Continue.")
            for _ in range(2):
                if valid:
                    assert isinstance(await inference.generate(task), Contribution)
                else:
                    with pytest.raises(InferenceError):
                        await inference.generate(task)

    asyncio.run(scenario())
    assert ["format" in payload for payload in requests] == [True, False, False]


class OneStaleBackend(DemoBackend):
    async def commit(self, story_id, base_version, passage, round_id):
        if base_version == 1:
            await super().commit(story_id, 1, "A concurrent update.", "external")
        return await super().commit(story_id, base_version, passage, round_id)


@pytest.mark.parametrize("unavailable", [set(), {"continuity"}, set(ROLES)])
def test_round_staleness_and_failing_workers(unavailable):
    async def scenario():
        backend = OneStaleBackend()
        workers = {role: Worker(role, MockInference()) for role in ROLES}

        async def handler(request):
            role = request.url.host
            if role in unavailable:
                return httpx.Response(503)
            result = await workers[role].execute(Task.model_validate_json(request.content))
            return httpx.Response(200, json=result.model_dump())

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            coordinator = Coordinator(backend, client, {r: f"http://{r}" for r in ROLES})
            record = coordinator.submit("demo", "Explore the device.")
            runner = asyncio.create_task(coordinator.run())
            try:
                await asyncio.wait_for(coordinator.queue.join(), 2)
            finally:
                runner.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await runner
            story = await backend.get("demo")
            if len(unavailable) == 3:
                assert record["status"] == "failed"
                assert story.version == 1
                return
            assert record["status"] == "completed"
            assert story.version == 3
            assert "concurrent update" in story.content
            assert "unlocked the sealed door" in story.content
            assert "opened without a key" not in story.content
            assert any(event["state"] == "stale" for event in record["events"])
            assert any(event.get("phase") == "revise" for event in record["events"])
            with pytest.raises(StaleVersion):
                await backend.commit("demo", 1, "stale prose", "stale")

    asyncio.run(scenario())


def test_interface_and_unknown_story():
    with TestClient(create_app(DemoBackend())) as client:
        assert "Committed story" in client.get("/").text
        assert client.get("/api/stories/missing").status_code == 404
        assert client.post("/api/stories/demo/rounds", json={"prompt": " "}).status_code == 422


def test_worker_timeout_leaves_authoritative_story_unchanged(monkeypatch):
    monkeypatch.setenv("WORKER_TIMEOUT", "0.01")

    async def delayed_worker(request):
        await asyncio.sleep(1)
        raise AssertionError("Worker was not cancelled at the configured timeout")

    async def scenario():
        backend = DemoBackend()
        async with httpx.AsyncClient(transport=httpx.MockTransport(delayed_worker)) as client:
            coordinator = Coordinator(backend, client, {r: f"http://{r}" for r in ROLES})
            record = coordinator.submit("demo", "Open the door.")
            runner = asyncio.create_task(coordinator.run())
            try:
                await asyncio.wait_for(coordinator.queue.join(), 1)
            finally:
                runner.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await runner
        assert record["status"] == "failed"
        assert all(event["error"] == "TimeoutError" for event in record["events"])
        assert (await backend.get("demo")).version == 1

    asyncio.run(scenario())
