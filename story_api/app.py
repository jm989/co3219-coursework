"""Short database transactions; no in-memory canonical state or demo fallback."""
from datetime import timezone
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from story_api.errors import ApiError
from story_api.database import database as connect_database
from story_api.validation import DatabaseText, ShortText
from story_api.task_routes import register_task_routes

STATUS = {"pending": "queued", "running": "running", "committed": "completed",
          "rejected": "rejected", "stale": "stale", "failed": "failed"}


class StoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: Annotated[ShortText, Field(max_length=200)]
    content: DatabaseText = Field(default="", max_length=32000)
    facts: list[Annotated[ShortText, Field(max_length=1000)]] = Field(default_factory=list, max_length=100)


class RoundInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prompt: Annotated[ShortText, Field(max_length=1000)]


def create_app(conninfo: str = "") -> FastAPI:
    """Empty conninfo uses libpq PG* environment settings, including private auth."""
    app = FastAPI(title="Story API", version="0.1.0")

    def database(*, snapshot=False):
        return connect_database(conninfo, snapshot=snapshot)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status,
                            content={"error": {"code": exc.code, "message": exc.message, **exc.details}})

    @app.exception_handler(psycopg.Error)
    async def database_error(request: Request, exc: psycopg.Error):
        # Never return driver diagnostics, credentials or submitted SQL values.
        return JSONResponse(status_code=503, content={"error": {
            "code": "database_unavailable", "message": "Database operation unavailable; retry later."}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": {
            "code": "invalid_request", "message": "Request fields or identifiers are invalid."}})

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"error": {
            "code": "not_found" if exc.status_code == 404 else "http_error",
            "message": "Resource not found." if exc.status_code == 404 else "Request not allowed."}})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with database() as db:
            # Runtime reads check grants and story/round/lease migration objects.
            db.execute("SELECT id,title,content,facts,version FROM storytelling.stories LIMIT 0")
            db.execute("SELECT request_key,request_payload FROM storytelling.rounds LIMIT 0")
            db.execute("SELECT story_id,version FROM storytelling.story_versions LIMIT 0")
            db.execute("SELECT id,expires_at FROM storytelling.task_leases LIMIT 0")
            db.execute("SELECT outcome_code,last_checked_at FROM storytelling.rounds LIMIT 0")
            db.execute("SELECT id,payload FROM storytelling.round_events LIMIT 0")
        return {"status": "ready"}

    def story(db, sid, lock=False):
        row = db.execute("SELECT id,title,content,facts,version FROM storytelling.stories WHERE id=%s"
                         + (" FOR UPDATE" if lock else ""), (sid,)).fetchone()
        if row is None:
            raise ApiError(404, "story_not_found", "Story does not exist.")
        return row

    @app.post("/api/stories", status_code=201)
    def create_story(body: StoryInput):
        sid = uuid4()
        with database() as db:
            row = db.execute("""INSERT INTO storytelling.stories(id,title,content,facts)
                VALUES (%s,%s,%s,%s) RETURNING id,title,content,facts,version""",
                (sid, body.title, body.content, Jsonb(body.facts))).fetchone()
            db.execute("""INSERT INTO storytelling.story_versions(story_id,version,content,facts)
                VALUES (%s,0,%s,%s)""", (sid, body.content, Jsonb(body.facts)))
        return row

    @app.get("/api/stories/{story_id}")
    def get_story(story_id: UUID):
        with database() as db:
            return story(db, story_id)

    @app.post("/api/stories/{story_id}/rounds", status_code=202)
    def create_round(story_id: UUID, body: RoundInput,
                     idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]):
        if not idempotency_key.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in idempotency_key):
            raise ApiError(422, "invalid_request", "Idempotency-Key must contain 1–128 visible ASCII characters.")
        payload = body.model_dump()
        with database() as db:
            current = story(db, story_id, lock=True)
            # Serialise per story across processes; replay precedes busy/version checks.
            prior = db.execute("""SELECT id,request_payload FROM storytelling.rounds
                WHERE story_id=%s AND request_key=%s""", (story_id, idempotency_key)).fetchone()
            if prior:
                if prior["request_payload"] != payload:
                    raise ApiError(409, "idempotency_conflict", "Key was used with a different request.")
                rid = prior["id"]
            else:
                active = db.execute("""SELECT id FROM storytelling.rounds
                    WHERE story_id=%s AND status IN ('pending','running')""", (story_id,)).fetchone()
                if active:
                    raise ApiError(409, "story_busy", "Story already has an active round.")
                rid = uuid4()
                db.execute("""INSERT INTO storytelling.rounds
                    (id,story_id,base_version,request,request_key,request_payload)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
                    (rid, story_id, current["version"], body.prompt, idempotency_key, Jsonb(payload)))
        # This is a stable acceptance receipt; GET reports the current state.
        return {"id": rid, "status": "queued"}

    def round_view(db, row):
        audit = db.execute("SELECT id,kind,payload,created_at FROM storytelling.round_events WHERE round_id=%s ORDER BY created_at,id",
                           (row["id"],)).fetchall()
        for item in audit:
            item["created_at"] = item["created_at"].astimezone(timezone.utc)

        return {"id": row["id"], "story_id": row["story_id"], "base_version": row["base_version"],
                "prompt": row["request"], "status": STATUS[row["status"]], "version": row["version"],
                "created_at": row["created_at"].astimezone(timezone.utc),
                "finished_at": row["finished_at"].astimezone(timezone.utc) if row["finished_at"] else None,
                "events": audit, "error": row["outcome_message"]}

    round_query = """SELECT r.*, v.version FROM storytelling.rounds r
        LEFT JOIN storytelling.story_versions v ON v.round_id=r.id WHERE r.story_id=%s"""

    @app.get("/api/stories/{story_id}/rounds")
    def list_rounds(story_id: UUID):
        with database(snapshot=True) as db:
            story(db, story_id)
            rows = db.execute(round_query + " ORDER BY r.created_at DESC,r.id DESC LIMIT 8", (story_id,)).fetchall()
            return [round_view(db, row) for row in rows]

    @app.get("/api/stories/{story_id}/rounds/{round_id}")
    def get_round(story_id: UUID, round_id: UUID):
        with database(snapshot=True) as db:
            story(db, story_id)
            row = db.execute(round_query + " AND r.id=%s", (story_id, round_id)).fetchone()
            if row is None:
                raise ApiError(404, "round_not_found", "Round does not exist for this story.")
            return round_view(db, row)

    register_task_routes(app, database)
    return app


app = create_app()
