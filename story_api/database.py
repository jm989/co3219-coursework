"""Runtime-only PostgreSQL transactions shared by API and coordinator."""
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from story_api.errors import ApiError


@contextmanager
def database(conninfo="", *, application_name="co3219-api"):
    with psycopg.connect(conninfo, connect_timeout=3, row_factory=dict_row,
                         application_name=application_name,
                         options="-c statement_timeout=5000 -c lock_timeout=3000") as db:
        if db.execute("SELECT current_user AS name").fetchone()["name"] != "story_app":
            raise ApiError(503, "database_unavailable", "Runtime database login is unavailable.")
        yield db
