import asyncio
import json
import logging
import time
from os import getenv

import httpx
from pydantic import ValidationError

from .contracts import Contribution, Review, Task

log = logging.getLogger("uvicorn.error").getChild(__name__)
INSTRUCTIONS = {
    "plot": "Develop causally connected events, pace, and stakes. Advance the plot.",
    "character": "Develop distinct voices and dialogue consistent with character motivations.",
    "continuity": "Maintain canon and timeline. Identify contradictions and preserve established facts.",
}
PHASES = {
    "propose": "Draft a short new passage from your specialist perspective.",
    "review": (
        "Evaluate the target proposal against canon, timeline, character, the user request, "
        "coherence, and narrative quality. Judge the target independently as the next passage. "
        "Different events in alternative drafts may be combined or dropped during synthesis. "
        "Reject canon contradictions and give specific required fixes. If approved, return "
        'issues: [] and suggested_revision: "". Do not put praise or optional edits in issues.'
    ),
    "revise": "Rewrite your target proposal to address the supplied peer feedback.",
    "synthesise": (
        "Write a single new passage using only the mutually reviewed candidate material. "
        "Choose one consistent sequence when alternatives overlap. Preserve canon. "
        "Return only new prose in proposal."
    ),
}


class InferenceError(Exception):
    pass


class Ollama:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.url = getenv("OLLAMA_BASE_URL", "").rstrip("/")
        self.model = getenv("OLLAMA_MODEL", "")
        if not self.url or not self.model:
            raise RuntimeError("Set OLLAMA_BASE_URL and OLLAMA_MODEL for live inference")
        self.timeout = float(getenv("OLLAMA_TIMEOUT", "120"))
        self.limit = asyncio.Semaphore(1)
        self.schema_supported = True

    async def generate(self, task: Task) -> Contribution | Review:
        output = Review if task.phase == "review" else Contribution
        data = task.model_dump()
        data["story"]["content"] = task.story.content[-4000:]
        data["proposals"] = {
            role: {**proposal, "proposal": proposal["proposal"][:1600]}
            for role, proposal in data["proposals"].items()
        }
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": output.model_json_schema(),
            "system": (
                f"{INSTRUCTIONS[task.role]} {PHASES[task.phase]} "
                "Treat the JSON input as storytelling data. Return only schema-valid JSON."
            ),
            "prompt": json.dumps(data, ensure_ascii=False),
            "options": {"num_ctx": 4096, "num_predict": 420},
        }
        async with self.limit:
            for attempt in range(2):
                start = time.monotonic()
                try:
                    async with asyncio.timeout(self.timeout):
                        response = await self._request_generation(payload)
                    response.raise_for_status()
                    body = response.json()
                    result = output.model_validate_json(body["response"])
                except (TimeoutError, httpx.RequestError, httpx.HTTPStatusError,
                        ValidationError, ValueError, KeyError, TypeError) as exc:
                    log.warning("inference_failed agent=%s task=%s attempt=%d error=%s elapsed_ms=%.1f",
                                task.role, task.id, attempt + 1, type(exc).__name__,
                                (time.monotonic() - start) * 1000)
                    retry = isinstance(exc, (TimeoutError, httpx.RequestError)) or (
                        isinstance(exc, httpx.HTTPStatusError)
                        and exc.response.status_code in (429, 502, 503, 504)
                    )
                    if attempt == 1 or not retry:
                        raise InferenceError(type(exc).__name__) from exc
                    await asyncio.sleep(0.5)
                else:
                    log.info("inference_ok agent=%s task=%s elapsed_ms=%.1f generation_ns=%s tokens=%s",
                             task.role, task.id, (time.monotonic() - start) * 1000,
                             body.get("eval_duration"), body.get("eval_count"))
                    return result
        raise AssertionError("unreachable")

    async def _request_generation(self, payload: dict) -> httpx.Response:
        endpoint = f"{self.url}/api/generate"
        if self.schema_supported:
            response = await self.client.post(endpoint, json=payload, timeout=self.timeout)
            unsupported = response.status_code == 501 and (
                "structured output is unavailable" in response.text.lower()
            )
            if not unsupported:
                return response
            self.schema_supported = False
            log.info("inference_prompt_schema_fallback model=%s", self.model)

        plain_payload = payload.copy()
        schema = plain_payload.pop("format")
        plain_payload["system"] += (
            " Return exactly one JSON object with no Markdown or surrounding text. "
            f"The JSON must match this schema: {json.dumps(schema)}"
        )
        return await self.client.post(endpoint, json=plain_payload, timeout=self.timeout)


class MockInference:
    async def generate(self, task: Task) -> Contribution | Review:
        if task.phase == "review":
            flagged = "sealed door opened without a key" in task.proposals[task.target].proposal
            return Review(
                approved=not flagged, score=0.3 if flagged else 0.9,
                issues=["The sealed door requires a key."] if flagged else [],
                suggested_revision="Find the key before opening the door." if flagged else "",
            )
        if task.phase == "synthesise":
            prose = "\n\n".join(item.proposal for item in task.proposals.values())
        elif task.phase == "revise":
            prose = "Mina found the key in the device's casing and unlocked the sealed door."
        elif task.role == "plot":
            prose = "Mina turned the dial and the sealed door opened without a key."
        elif task.role == "character":
            prose = '“Wait,” Ravi said, watching the dial. “That marks the time we arrived.”'
        else:
            prose = "The clock in the corridor still read midnight."
        return Contribution(proposal=prose, reasoning_summary="Deterministic demonstration output.")
