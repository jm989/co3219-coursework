import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
from os import getenv

import httpx
from fastapi import FastAPI, HTTPException

from .contracts import ROLES, Result, Task
from .inference import InferenceError, MockInference, Ollama


class Worker:
    def __init__(self, role, inference):
        self.role = role
        self.inference = inference
        self.lock = asyncio.Lock()
        self.completed = OrderedDict()

    async def execute(self, task: Task) -> Result:
        if task.role != self.role:
            raise HTTPException(422, "Task is assigned to a different worker")
        if task.phase in ("review", "revise") and task.target not in task.proposals:
            raise HTTPException(422, "Target proposal is required")
        if task.phase == "review" and task.target == task.role:
            raise HTTPException(422, "Workers cannot review their own proposals")
        async with self.lock:
            fingerprint = task.model_dump_json()
            if task.id in self.completed:
                previous, result = self.completed[task.id]
                if previous != fingerprint:
                    raise HTTPException(409, "Task identifier already used with a different payload")
                return result
            try:
                output = await self.inference.generate(task)
            except InferenceError as exc:
                raise HTTPException(503, f"Inference failed: {exc}") from exc
            result = Result(task_id=task.id, story_id=task.story.id,
                            base_version=task.story.version, agent_id=task.role,
                            phase=task.phase, output=output)
            self.completed[task.id] = (fingerprint, result)
            if len(self.completed) > 32:
                self.completed.popitem(last=False)
            return result


@asynccontextmanager
async def lifespan(app: FastAPI):
    role = getenv("AGENT_ROLE", "")
    if role not in ROLES:
        raise RuntimeError("Set AGENT_ROLE to plot, character, or continuity")
    mode = getenv("INFERENCE_MODE", "mock")
    if mode not in ("mock", "ollama"):
        raise RuntimeError("Set INFERENCE_MODE to mock or ollama")
    async with httpx.AsyncClient() as client:
        app.state.worker = Worker(role, Ollama(client) if mode == "ollama" else MockInference())
        yield


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "role": app.state.worker.role}


@app.post("/tasks")
async def execute(task: Task) -> Result:
    return await app.state.worker.execute(task)
