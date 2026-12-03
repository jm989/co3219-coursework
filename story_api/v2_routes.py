"""Versioned worker pull protocol; operations are short PostgreSQL transactions."""
from datetime import timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Response
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from story_api.errors import ApiError
from story_api.task_routes import clock
from story_api.validation import ShortText

WireUUID = Annotated[UUID, Field(strict=False)]
Worker = Annotated[ShortText, Field(max_length=128)]
Text4000 = Annotated[ShortText, Field(max_length=4000)]
Text8000 = Annotated[ShortText, Field(max_length=8000)]
Text2000 = Annotated[ShortText, Field(max_length=2000)]
Capability = Literal['contribute:plot','contribute:character_dialogue','contribute:continuity','synthesize','review:candidate']
Role = Literal['plot','character_dialogue','continuity']

class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class Claim(Model):
    worker_id: Worker
    workflow: Literal['three-role-v2']
    capabilities: list[Capability] = Field(min_length=1)

class Start(Model):
    worker_id: Worker
    lease_id: WireUUID

class Contribution(Model):
    type: Literal['contribution']
    role: Role
    text: Text4000

class Candidate(Model):
    type: Literal['candidate']
    text: Text8000
    parent_candidate_id: WireUUID | None = None
    feedback_review_id: WireUUID | None = None

class Review(Model):
    type: Literal['review']
    candidate_id: WireUUID
    decision: Literal['approve','reject']
    reason: Text2000

class Result(Model):
    worker_id: Worker
    lease_id: WireUUID
    submission_id: WireUUID
    base_version: int = Field(ge=0)
    result: Annotated[Contribution | Candidate | Review, Field(discriminator='type')]


def task_view(t):
    return {'workflow':'three-role-v2','round_id':str(t['round_id']),'story_id':str(t['story_id']),
            'base_version':t['base_version'],'round_deadline':t['deadline'].astimezone(timezone.utc),
            'story_context':t['context'],'instructions':t['instructions'],'task_id':str(t['id']),
            'stage_key':t['stage_key'],'attempt':t['attempts'],'required_capability':t['required_capability'],
            'lease_id':str(t['lease_id']),'lease_expires_at':t['lease_expires_at'].astimezone(timezone.utc),
            'input':t['stage_input'],'round_prompt':t['request']}

TASK = '''SELECT t.*,r.story_id,r.status AS round_status,r.base_version AS round_base,
          r.deadline,r.request,r.workflow FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id
          WHERE t.id=%s AND r.workflow='three-role-v2' FOR UPDATE OF r,t'''


def audit(db, task, kind):
    db.execute('''INSERT INTO storytelling.v2_events(id,round_id,stage_key,attempt,kind,payload)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(round_id,stage_key,attempt,kind) DO NOTHING''',
        (uuid4(),task['round_id'],task['stage_key'],task['attempts'],kind,Jsonb({'task_id':str(task['id']), 'lease_id':str(task['lease_id']) if task['lease_id'] else None})))


def eligible(t, worker):
    candidate = t['stage_input'].get('candidate')
    return not (t['stage_key'].startswith('review:') and candidate and candidate['author_worker_id']==worker)


RELEASED = object()


def claim(db, body):
    db.execute('SELECT pg_advisory_xact_lock(321910, hashtext(%s))',(body.worker_id,))
    prior=db.execute("""SELECT t.id,r.story_id,r.workflow FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id WHERE t.worker_id=%s AND t.status='leased'""",(body.worker_id,)).fetchone()
    if prior and prior['workflow'] != 'three-role-v2':
        # Lock in the shared story -> round -> task order before releasing an
        # expired v1 lease. A live v1 lease is never altered.
        db.execute('SELECT id FROM storytelling.stories WHERE id=%s FOR UPDATE',(prior['story_id'],))
        old=db.execute("""SELECT t.status,t.worker_id,t.lease_expires_at FROM storytelling.tasks t
            JOIN storytelling.rounds r ON r.id=t.round_id WHERE t.id=%s FOR UPDATE OF r,t""",(prior['id'],)).fetchone()
        if old and old['status']=='leased' and old['worker_id']==body.worker_id and old['lease_expires_at']<=clock(db):
            db.execute("UPDATE storytelling.tasks SET status='pending' WHERE id=%s",(prior['id'],))
            return RELEASED
        return None
    if prior:
        candidate=prior
        story=db.execute('SELECT id,version FROM storytelling.stories WHERE id=%s FOR UPDATE',(prior['story_id'],)).fetchone()
    else:
        candidate=db.execute("""SELECT t.id,r.story_id FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id JOIN storytelling.stories s ON s.id=r.story_id
            WHERE r.workflow='three-role-v2' AND r.status IN ('pending','running') AND r.deadline>clock_timestamp()
              AND t.required_capability=ANY(%s) AND (t.status='pending' OR (t.status='leased' AND t.lease_expires_at<=clock_timestamp()))
              AND (t.stage_key NOT LIKE 'review:%%' OR t.stage_input->'candidate'->>'author_worker_id'<>%s)
            ORDER BY t.created_at,t.id LIMIT 1 FOR UPDATE OF s SKIP LOCKED""",(body.capabilities,body.worker_id)).fetchone()
        if candidate is None: return None
        story=db.execute('SELECT id,version FROM storytelling.stories WHERE id=%s',(candidate['story_id'],)).fetchone()
    t=db.execute(TASK,(candidate['id'],)).fetchone()
    if not t or (prior and (t['worker_id']!=body.worker_id or t['status']!='leased')): return None
    now=clock(db)
    if t['round_status'] not in ('pending','running') or t['deadline']<=now or t['base_version']!=story['version']: return None
    if t['status']=='leased' and t['lease_expires_at']>now:
        return task_view(t) if t['worker_id']==body.worker_id and t['required_capability'] in body.capabilities and eligible(t,body.worker_id) else None
    if t['attempts']>=2: return None
    if t['required_capability'] not in body.capabilities or not eligible(t,body.worker_id):
        if prior: db.execute("UPDATE storytelling.tasks SET status='pending' WHERE id=%s",(t['id'],))
        return None
    lease=uuid4(); expires=min(now+timedelta(seconds=300),t['deadline'])
    db.execute("UPDATE storytelling.tasks SET status='leased',worker_id=%s,lease_id=%s,lease_expires_at=%s,attempts=attempts+1 WHERE id=%s",(body.worker_id,lease,expires,t['id']))
    db.execute('INSERT INTO storytelling.task_leases(id,task_id,worker_id,created_at,expires_at) VALUES (%s,%s,%s,%s,%s)',(lease,t['id'],body.worker_id,now,expires))
    t.update(worker_id=body.worker_id,lease_id=lease,lease_expires_at=expires,attempts=t['attempts']+1)
    audit(db,t,'leased'); return task_view(t)


def locked_task(db, task_id):
    parent=db.execute("SELECT r.story_id FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id WHERE t.id=%s AND r.workflow='three-role-v2'",(task_id,)).fetchone()
    if not parent: raise ApiError(404,'task_not_found','Task does not exist.')
    story=db.execute('SELECT id,version FROM storytelling.stories WHERE id=%s FOR UPDATE',(parent['story_id'],)).fetchone()
    t=db.execute(TASK,(task_id,)).fetchone()
    return story,t


def check_lease(db,t,story,body):
    now=clock(db)
    if now>=t['deadline']: raise ApiError(409,'round_expired','Round deadline elapsed.')
    old=db.execute('SELECT * FROM storytelling.task_leases WHERE id=%s AND task_id=%s',(body.lease_id,t['id'])).fetchone()
    if old and old['worker_id']==body.worker_id and (old['expires_at']<=now or old['id']!=t['lease_id']): raise ApiError(409,'lease_expired','Lease expired.')
    if t['worker_id']!=body.worker_id or t['lease_id']!=body.lease_id: raise ApiError(409,'lease_mismatch','Worker or lease does not match assigned task.')
    if t['status']!='leased' or t['round_status'] not in ('pending','running') or t['lease_expires_at']<=now: raise ApiError(409,'lease_expired','Lease expired.')
    if t['base_version']!=story['version']: raise ApiError(409,'stale_version','Story advanced; discard this task result.',current_version=story['version'])


def register_v2_routes(app,database):
    @app.post('/v2/tasks/claim')
    def claim_route(body: Claim):
        with database() as db: result=claim(db,body)
        if result is RELEASED:
            # End the first transaction before taking another story lock.
            with database() as db: result=claim(db,body)
        return Response(status_code=204) if result is None or result is RELEASED else result

    @app.post('/v2/tasks/{task_id}/generation-start')
    def start_route(task_id: UUID, body: Start):
        with database() as db:
            story,t=locked_task(db,task_id); check_lease(db,t,story,body)
            inserted=db.execute('''INSERT INTO storytelling.v2_generation_starts(lease_id,task_id,worker_id)
                VALUES (%s,%s,%s) ON CONFLICT(lease_id) DO NOTHING RETURNING lease_id''',(body.lease_id,task_id,body.worker_id)).fetchone()
            if not inserted: raise ApiError(409,'generation_already_started','Generation was already started for this lease.')
            audit(db,t,'generation_started')
        return {'task_id':str(task_id),'lease_id':str(body.lease_id),'dispatch_granted':True}

    @app.post('/v2/tasks/{task_id}/result')
    def result_route(task_id: UUID, body: Result):
        with database() as db:
            db.execute('SELECT pg_advisory_xact_lock(321911, hashtext(%s))',(str(body.submission_id),))
            payload=body.model_dump(mode='json',exclude_unset=True)
            previous=db.execute('SELECT * FROM storytelling.submissions WHERE id=%s',(body.submission_id,)).fetchone()
            if previous:
                if previous['task_id']==task_id and previous['request_body']==payload: return previous['acknowledgement']
                raise ApiError(409,'submission_conflict','Submission ID conflicts with an existing result.')
            story,t=locked_task(db,task_id)
            if clock(db)>=t['deadline']: raise ApiError(409,'round_expired','Round deadline elapsed.')
            if t['status']=='completed': raise ApiError(409,'task_completed','Task already has a recorded result.')
            check_lease(db,t,story,body)
            if body.base_version!=t['base_version']: raise ApiError(409,'stale_version','Result version does not match assigned task.',current_version=story['version'])
            if not db.execute('SELECT lease_id FROM storytelling.v2_generation_starts WHERE lease_id=%s AND task_id=%s AND worker_id=%s',(body.lease_id,task_id,body.worker_id)).fetchone(): raise ApiError(409,'generation_not_started','Generation has not been started for this lease.')
            result=payload['result']; stage=t['stage_key']; inp=t['stage_input']
            valid=(stage.startswith('contribution:') and result['type']=='contribution' and result['role']==inp['role']) or (stage=='synthesis' and result['type']=='candidate' and 'parent_candidate_id' not in result and 'feedback_review_id' not in result) or (stage=='revision:1' and result['type']=='candidate' and result.get('parent_candidate_id')==inp['candidate']['candidate_id'] and result.get('feedback_review_id')==inp['feedback']['review_id']) or (stage.startswith('review:') and result['type']=='review' and result['candidate_id']==inp['candidate']['candidate_id'] and eligible(t,body.worker_id))
            if not valid: raise ApiError(422,'invalid_request','Result does not match assigned task.')
            result_id=uuid4(); receipt={'task_id':str(task_id),'submission_id':str(body.submission_id),'status':'recorded','result_id':str(result_id)}
            db.execute('INSERT INTO storytelling.submissions(id,task_id,worker_id,lease_id,base_version,request_body,acknowledgement) VALUES (%s,%s,%s,%s,%s,%s,%s)',(body.submission_id,task_id,body.worker_id,body.lease_id,body.base_version,Jsonb(payload),Jsonb(receipt)))
            db.execute('INSERT INTO storytelling.v2_results(id,task_id,round_id,submission_id,stage_key,worker_id,result) VALUES (%s,%s,%s,%s,%s,%s,%s)',(result_id,task_id,t['round_id'],body.submission_id,stage,body.worker_id,Jsonb(result)))
            db.execute("UPDATE storytelling.tasks SET status='completed',completed_at=clock_timestamp() WHERE id=%s",(task_id,)); audit(db,t,'result_recorded')
        return receipt
