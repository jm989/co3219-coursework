"""Read-only task/lease snapshot for a coordinated worker recovery experiment."""
import argparse
import json
import os
from datetime import datetime, timezone
from uuid import UUID

from story_api.evaluate import database

QUERY = """SELECT t.id, t.stage_key, t.status, t.worker_id, t.lease_id,
 t.lease_expires_at, t.attempts, r.status, clock_timestamp(),
 gs.created_at, l.created_at, l.expires_at
 FROM storytelling.tasks t JOIN storytelling.rounds r ON r.id=t.round_id
 LEFT JOIN storytelling.v2_generation_starts gs ON gs.lease_id=t.lease_id AND gs.task_id=t.id AND gs.worker_id=t.worker_id
 LEFT JOIN storytelling.task_leases l ON l.id=t.lease_id AND l.task_id=t.id
 WHERE t.round_id=%s AND t.stage_key='contribution:plot'"""
HISTORY = """SELECT l.id,l.worker_id,l.created_at,l.expires_at,gs.created_at
 FROM storytelling.task_leases l LEFT JOIN storytelling.v2_generation_starts gs
 ON gs.lease_id=l.id AND gs.task_id=l.task_id AND gs.worker_id=l.worker_id
 WHERE l.task_id=%s ORDER BY l.created_at,l.id"""


def snapshot(round_id, pod_uid, connect=database):
    round_id, pod_uid = str(UUID(round_id)), str(UUID(pod_uid))
    with connect() as db:
        row = db.execute(QUERY, (round_id,)).fetchone()
        result = {'observed_at': datetime.now(timezone.utc).isoformat(), 'round_id': round_id,
                  'pod_uid': pod_uid, 'candidate': None}
        if row is None:
            return result
        task, stage, status, worker, lease, expires, attempts, round_status, now, started, created, history_expires = row
        guard = (status == 'leased' and round_status in ('pending', 'running') and worker is not None
                 and worker.startswith(pod_uid + '-') and lease is not None and expires is not None
                 and expires > now and started is not None and created is not None and history_expires == expires)
        history = db.execute(HISTORY, (task,)).fetchall()
        result['candidate'] = {'task_id': str(task), 'stage': stage, 'task_status': status,
            'round_status': round_status, 'worker_id': worker, 'lease_id': str(lease) if lease else None,
            'lease_expires_at': str(expires) if expires else None, 'db_observed_at': str(now),
            'generation_started_at': str(started) if started else None, 'attempts': attempts,
            'guard_passed_at_snapshot': guard,
            'lease_history': [{'lease_id': str(lid), 'worker_id': wid, 'created_at': str(created_at),
                               'expires_at': str(expires_at), 'generation_started_at': str(start) if start else None}
                              for lid, wid, created_at, expires_at, start in history]}
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--round-id', required=True)
    p.add_argument('--pod-uid', required=True)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    # O_EXCL preserves every previous observation. This tool does not delete pods or POST.
    fd = os.open(a.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(snapshot(a.round_id, a.pod_uid), f, indent=2)
        f.write('\n')


if __name__ == '__main__':
    main()
