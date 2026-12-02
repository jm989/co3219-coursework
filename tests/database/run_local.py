"""Test migrations against disposable PostgreSQL, without Docker or cluster access."""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get("POSTGRES_BIN", "/opt/homebrew/opt/postgresql@17/bin"))


def run(name, *args, **kwargs):
    return subprocess.run([str(BIN / name), *args], check=True, **kwargs)


with tempfile.TemporaryDirectory(prefix="co3219-pg-", dir="/tmp") as temp:
    data = Path(temp) / "data"
    sock = Path(temp) / "socket"
    sock.mkdir(mode=0o700)
    run("initdb", "-D", str(data), "-A", "trust", "--no-locale", "-E", "UTF8",
        stdout=subprocess.DEVNULL)
    # Authenticate the actual runtime login with SCRAM, even on a Unix socket.
    # Admin trust is confined to this temporary private socket directory.
    (data / "pg_hba.conf").write_text(
        "local all story_app scram-sha-256\nlocal all all trust\n"
    )
    # Unix socket only, with a private directory; no TCP listener or login service.
    run("pg_ctl", "-D", str(data), "-l", str(Path(temp) / "server.log"),
        "-o", f"-F -k {sock} -h '' -p 55439", "-w", "start",
        stdout=subprocess.DEVNULL)
    try:
        env = dict(os.environ, PGHOST=str(sock), PGPORT="55439",
                   PGUSER=os.environ.get("USER", "jayden"), PGDATABASE="postgres")
        # Exclude inherited auth settings; this isolated local cluster uses trust.
        env.pop("PGPASSWORD", None)
        def sql(*args, **kwargs):
            return run("psql", "-X", "-v", "ON_ERROR_STOP=1", *args, env=env, **kwargs)
        sql("-c", "CREATE TABLE public.persistence_check (note text); "
            "INSERT INTO public.persistence_check VALUES ('preexisting');",
            stdout=subprocess.DEVNULL)
        migrations = sorted((ROOT / "migrations").glob("[0-9]*.sql"))
        for _ in range(2):
            for migration in migrations:
                sql("-f", str(migration), stdout=subprocess.DEVNULL)
        sql("-f", str(ROOT / "tests/database/schema.sql"), stdout=subprocess.DEVNULL)
        result = sql("-At", "-c", "SELECT count(*) FROM storytelling.schema_migrations;",
                     capture_output=True, text=True)
        assert result.stdout.strip() == str(len(migrations)), "Migration replay created extra records"
        result = sql("-At", "-c", "SELECT count(*) FROM storytelling.stories;",
                     capture_output=True, text=True)
        assert result.stdout.strip() == "0", "Test transaction failed to roll back"
        print("PASS: migration applies/replays, active-round and lease constraints,")
        print("      version-checked update rejects stale writer, test data rolls back.")

        # Replaying bootstrap never resets credentials or existing data.
        bootstrap = ROOT / "scripts/bootstrap_runtime_role.sql"
        sql("-f", str(bootstrap), stdout=subprocess.DEVNULL)
        password = secrets.token_hex(24)
        sql(input=f"ALTER ROLE story_app PASSWORD '{password}';\n",
            text=True, stdout=subprocess.DEVNULL)
        sql("-f", str(bootstrap), stdout=subprocess.DEVNULL)
        app_env = dict(env, PGUSER="story_app", PGPASSWORD=password)

        def app(statement, *, expected_error=False):
            # No passwords in argv; pg_hba requires SCRAM for this login.
            result = subprocess.run(
                [str(BIN / "psql"), "-X", "-v", "ON_ERROR_STOP=1",
                 "-v", "VERBOSITY=sqlstate", "-At"],
                input=statement, text=True, capture_output=True, env=app_env)
            if expected_error:
                assert result.returncode != 0 and "42501" in result.stderr, result.stderr
            else:
                assert result.returncode == 0, result.stderr
            return result.stdout.strip()

        assert app("SELECT current_user;") == "story_app"
        bad_env = dict(app_env, PGPASSWORD=secrets.token_hex(24))
        denied = subprocess.run([str(BIN / "psql"), "-X", "-w", "-c", "SELECT 1;"],
                                env=bad_env, capture_output=True, text=True)
        assert denied.returncode != 0 and "password authentication failed" in denied.stderr

        sid = "10000000-0000-0000-0000-000000000001"
        rid = "10000000-0000-0000-0000-000000000002"
        tid = "10000000-0000-0000-0000-000000000003"
        sub = "10000000-0000-0000-0000-000000000004"
        prop = "10000000-0000-0000-0000-000000000005"
        app(f"""BEGIN;
            INSERT INTO storytelling.stories(id,title) VALUES ('{sid}','Role test');
            INSERT INTO storytelling.story_versions(story_id,version,content,facts)
                VALUES ('{sid}',0,'','[]');
            INSERT INTO storytelling.rounds(id,story_id,base_version,request)
                VALUES ('{rid}','{sid}',0,'Continue');
            INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions)
                VALUES ('{tid}','{rid}','propose',0,'{{}}','Next');
            INSERT INTO storytelling.task_leases(id,task_id,worker_id,expires_at)
                VALUES ('{sub}','{tid}','test-worker',clock_timestamp()+interval '300 seconds');
            UPDATE storytelling.tasks SET status='completed' WHERE id='{tid}';
            INSERT INTO storytelling.submissions
                (id,task_id,worker_id,lease_id,base_version,request_body,acknowledgement)
                VALUES ('{sub}','{tid}','test-worker','{sub}',0,'{{}}','{{}}');
            INSERT INTO storytelling.proposals(id,task_id,round_id,submission_id,text)
                VALUES ('{prop}','{tid}','{rid}','{sub}','Accepted passage');
            INSERT INTO storytelling.tasks
                (id,round_id,type,base_version,context,instructions,proposal_id)
                VALUES ('10000000-0000-0000-0000-000000000006','{rid}',
                    'review',0,'{{}}','Review','{prop}');
            INSERT INTO storytelling.submissions
                (id,task_id,worker_id,lease_id,base_version,request_body,acknowledgement)
                VALUES ('10000000-0000-0000-0000-000000000007',
                    '10000000-0000-0000-0000-000000000006','reviewer',
                    '10000000-0000-0000-0000-000000000008',0,'{{}}','{{}}');
            INSERT INTO storytelling.reviews
                (id,task_id,round_id,submission_id,proposal_id,decision,reason)
                VALUES ('10000000-0000-0000-0000-000000000009',
                    '10000000-0000-0000-0000-000000000006','{rid}',
                    '10000000-0000-0000-0000-000000000007','{prop}','approve','Consistent');
            UPDATE storytelling.stories SET content='Accepted passage',version=1 WHERE id='{sid}';
            INSERT INTO storytelling.story_versions(story_id,version,content,facts,round_id)
                VALUES ('{sid}',1,'Accepted passage','[]','{rid}');
            INSERT INTO storytelling.round_events(id,round_id,kind,payload)
                VALUES ('{sub}','{rid}','round_committed','{{}}');
            UPDATE storytelling.rounds SET status='committed' WHERE id='{rid}';
            COMMIT;""")
        assert app(f"SELECT version FROM storytelling.stories WHERE id='{sid}';") == "1"
        # Includes durable DDL, data destruction and mutation of immutable audit.
        for forbidden in [
            "CREATE TABLE storytelling.forbidden(id integer);",
            "CREATE TABLE public.forbidden(id integer);",
            "CREATE SCHEMA forbidden;",
            "ALTER TABLE storytelling.stories ADD COLUMN forbidden integer;",
            "DELETE FROM storytelling.stories;",
            "TRUNCATE storytelling.stories CASCADE;",
            "UPDATE storytelling.story_versions SET content='tampered';",
            "DELETE FROM storytelling.story_versions;",
            "UPDATE storytelling.submissions SET acknowledgement='{}';",
            "UPDATE storytelling.proposals SET text='tampered';",
            "UPDATE storytelling.reviews SET reason='tampered';",
            "UPDATE storytelling.task_leases SET expires_at=now();",
            "DELETE FROM storytelling.task_leases;",
            "UPDATE storytelling.round_events SET kind='tampered';",
            "DELETE FROM storytelling.round_events;",
            "SELECT * FROM storytelling.schema_migrations;",
            "SELECT * FROM public.persistence_check;",
            "CREATE ROLE forbidden;",
        ]:
            app(forbidden, expected_error=True)
        # A failed history change must roll back the preceding story update.
        app(f"BEGIN; UPDATE storytelling.stories SET version=2 WHERE id='{sid}'; "
            "UPDATE storytelling.story_versions SET content='tampered'; COMMIT;",
            expected_error=True)
        assert app(f"SELECT version FROM storytelling.stories WHERE id='{sid}';") == "1"
        # New objects stay fail-closed; migration owners must grant intentionally.
        sql("-c", "CREATE TABLE storytelling.future_table(id integer);", stdout=subprocess.DEVNULL)
        app("SELECT * FROM storytelling.future_table;", expected_error=True)
        print("PASS: SCRAM runtime login, wrong-password rejection, allowed writes,")
        print("      denied DDL/history/audit changes, rollback and future-table isolation.")

        dump = Path(temp) / "database.dump"
        dump.touch(mode=0o600)
        run("pg_dump", "--format=custom", "--file", str(dump), env=env)
        run("createdb", "co3219_restore_test", env=env)
        restore_env = dict(env, PGDATABASE="co3219_restore_test")
        run("pg_restore", "--exit-on-error", "--single-transaction", "--no-owner",
            "--dbname=co3219_restore_test", str(dump), env=restore_env)
        # Compare actual table contents, not just a successful restore exit.
        query = """SELECT tablename FROM pg_tables WHERE schemaname IN
                   ('public','storytelling') ORDER BY schemaname,tablename;"""
        def admin_result(query, connection):
            return run("psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", query,
                       env=connection, text=True, capture_output=True).stdout.strip()
        assert admin_result(query, env) == admin_result(query, restore_env)
        for table in ["stories", "story_versions", "rounds", "tasks", "submissions",
                      "proposals", "reviews", "task_leases", "round_events", "schema_migrations", "future_table"]:
            query = (f"SELECT COALESCE(jsonb_agg(x ORDER BY x::text),'[]') FROM "
                     f"(SELECT to_jsonb(t) AS x FROM storytelling.{table} t) rows;")
            assert admin_result(query, env) == admin_result(query, restore_env), table
        assert admin_result("SELECT note FROM public.persistence_check;", restore_env) == "preexisting"
        previous_env = app_env
        app_env = dict(app_env, PGDATABASE="co3219_restore_test")
        assert app(f"SELECT version FROM storytelling.stories WHERE id='{sid}';") == "1"
        app("UPDATE storytelling.story_versions SET content='tampered';", expected_error=True)
        app_env = previous_env
        print("PASS: backup restored all table data, legacy persistence row and runtime grants")
        print("      into separate local database; no shared K3s resources accessed.")
    finally:
        run("pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop",
            stdout=subprocess.DEVNULL)
