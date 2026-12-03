"""Serve Story Workshop against the existing authoritative Story API."""

from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response


def api_error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def create_app(api_url: str | None = None, *, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    api_url = (api_url or getenv("STORY_API_URL", "")).strip()
    url = urlsplit(api_url)
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
            or url.path not in {"", "/"} or url.query or url.fragment):
        raise ValueError("STORY_API_URL must be the HTTP(S) origin of the private Story API")

    workflow = getenv("STORY_WORKFLOW", "v1")
    if workflow not in {"v1", "three-role-v2"}:
        raise ValueError("STORY_WORKFLOW must be v1 or three-role-v2")

    page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    page = page.replace('data-backend="demo"', f'data-backend="persistent" data-workflow="{workflow}"', 1)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(base_url=api_url, timeout=8, trust_env=False, transport=transport) as client:
            app.state.story_api = client
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    async def forward(request: Request, path: str) -> Response:
        headers = {"Accept": "application/json"}
        body = bytearray()
        if request.method == "POST":
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                return api_error(415, "invalid_request", "Send a JSON request.")
            headers["Content-Type"] = "application/json"
            async for chunk in request.stream():
                if len(body) + len(chunk) > 2_000_000:
                    return api_error(413, "request_too_large", "The request is too large.")
                body.extend(chunk)
            key = request.headers.get("idempotency-key")
            if key is not None:
                headers["Idempotency-Key"] = key

        try:
            upstream = await request.app.state.story_api.request(
                request.method, path, headers=headers, content=bytes(body),
            )
        except httpx.RequestError:
            return api_error(503, "story_api_unavailable", "The Story API is unavailable. Try again shortly.")

        if upstream.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            return api_error(502, "invalid_story_api_response", "The Story API returned an unexpected response.")
        return Response(upstream.content, upstream.status_code, media_type="application/json",
                        headers={"Cache-Control": "no-store"})

    @app.get("/")
    async def index():
        return HTMLResponse(page)

    @app.post("/api/stories")
    async def create_story(request: Request):
        return await forward(request, "/api/stories")

    @app.get("/api/stories/{story_id}")
    async def story(request: Request, story_id: UUID):
        return await forward(request, f"/api/stories/{story_id}")

    @app.api_route("/api/stories/{story_id}/rounds", methods=["GET", "POST"])
    async def rounds(request: Request, story_id: UUID):
        return await forward(request, f"/api/stories/{story_id}/rounds")

    return app
