"""Durable pull protocol. Coordinator task creation is implemented separately."""
from datetime import timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Response
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from story_api.errors import ApiError
from story_api.validation import NonblankText

LEASE_SECONDS = 300
WireUUID = Annotated[UUID, Field(strict=False)]
WorkerID = Annotated[NonblankText, Field(min_length=1)]


class ClaimInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    worker_id: WorkerID
    capabilities: list[Literal["propose", "review"]] = Field(min_length=1)


class ProposalInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    type: Literal["proposal"]
    text: Annotated[NonblankText, Field(min_length=1, max_length=8000)]


class ReviewInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    type: Literal["review"]
    proposal_id: WireUUID
    decision: Literal["approve", "reject"]
    reason: Annotated[NonblankText, Field(min_length=1, max_length=2000)]


class ResultInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    worker_id: WorkerID
    lease_id: WireUUID
    submission_id: WireUUID
    base_version: int = Field(ge=0)
    result: Annotated[ProposalInput | ReviewInput, Field(discriminator="type")]


TASK = """SELECT t.*,r.story_id,r.base_version AS round_base,r.status AS round_status
          FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id
          WHERE t.id=%s FOR UPDATE OF r,t"""
INDEPENDENT = """NOT EXISTS (
    SELECT 1 FROM storytelling.proposals p JOIN storytelling.submissions sub ON sub.id=p.submission_id
    WHERE p.id=t.proposal_id AND sub.worker_id=%s)"""


def clock(db):
    return db.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def cancel_stale(db, task):
    # Caller holds the story lock; every task mutation in this API locks story first.
    db.execute("""UPDATE storytelling.rounds SET status='stale',finished_at=clock_timestamp()
                  WHERE id=%s AND status IN ('pending','running')""", (task["round_id"],))
    db.execute("""UPDATE storytelling.tasks SET status='cancelled',completed_at=clock_timestamp()
                  WHERE round_id=%s AND status IN ('pending','leased')""", (task["round_id"],))


def obsolete(task, story):
    return task["base_version"] != task["round_base"] or task["round_base"] != story["version"]


def independent(db, task, worker_id):
    if task["type"] != "review":
        return True
    author = db.execute("""SELECT sub.worker_id FROM storytelling.proposals p
        JOIN storytelling.submissions sub ON sub.id=p.submission_id WHERE p.id=%s""",
        (task["proposal_id"],)).fetchone()
    return author is not None and author["worker_id"] != worker_id


def claim_view(db, task):
    proposal = None
    if task["type"] == "review":
        row = db.execute("SELECT id,text FROM storytelling.proposals WHERE id=%s",
                         (task["proposal_id"],)).fetchone()
        proposal = {"proposal_id": str(row["id"]), "text": row["text"]}
    return {"task_id": str(task["id"]), "round_id": str(task["round_id"]), "type": task["type"],
            "lease_id": str(task["lease_id"]), "lease_expires_at": task["lease_expires_at"].astimezone(timezone.utc),
            "story_id": str(task["story_id"]), "base_version": task["base_version"],
            "story_context": task["context"], "instructions": task["instructions"], "proposal": proposal}


def claim_task(db, body):
    # Serialize claims for this process identity across API replicas. Hash collisions
    # only serialize unrelated callers; the unique partial index remains authoritative.
    db.execute("SELECT pg_advisory_xact_lock(321910, hashtext(%s))", (body.worker_id,))
    prior = db.execute("""SELECT t.id,r.story_id FROM storytelling.tasks t
        JOIN storytelling.rounds r ON r.id=t.round_id WHERE t.worker_id=%s AND t.status='leased'""",
        (body.worker_id,)).fetchone()
    if prior:
        candidate = prior
        story = db.execute("SELECT id,version FROM storytelling.stories WHERE id=%s FOR UPDATE",
                           (candidate["story_id"],)).fetchone()
    else:
        # SKIP LOCKED lets another story progress while this story is being mutated.
        # Lock one story per transaction, then its round/task (same order as results).
        candidate = db.execute("""SELECT t.id,r.story_id FROM storytelling.tasks t
            JOIN storytelling.rounds r ON r.id=t.round_id JOIN storytelling.stories s ON s.id=r.story_id
            WHERE r.status IN ('pending','running') AND t.type=ANY(%s)
            AND (t.status='pending' OR (t.status='leased' AND t.lease_expires_at<=clock_timestamp()))
            AND """ + INDEPENDENT + """ ORDER BY t.created_at,t.id LIMIT 1
            FOR UPDATE OF s SKIP LOCKED""", (body.capabilities, body.worker_id)).fetchone()
        if candidate is None:
            return None
        story = db.execute("SELECT id,version FROM storytelling.stories WHERE id=%s",
                           (candidate["story_id"],)).fetchone()
    task = db.execute(TASK, (candidate["id"],)).fetchone()
    if prior and (task["worker_id"] != body.worker_id or task["status"] != "leased"):
        # Another caller reclaimed it while we waited. Do not lock a second story.
        return None
    if obsolete(task, story):
        cancel_stale(db, task)
        return None
    if task["round_status"] not in ("pending", "running"):
        db.execute("""UPDATE storytelling.tasks SET status='cancelled',completed_at=clock_timestamp()
                      WHERE id=%s AND status IN ('pending','leased')""", (task["id"],))
        return None
    now = clock(db)
    if task["status"] == "leased" and task["lease_expires_at"] > now:
        return claim_view(db, task) if (task["worker_id"] == body.worker_id
                and task["type"] in body.capabilities
                and independent(db, task, body.worker_id)) else None
    if task["status"] not in ("pending", "leased"):
        return None
    if task["type"] not in body.capabilities or not independent(db, task, body.worker_id):
        # Release this caller's expired lease; poll again before locking another story.
        if prior:
            db.execute("UPDATE storytelling.tasks SET status='pending' WHERE id=%s", (task["id"],))
        return None
    lease = uuid4()
    expires = now + timedelta(seconds=LEASE_SECONDS)
    db.execute("""UPDATE storytelling.tasks SET status='leased',worker_id=%s,lease_id=%s,
                  lease_expires_at=%s,attempts=attempts+1 WHERE id=%s""",
               (body.worker_id, lease, expires, task["id"]))
    db.execute("""INSERT INTO storytelling.task_leases(id,task_id,worker_id,created_at,expires_at)
                  VALUES (%s,%s,%s,%s,%s)""", (lease, task["id"], body.worker_id, now, expires))
    task.update(worker_id=body.worker_id, lease_id=lease, lease_expires_at=expires)
    return claim_view(db, task)


def record_result(db, task_id, body):
    # Submission ID is globally unique, including across different stories/tasks.
    # Serialize that identity before the story lock, so races return a deterministic
    # receipt/conflict rather than surfacing a unique-constraint failure as 503.
    db.execute("SELECT pg_advisory_xact_lock(321911, hashtext(%s))", (str(body.submission_id),))
    payload = body.model_dump(mode="json")
    previous = db.execute("SELECT * FROM storytelling.submissions WHERE id=%s", (body.submission_id,)).fetchone()
    if previous:
        if previous["task_id"] == task_id and previous["request_body"] == payload:
            return previous["acknowledgement"]
        raise ApiError(409, "submission_conflict", "Submission ID was used with different content or task.")
    parent = db.execute("""SELECT r.story_id FROM storytelling.tasks t
        JOIN storytelling.rounds r ON r.id=t.round_id WHERE t.id=%s""", (task_id,)).fetchone()
    if parent is None:
        raise ApiError(404, "task_not_found", "Task does not exist.")
    story = db.execute("SELECT id,version FROM storytelling.stories WHERE id=%s FOR UPDATE",
                       (parent["story_id"],)).fetchone()
    task = db.execute(TASK, (task_id,)).fetchone()
    if task["status"] == "completed":
        raise ApiError(409, "task_completed", "Task already has a recorded result.")
    if obsolete(task, story):
        cancel_stale(db, task)
        # Return the error until the caller exits its transaction: cancellation must
        # commit before raising the HTTP error, rather than being rolled back by it.
        return ApiError(409, "stale_version", "Story advanced; discard this task result.",
                        current_version=story["version"])
    if body.base_version != task["base_version"]:
        raise ApiError(409, "stale_version", "Result version does not match assigned task.",
                       current_version=story["version"])
    old = db.execute("SELECT * FROM storytelling.task_leases WHERE id=%s AND task_id=%s",
                     (body.lease_id, task_id)).fetchone()
    if old and old["worker_id"] == body.worker_id and (
            old["expires_at"] <= clock(db) or old["id"] != task["lease_id"]):
        raise ApiError(409, "lease_expired", "Lease expired or was superseded; discard this result.")
    if task["worker_id"] != body.worker_id or task["lease_id"] != body.lease_id:
        raise ApiError(409, "lease_mismatch", "Worker or lease does not match assigned task.")
    if (task["status"] != "leased" or task["round_status"] not in ("pending", "running")
            or task["lease_expires_at"] <= clock(db)):
        raise ApiError(409, "lease_expired", "Task has no active lease; discard this result.")
    expected = "proposal" if task["type"] == "propose" else "review"
    if body.result.type != expected:
        raise ApiError(422, "invalid_request", "Result type does not match assigned task.")
    if task["type"] == "review":
        if body.result.proposal_id != task["proposal_id"]:
            raise ApiError(422, "invalid_request", "Review references a different proposal.")
        if not independent(db, task, body.worker_id):
            raise ApiError(409, "lease_mismatch", "Proposal author cannot submit its independent review.")
    proposal_id = uuid4() if task["type"] == "propose" else task["proposal_id"]
    receipt = {"task_id": str(task_id), "submission_id": str(body.submission_id),
               "status": "recorded", "proposal_id": str(proposal_id)}
    db.execute("""INSERT INTO storytelling.submissions
        (id,task_id,worker_id,lease_id,base_version,request_body,acknowledgement)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (body.submission_id, task_id, body.worker_id, body.lease_id, body.base_version, Jsonb(payload), Jsonb(receipt)))
    if task["type"] == "propose":
        db.execute("""INSERT INTO storytelling.proposals(id,task_id,round_id,submission_id,text)
                      VALUES (%s,%s,%s,%s,%s)""",
                   (proposal_id, task_id, task["round_id"], body.submission_id, body.result.text))
    else:
        db.execute("""INSERT INTO storytelling.reviews
                      (id,task_id,round_id,submission_id,proposal_id,decision,reason)
                      VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                   (uuid4(), task_id, task["round_id"], body.submission_id, proposal_id,
                    body.result.decision, body.result.reason))
    db.execute("UPDATE storytelling.tasks SET status='completed',completed_at=clock_timestamp() WHERE id=%s", (task_id,))
    return receipt


def register_task_routes(app: FastAPI, database):
    @app.post("/v1/tasks/claim")
    def claim(body: ClaimInput):
        with database() as db:
            response = claim_task(db, body)
        return Response(status_code=204) if response is None else response

    @app.post("/v1/tasks/{task_id}/result")
    def result(task_id: UUID, body: ResultInput):
        with database() as db:
            response = record_result(db, task_id, body)
        if isinstance(response, ApiError):
            raise response
        return response
