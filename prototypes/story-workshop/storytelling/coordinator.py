import asyncio
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from os import getenv
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import ValidationError

from .backend import DemoBackend, StaleVersion, StoryBackend, StoryNotFound
from .contracts import Contribution, Review, ROLES, Result, RoundRequest, Task

log = logging.getLogger("uvicorn.error").getChild(__name__)


class RoundFailed(Exception):
    pass


class Coordinator:
    def __init__(self, backend: StoryBackend, client, workers, revisions=1):
        self.backend = backend
        self.client = client
        self.workers = workers
        self.revisions = revisions
        self.rounds = OrderedDict()
        self.queue = asyncio.Queue(maxsize=8)

    def submit(self, story_id, prompt):
        round_id = str(uuid4())
        self.queue.put_nowait((round_id, story_id, prompt))
        self.rounds[round_id] = {
            "id": round_id, "story_id": story_id, "status": "queued", "events": [],
        }
        if len(self.rounds) > 64:
            for old_id, item in self.rounds.items():
                if item["status"] in ("completed", "failed"):
                    del self.rounds[old_id]
                    break
        return self.rounds[round_id]

    async def run(self):
        while True:
            round_id, story_id, prompt = await self.queue.get()
            record = self.rounds[round_id]
            record["status"] = "running"
            try:
                for attempt in range(2):
                    story = await self.backend.get(story_id)
                    passage = await self.generate(record, story, prompt)
                    try:
                        committed = await self.backend.commit(story_id, story.version, passage, round_id)
                    except StaleVersion:
                        record["events"].append({"state": "stale", "base_version": story.version})
                        if attempt:
                            raise RoundFailed("Story changed twice. Submit the request again.")
                    else:
                        record.update(status="completed", version=committed.version)
                        break
            except RoundFailed as exc:
                record.update(status="failed", error=str(exc))
            except Exception:
                log.exception("round_failed round=%s", round_id)
                record.update(status="failed", error="An application component is unavailable.")
            finally:
                self.queue.task_done()

    async def task(self, record, story, prompt, role, phase, proposals=None, target=None, feedback=None):
        task = Task(id=str(uuid4()), story=story, request=prompt, role=role, phase=phase,
                    proposals=proposals or {}, target=target, feedback=feedback)
        event = {"task": task.id, "agent": role, "phase": phase, "target": target,
                 "base_version": story.version, "state": "assigned"}
        record["events"].append(event)
        for attempt in range(2):
            try:
                timeout = float(getenv("WORKER_TIMEOUT", "250"))
                async with asyncio.timeout(timeout):
                    response = await self.client.post(
                        f"{self.workers[role]}/tasks", json=task.model_dump(), timeout=timeout,
                    )
                response.raise_for_status()
                result = Result.model_validate(response.json())
                if (result.task_id, result.agent_id, result.story_id, result.base_version, result.phase) != (
                    task.id, role, story.id, story.version, phase
                ) or not isinstance(result.output, Review if phase == "review" else Contribution):
                    raise ValueError("Worker returned mismatched task data")
            except (TimeoutError, httpx.HTTPError, ValueError, ValidationError) as exc:
                if attempt == 0 and isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                    await asyncio.sleep(0.3)
                    continue
                event.update(state="failed", error=type(exc).__name__)
                log.warning("task_failed task=%s role=%s phase=%s error=%s",
                            task.id, role, phase, type(exc).__name__)
                return None
            event.update(state="completed", output=result.output.model_dump())
            log.info("task_completed task=%s role=%s phase=%s version=%s",
                     task.id, role, phase, story.version)
            return result.output
        raise AssertionError("unreachable")

    async def generate(self, record, story, prompt):
        proposals = {}
        for role in ROLES:
            result = await self.task(record, story, prompt, role, "propose")
            if result:
                proposals[role] = result

        accepted = {}
        for role in ROLES:
            if role not in proposals:
                continue
            reviewers = [r for r in ("continuity", "plot", "character") if r != role]
            for attempt in range(self.revisions + 1):
                review = None
                for reviewer in reviewers:
                    review = await self.task(record, story, prompt, reviewer, "review", proposals, role)
                    if review is not None:
                        break
                if review is None:
                    break
                if review.approved and not review.issues:
                    accepted[role] = proposals[role]
                    break
                if attempt == self.revisions:
                    break
                revised = await self.task(record, story, prompt, role, "revise", proposals, role, review)
                if not revised:
                    break
                proposals[role] = revised

        if not accepted:
            raise RoundFailed("No contribution passed independent peer review.")
        if len(accepted) == 1:
            return next(iter(accepted.values())).proposal
        for role in ("continuity", "plot", "character"):
            merged = await self.task(record, story, prompt, role, "synthesise", accepted)
            if not merged or merged.identified_conflicts:
                continue
            review_input = {role: merged}
            for reviewer in ROLES:
                if reviewer == role:
                    continue
                review = await self.task(record, story, prompt, reviewer, "review", review_input, role)
                if review is not None:
                    if review.approved and not review.issues:
                        return merged.proposal
                    break
        raise RoundFailed("No combined passage passed independent review.")


def create_app(backend: StoryBackend):
    @asynccontextmanager
    async def lifespan(app):
        mode = getenv("BACKEND_MODE", "demo")
        if mode != "demo" and isinstance(backend, DemoBackend):
            raise RuntimeError("The authoritative backend adapter must be supplied before deployment")
        workers = {r: getenv(f"{r.upper()}_WORKER_URL", f"http://127.0.0.1:{8101 + i}").rstrip("/")
                   for i, r in enumerate(ROLES)}
        async with httpx.AsyncClient() as client:
            app.state.coordinator = Coordinator(backend, client, workers,
                                                min(3, max(0, int(getenv("MAX_REVISIONS", "1")))))
            runner = asyncio.create_task(app.state.coordinator.run())
            try:
                yield
            finally:
                runner.cancel()
                with suppress(asyncio.CancelledError):
                    await runner

    app = FastAPI(lifespan=lifespan)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/")
    async def index():
        return FileResponse(Path(__file__).with_name("index.html"))

    @app.get("/api/stories/{story_id}")
    async def story(story_id: str):
        try:
            return await backend.get(story_id)
        except StoryNotFound as exc:
            raise HTTPException(404, "Story not found") from exc

    @app.post("/api/stories/{story_id}/rounds", status_code=202)
    async def submit(story_id: str, request: RoundRequest):
        await story(story_id)
        prompt = request.prompt.strip()
        if not prompt:
            raise HTTPException(422, "Enter a storytelling request")
        try:
            record = app.state.coordinator.submit(story_id, prompt)
        except asyncio.QueueFull as exc:
            raise HTTPException(429, "The storytelling queue is full. Try again later.") from exc
        return {"id": record["id"], "status": record["status"]}

    @app.get("/api/stories/{story_id}/rounds")
    async def rounds(story_id: str):
        await story(story_id)
        return [item for item in reversed(app.state.coordinator.rounds.values())
                if item["story_id"] == story_id][:8]

    return app


app = create_app(DemoBackend())
