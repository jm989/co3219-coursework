"""Test migrations against disposable PostgreSQL, without Docker or cluster access."""
import os
from pathlib import Path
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
        migration = ROOT / "migrations/001_initial.sql"
        sql("-f", str(migration), stdout=subprocess.DEVNULL)
        sql("-f", str(migration), stdout=subprocess.DEVNULL)
        sql("-f", str(ROOT / "tests/database/schema.sql"), stdout=subprocess.DEVNULL)
        result = sql("-At", "-c", "SELECT count(*) FROM storytelling.schema_migrations;",
                     capture_output=True, text=True)
        assert result.stdout.strip() == "1", "Migration replay created extra records"
        result = sql("-At", "-c", "SELECT count(*) FROM storytelling.stories;",
                     capture_output=True, text=True)
        assert result.stdout.strip() == "0", "Test transaction failed to roll back"
        print("PASS: migration applies/replays, active-round and lease constraints,")
        print("      version-checked update rejects stale writer, test data rolls back.")
    finally:
        run("pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop",
            stdout=subprocess.DEVNULL)
