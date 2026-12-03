"""One persisted proposal/review round; no process-memory queue or model calls."""
import argparse
import json
import sys
import time
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from story_api.database import database
from story_api.errors import ApiError
from story_api.round_state import event, finish
from story_api.v2_coordinator import step as v2_step

ROUND_TIMEOUT_SECONDS = 900
TERMINAL = {"committed", "rejected", "stale", "failed"}


def outcome(db, rid):
    row = db.execute("""SELECT r.id,r.status,r.outcome_code,v.version FROM storytelling.rounds r
        LEFT JOIN storytelling.story_versions v ON v.round_id=r.id WHERE r.id=%s""", (rid,)).fetchone()
    return {key: str(value) if isinstance(value, UUID) else value for key,value in row.items()}


def step(db, rid):
    parent = db.execute("SELECT story_id FROM storytelling.rounds WHERE id=%s", (rid,)).fetchone()
    if parent is None:
        raise ApiError(404,"round_not_found","Round does not exist.")
    story = db.execute("SELECT * FROM storytelling.stories WHERE id=%s FOR UPDATE SKIP LOCKED",
                       (parent["story_id"],)).fetchone()
    if story is None:
        return None
    r = db.execute("SELECT * FROM storytelling.rounds WHERE id=%s FOR UPDATE", (rid,)).fetchone()
    if r["status"] in TERMINAL:
        return outcome(db,rid)
    db.execute("UPDATE storytelling.rounds SET last_checked_at=clock_timestamp() WHERE id=%s", (rid,))
    if r["workflow"] == "three-role-v2":
        v2_step(db, story, r)
        return outcome(db, rid)
    expired = db.execute("SELECT clock_timestamp() > %s + %s::interval AS expired",
                         (r["created_at"], f"{ROUND_TIMEOUT_SECONDS} seconds")).fetchone()["expired"]
    if expired:
        finish(db,rid,"failed","round_timeout","Round exceeded its 15-minute processing deadline.")
        return outcome(db,rid)
    if r["base_version"] != story["version"]:
        finish(db,rid,"stale","stale_version","Story advanced; round discarded.")
        return outcome(db,rid)
    snapshot = db.execute("SELECT content,facts FROM storytelling.story_versions WHERE story_id=%s AND version=%s",
                          (story["id"],r["base_version"])).fetchone()
    if snapshot is None or snapshot["content"] != story["content"] or snapshot["facts"] != story["facts"]:
        finish(db,rid,"failed","snapshot_mismatch","Canonical state does not match its saved version.")
        return outcome(db,rid)
    tasks = db.execute("SELECT * FROM storytelling.tasks WHERE round_id=%s ORDER BY id FOR UPDATE", (rid,)).fetchall()
    proposes = [t for t in tasks if t["type"] == "propose"]
    reviews = [t for t in tasks if t["type"] == "review"]
    if (len(proposes)>1 or len(reviews)>1 or (reviews and not proposes)
            or any(t["base_version"] != r["base_version"] for t in tasks)):
        finish(db,rid,"failed","invalid_round_state","Round task state is inconsistent.")
        return outcome(db,rid)
    if any(t["status"] in ("failed","cancelled") for t in tasks):
        finish(db,rid,"failed","task_failed","A required task failed or was cancelled.")
        return outcome(db,rid)
    context = {"text": snapshot["content"], "facts": snapshot["facts"]}
    request = json.dumps(r["request"],ensure_ascii=False)
    if not proposes:
        tid = uuid4()
        instructions = f"Propose the next passage, approximately 80 words. Preserve the established facts and advance this storytelling request: {request}"
        db.execute("""INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions)
                      VALUES (%s,%s,'propose',%s,%s,%s)""", (tid,rid,r["base_version"],Jsonb(context),instructions))
        db.execute("UPDATE storytelling.rounds SET status='running' WHERE id=%s", (rid,))
        event(db,rid,"proposal_requested",task_id=str(tid),base_version=r["base_version"])
        return outcome(db,rid)
    ptask = proposes[0]
    if ptask["status"] != "completed":
        return outcome(db,rid)
    prop = db.execute("""SELECT p.*,s.worker_id AS author FROM storytelling.proposals p
        JOIN storytelling.submissions s ON s.id=p.submission_id WHERE p.task_id=%s AND p.round_id=%s""",
        (ptask["id"],rid)).fetchone()
    if prop is None:
        finish(db,rid,"failed","missing_proposal","Completed proposal task has no saved proposal.")
        return outcome(db,rid)
    event(db,rid,"proposal_recorded",task_id=str(ptask["id"]),proposal_id=str(prop["id"]),submission_id=str(prop["submission_id"]))
    if not reviews:
        tid = uuid4()
        instructions = f"Review the proposed passage for contradictions, coherence and progress toward this storytelling request: {request}. Approve only if it preserves all established facts."
        db.execute("""INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,proposal_id)
            VALUES (%s,%s,'review',%s,%s,%s,%s)""", (tid,rid,r["base_version"],Jsonb(context),instructions,prop["id"]))
        db.execute("UPDATE storytelling.rounds SET status='running' WHERE id=%s", (rid,))
        event(db,rid,"review_requested",task_id=str(tid),proposal_id=str(prop["id"]))
        return outcome(db,rid)
    rtask = reviews[0]
    if rtask["proposal_id"] != prop["id"]:
        finish(db,rid,"failed","invalid_review","Review task references a different proposal.")
        return outcome(db,rid)
    if rtask["status"] != "completed":
        return outcome(db,rid)
    review = db.execute("""SELECT v.*,s.worker_id AS reviewer FROM storytelling.reviews v
        JOIN storytelling.submissions s ON s.id=v.submission_id WHERE v.task_id=%s AND v.round_id=%s""",
        (rtask["id"],rid)).fetchone()
    if review is None or review["proposal_id"] != prop["id"] or review["reviewer"] == prop["author"]:
        finish(db,rid,"failed","invalid_review","Independent saved review is missing or inconsistent.")
        return outcome(db,rid)
    event(db,rid,"review_recorded",task_id=str(rtask["id"]),proposal_id=str(prop["id"]),
          review_id=str(review["id"]),submission_id=str(review["submission_id"]),decision=review["decision"])
    if review["decision"] == "reject":
        finish(db,rid,"rejected","review_rejected","Proposal rejected by independent review.",review_id=str(review["id"]))
        return outcome(db,rid)
    content = story["content"] + ("\n\n" if story["content"] else "") + prop["text"]
    updated = db.execute("""UPDATE storytelling.stories SET content=%s,version=version+1,updated_at=clock_timestamp()
        WHERE id=%s AND version=%s RETURNING version""", (content,story["id"],r["base_version"])).fetchone()
    if updated is None:
        finish(db,rid,"stale","stale_version","Story advanced; round discarded.")
        return outcome(db,rid)
    db.execute("""INSERT INTO storytelling.story_versions(story_id,version,content,facts,round_id)
        VALUES (%s,%s,%s,%s,%s)""", (story["id"],updated["version"],content,Jsonb(story["facts"]),rid))
    finish(db,rid,"committed",version=updated["version"],proposal_id=str(prop["id"]),review_id=str(review["id"]))
    return outcome(db,rid)


def run_once(conninfo="", *, round_id=None, limit=32):
    results = []
    seen = []
    for _ in range(1 if round_id is not None else limit):
        with database(conninfo, application_name="co3219-coordinator") as db:
            if round_id is not None:
                rid = round_id
            else:
                # Acquire the story lock before consuming a batch slot and retain
                # it through step(). Busy stories do not fill the bounded scan.
                row = db.execute("""SELECT r.id FROM storytelling.rounds r
                    JOIN storytelling.stories s ON s.id=r.story_id
                    WHERE r.status IN ('pending','running') AND NOT(r.id=ANY(%s::uuid[]))
                    ORDER BY r.last_checked_at NULLS FIRST,r.created_at,r.id LIMIT 1
                    FOR UPDATE OF s SKIP LOCKED""", (seen,)).fetchone()
                if row is None:
                    break
                rid = row["id"]
                seen.append(rid)
            result = step(db,rid)
        if result is not None:
            results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--round",type=UUID,help="Process this round once, including terminal replay")
    parser.add_argument("--interval",type=float,default=0.5)
    parser.add_argument("--batch-size",type=int,default=32)
    args = parser.parse_args()
    if args.interval < 0.05 or not 1 <= args.batch_size <= 1000:
        parser.error("interval must be >=0.05 and batch-size between 1 and 1000")
    while True:
        try:
            result = run_once(round_id=args.round,limit=args.batch_size)
            if args.once or args.round:
                print(json.dumps(result))
                return 0
        except (psycopg.Error,ApiError):
            print("Coordinator database operation unavailable; retry later.",file=sys.stderr)
            if args.once or args.round:
                return 1
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
