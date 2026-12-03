"""Runtime database/schema readiness, without passwords or driver diagnostics."""
import sys
import psycopg
from story_api.database import database
from story_api.errors import ApiError


def check_ready(db):
    for query in [
        "SELECT id,title,content,facts,version FROM storytelling.stories LIMIT 0",
        "SELECT request_key,request_payload FROM storytelling.rounds LIMIT 0",
        "SELECT story_id,version FROM storytelling.story_versions LIMIT 0",
        "SELECT id,expires_at FROM storytelling.task_leases LIMIT 0",
        "SELECT outcome_code,last_checked_at FROM storytelling.rounds LIMIT 0",
        "SELECT id,payload FROM storytelling.round_events LIMIT 0",
        "SELECT workflow,deadline FROM storytelling.rounds LIMIT 0",
        "SELECT stage_key,required_capability,stage_input FROM storytelling.tasks LIMIT 0",
        "SELECT lease_id FROM storytelling.v2_generation_starts LIMIT 0",
        "SELECT id,result FROM storytelling.v2_results LIMIT 0",
        "SELECT id,stage_key,attempt FROM storytelling.v2_events LIMIT 0",
    ]:
        db.execute(query)


def main():
    try:
        with database(application_name="co3219-readiness") as db:
            check_ready(db)
    except (psycopg.Error,ApiError):
        print("Runtime database readiness unavailable.",file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
