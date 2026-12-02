"""Round transitions. Caller must hold the parent story lock first."""
from uuid import uuid4
from psycopg.types.json import Jsonb


def event(db, round_id, kind, **payload):
    # This first slice has one proposal/review; event kind is its durable transition key.
    db.execute("""INSERT INTO storytelling.round_events(id,round_id,kind,payload)
                  VALUES (%s,%s,%s,%s) ON CONFLICT(round_id,kind) DO NOTHING""",
               (uuid4(), round_id, kind, Jsonb(payload)))


def finish(db, round_id, status, code=None, message=None, **payload):
    changed = db.execute("""UPDATE storytelling.rounds SET status=%s,outcome_code=%s,outcome_message=%s,
                  finished_at=clock_timestamp() WHERE id=%s AND status IN ('pending','running')
                  RETURNING id""", (status,code,message,round_id)).fetchone()
    if changed is None:
        return
    db.execute("""UPDATE storytelling.tasks SET status='cancelled',completed_at=clock_timestamp()
                  WHERE round_id=%s AND status IN ('pending','leased')""", (round_id,))
    event(db, round_id, f"round_{status}", code=code, **payload)
