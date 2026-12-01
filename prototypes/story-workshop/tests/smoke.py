"""Start four separate processes and exercise the HTTP demo with concurrent clients."""
import asyncio
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter

import httpx


def ports(count):
    sockets = [socket.socket() for _ in range(count)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


async def wait_for(client, path, condition):
    for _ in range(120):
        try:
            response = await client.get(path)
            if response.is_success and condition(response):
                return response
        except httpx.ConnectError:
            pass
        await asyncio.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {path}")


async def scenario(app_port, worker_ports):
    base = f"http://127.0.0.1:{app_port}"
    story_path = "/api/stories/demo"
    rounds_path = story_path + "/rounds"
    for port in worker_ports:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as worker:
            await wait_for(worker, "/health", lambda r: True)
    async with httpx.AsyncClient(base_url=base) as first, httpx.AsyncClient(base_url=base) as second:
        await wait_for(first, "/health", lambda r: True)
        assert "Committed story" in (await first.get("/")).text
        assert (await second.get(story_path)).json()["version"] == 1
        start = perf_counter()
        requests = await asyncio.gather(
            first.post(rounds_path, json={"prompt": "Explore the sealed door."}),
            second.post(rounds_path, json={"prompt": "Give the characters dialogue."}),
        )
        assert all(response.status_code == 202 for response in requests)
        assert len({response.json()["id"] for response in requests}) == 2
        result = await wait_for(
            second, rounds_path,
            lambda r: len(r.json()) == 2 and all(item["status"] == "completed" for item in r.json()),
        )
        elapsed = perf_counter() - start
        rounds = result.json()
        assert sorted(item["version"] for item in rounds) == [2, 3]
        for item in rounds:
            events = item["events"]
            assert {e["agent"] for e in events if e["phase"] == "propose"} == {
                "plot", "character", "continuity",
            }
            assert any(e["phase"] == "review" and not e["output"]["approved"]
                       for e in events if e["state"] == "completed")
            assert any(e["phase"] == "revise" and e["state"] == "completed" for e in events)
        one = (await first.get(story_path)).json()
        two = (await second.get(story_path)).json()
    async with httpx.AsyncClient(base_url=base) as newcomer:
        three = (await newcomer.get(story_path)).json()
    assert one == two == three and three["version"] == 3
    assert "opened without a key" not in three["content"]
    print(f"PASS: 4 services, 2 concurrent requests, 3 consistent clients, final v3, {elapsed:.3f}s")


def main():
    app_port, *worker_ports = ports(4)
    urls = {f"{role.upper()}_WORKER_URL": f"http://127.0.0.1:{port}"
            for role, port in zip(("plot", "character", "continuity"), worker_ports)}
    services = [("coordinator", app_port, {"BACKEND_MODE": "demo", **urls})]
    services.extend(("worker", port, {"AGENT_ROLE": role, "INFERENCE_MODE": "mock"})
                    for role, port in zip(("plot", "character", "continuity"), worker_ports))
    children = []
    with TemporaryFile(mode="w+") as logs:
        try:
            for service, port, additions in services:
                children.append(subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", f"storytelling.{service}:app",
                     "--host", "127.0.0.1", "--port", str(port)],
                    cwd=Path(__file__).resolve().parents[1],
                    env={**os.environ, **additions}, stdout=logs, stderr=logs,
                ))
            asyncio.run(scenario(app_port, worker_ports))
        except BaseException:
            logs.seek(0)
            print(logs.read(), file=sys.stderr)
            raise
        finally:
            for child in children:
                child.terminate()
            for child in children:
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    main()
