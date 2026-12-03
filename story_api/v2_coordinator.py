"""Durable three-role coordinator transitions, called under story/round locks."""
from uuid import uuid4
from psycopg.types.json import Jsonb
from story_api.round_state import finish

ROLES=('plot','character_dialogue','continuity')
INSTRUCTIONS='Continue consistently with the story and facts.'


def step(db,story,r):
    rid=r['id']
    now=db.execute('SELECT clock_timestamp() AS now').fetchone()['now']
    if now>=r['deadline']:
        finish(db,rid,'failed','round_expired','Round deadline elapsed.'); return
    if r['base_version']!=story['version']:
        finish(db,rid,'stale','stale_version','Story advanced; round discarded.'); return
    snap=db.execute('SELECT content,facts FROM storytelling.story_versions WHERE story_id=%s AND version=%s',(story['id'],r['base_version'])).fetchone()
    if snap is None or snap['content']!=story['content'] or snap['facts']!=story['facts']:
        finish(db,rid,'failed','snapshot_mismatch','Canonical state does not match its saved version.'); return
    tasks=db.execute('SELECT * FROM storytelling.tasks WHERE round_id=%s ORDER BY id FOR UPDATE',(rid,)).fetchall()
    if any(t['type']!='v2' or t['base_version']!=r['base_version'] for t in tasks):
        finish(db,rid,'failed','invalid_round_state','Round task state is inconsistent.'); return
    if any(t['status'] in ('failed','cancelled') or (t['attempts']>=2 and (t['status']=='pending' or (t['status']=='leased' and t['lease_expires_at']<=now))) for t in tasks):
        finish(db,rid,'failed','task_failed','A required task exhausted its leases.'); return
    rows=db.execute('SELECT * FROM storytelling.v2_results WHERE round_id=%s',(rid,)).fetchall()
    results={v['stage_key']:v for v in rows}; known={t['stage_key'] for t in tasks}
    ctx={'text':snap['content'],'facts':snap['facts']}
    def create(stage, capability, inputs):
        if stage in known: return
        db.execute("""INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,stage_key,required_capability,stage_input)
            VALUES (%s,%s,'v2',%s,%s,%s,%s,%s,%s) ON CONFLICT(round_id,stage_key) WHERE stage_key IS NOT NULL DO NOTHING""",
            (uuid4(),rid,r['base_version'],Jsonb(ctx),INSTRUCTIONS,stage,capability,Jsonb(inputs)))
        db.execute("UPDATE storytelling.rounds SET status='running' WHERE id=%s",(rid,))
    for role in ROLES: create('contribution:'+role,'contribute:'+role,{'role':role})
    if not all('contribution:'+role in results for role in ROLES): return
    contributions=[{'contribution_id':str(results['contribution:'+role]['id']),'role':role,
                    'author_worker_id':results['contribution:'+role]['worker_id'],
                    'text':results['contribution:'+role]['result']['text']} for role in ROLES]
    create('synthesis','synthesize',{'contributions':contributions})
    if 'synthesis' not in results: return
    def candidate(stage):
        x=results[stage]; v=x['result']; return {'candidate_id':str(x['id']),'author_worker_id':x['worker_id'],
          'parent_candidate_id':v.get('parent_candidate_id'),'feedback_review_id':v.get('feedback_review_id'),
          'contribution_ids':[c['contribution_id'] for c in contributions],'text':v['text']}
    first=candidate('synthesis'); create('review:1','review:candidate',{'candidate':first,'contributions':contributions})
    if 'review:1' not in results: return
    review=results['review:1']; rv=review['result']
    selected=first; selected_review=review
    if rv['decision']=='reject':
        feedback={'review_id':str(review['id']),'candidate_id':first['candidate_id'],'reviewer_worker_id':review['worker_id'],
                  'decision':rv['decision'],'reason':rv['reason'],'reviewer_contribution_roles':[c['role'] for c in contributions if c['author_worker_id']==review['worker_id']]}
        create('revision:1','synthesize',{'candidate':first,'feedback':feedback,'contributions':contributions})
        if 'revision:1' not in results: return
        selected=candidate('revision:1'); create('review:2','review:candidate',{'candidate':selected,'contributions':contributions})
        if 'review:2' not in results: return
        selected_review=results['review:2']
        if selected_review['result']['decision']=='reject':
            finish(db,rid,'rejected','review_rejected','Candidate rejected by independent review.'); return
    if selected_review['worker_id']==selected['author_worker_id'] or selected_review['result']['candidate_id']!=selected['candidate_id']:
        finish(db,rid,'failed','invalid_review','Independent saved review is missing or inconsistent.'); return
    # Fresh clock after both locks: this is the deadline decision instant.
    if db.execute('SELECT clock_timestamp() AS now').fetchone()['now']>=r['deadline']:
        finish(db,rid,'failed','round_expired','Round deadline elapsed.'); return
    content=story['content']+('\n\n' if story['content'] else '')+selected['text']
    updated=db.execute('UPDATE storytelling.stories SET content=%s,version=version+1,updated_at=clock_timestamp() WHERE id=%s AND version=%s RETURNING version',(content,story['id'],r['base_version'])).fetchone()
    if not updated:
        finish(db,rid,'stale','stale_version','Story advanced; round discarded.'); return
    db.execute('INSERT INTO storytelling.story_versions(story_id,version,content,facts,round_id) VALUES (%s,%s,%s,%s,%s)',(story['id'],updated['version'],content,Jsonb(story['facts']),rid))
    finish(db,rid,'committed',version=updated['version'],candidate_id=selected['candidate_id'],review_id=str(selected_review['id']))
