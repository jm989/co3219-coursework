from datetime import datetime, timedelta, timezone
from uuid import UUID
from story_api.observe_recovery import snapshot

RID='11111111-1111-4111-8111-111111111111'
UID='22222222-2222-4222-8222-222222222222'
TID=UUID('33333333-3333-4333-8333-333333333333')
LID=UUID('44444444-4444-4444-8444-444444444444')

class Cursor:
    def __init__(self, value): self.value=value
    def fetchone(self): return self.value
    def fetchall(self): return self.value
class DB:
    def __init__(self, row, history): self.row=row; self.history=history; self.queries=[]
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def execute(self, q, args):
        self.queries.append(q)
        return Cursor(self.row if len(self.queries)==1 else self.history)

def test_guard_and_history():
    now=datetime.now(timezone.utc); expiry=now+timedelta(seconds=200); worker=UID+'-session'
    row=(TID,'contribution:plot','leased',worker,LID,expiry,1,'running',now,now,now,expiry)
    db=DB(row, [(LID,worker,now,expiry,now)])
    candidate=snapshot(RID,UID,lambda: db)['candidate']
    assert candidate['guard_passed_at_snapshot'] and candidate['lease_history'][0]['worker_id']==worker
    assert all(q.lstrip().upper().startswith('SELECT') for q in db.queries)
    for change in ({3:'other'}, {5:now-timedelta(seconds=1)}, {9:None}, {2:'completed'}):
        r=list(row)
        for index,value in change.items(): r[index]=value
        assert not snapshot(RID,UID,lambda: DB(r,[]))['candidate']['guard_passed_at_snapshot']
