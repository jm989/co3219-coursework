"""Real HTTP processes and disposable PostgreSQL; no shared infrastructure."""
from contextlib import contextmanager
import getpass
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get("POSTGRES_BIN", "/opt/homebrew/opt/postgresql@17/bin"))


@pytest.fixture(scope="session")
def postgres():
    with tempfile.TemporaryDirectory(prefix="co3219-http-", dir="/tmp") as tmp:
        data, sock = Path(tmp) / "data", Path(tmp) / "socket"
        sock.mkdir(mode=0o700)
        def pg(name, *args, **kwargs):
            return subprocess.run([str(BIN / name), *args], check=True,
                                  stdout=subprocess.DEVNULL, **kwargs)
        pg("initdb", "-D", str(data), "-A", "trust", "--no-locale", "-E", "UTF8")
        (data / "pg_hba.conf").write_text("local all story_app scram-sha-256\nlocal all all trust\n")
        pg("pg_ctl", "-D", str(data), "-l", str(Path(tmp) / "postgres.log"),
           "-o", f"-F -k {sock} -h '' -p 55439", "-w", "start")
        try:
            env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
            env.update(PGHOST=str(sock), PGPORT="55439", PGDATABASE="postgres", PGUSER=getpass.getuser())
            for migration in sorted((ROOT / "migrations").glob("[0-9]*.sql")):
                pg("psql", "-X", "-v", "ON_ERROR_STOP=1", "-f", str(migration), env=env)
            pg("psql", "-X", "-v", "ON_ERROR_STOP=1", "-f",
               str(ROOT / "scripts/bootstrap_runtime_role.sql"), env=env)
            password = secrets.token_hex(24)
            pg("psql", "-X", "-v", "ON_ERROR_STOP=1", env=env,
               input=f"ALTER ROLE story_app PASSWORD '{password}';", text=True)
            admin = dict(host=str(sock), port=55439, dbname="postgres", user=getpass.getuser())
            yield dict(env=env | {"PGUSER": "story_app", "PGPASSWORD": password}, admin=admin)
        finally:
            pg("pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop")


@pytest.fixture
def admin(postgres):
    with psycopg.connect(**postgres["admin"], autocommit=True) as db:
        yield db


@pytest.fixture
def servers(postgres):
    @contextmanager
    def start(**overrides):
        # Bind a fresh local port; no shared service or published model required.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = postgres["env"] | {"PYTHONPATH": str(ROOT)} | overrides
        with tempfile.TemporaryFile() as logs:
            proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "story_api.app:app",
                                     "--host", "127.0.0.1", "--port", str(port),
                                     "--no-access-log", "--log-level", "warning"],
                                    cwd=ROOT, env=env, stdout=logs, stderr=logs)
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15) as client:
                    for _ in range(100):
                        if proc.poll() is not None:
                            logs.seek(0)
                            raise AssertionError(logs.read().decode())
                        try:
                            if client.get("/health").status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        time.sleep(0.05)
                    else:
                        raise AssertionError("API did not start")
                    yield client
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                logs.seek(0)
                output = logs.read().decode()
                for private_value in [postgres["env"]["PGPASSWORD"], env.get("PGPASSWORD", "")]:
                    assert not private_value or private_value not in output, "API logged a credential"
    return start


@pytest.fixture
def client(servers):
    with servers() as http:
        yield http
