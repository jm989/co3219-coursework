"""Run one synthetic round through a running API/coordinator, without Ollama."""
import argparse
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from uuid import uuid4

from worker.task_api import TaskApi
from worker.task_result import build_task_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api",default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.api.rstrip("/")
    root = Path(__file__).resolve().parents[1] / "docs/contracts"
    seed = json.loads((root / "story-round-examples.json").read_text())["examples"]["create_story"]["request"]
    examples = json.loads((root / "worker-api-examples.json").read_text())["examples"]
    passage = examples["proposal_result"]["result"]["text"]

    def request(path,body=None,**headers):
        data = None if body is None else json.dumps(body).encode()
        req = Request(base+path,data=data,headers={"Content-Type":"application/json",**headers})
        with urlopen(req,timeout=5) as response:
            return json.load(response)

    story = request("/api/stories",seed)
    sid = story["id"]
    receipt = request(f"/api/stories/{sid}/rounds",{"prompt":"Recover the research drive."},
                      **{"Idempotency-Key":str(uuid4())})
    rid = receipt["id"]
    deadline = time.monotonic()+60
    def wait(check):
        while time.monotonic()<deadline:
            value=check()
            if value:
                return value
            time.sleep(0.1)
        raise TimeoutError("Round did not advance; check API, coordinator and queued work.")

    # Intended for an isolated local API/queue; these are distinct stable identities.
    writer=TaskApi(base,f"fixture-writer-{uuid4()}")
    reviewer=TaskApi(base,f"fixture-reviewer-{uuid4()}")
    proposal=wait(writer.claim)
    if proposal["round_id"] != rid or proposal["type"] != "propose":
        raise RuntimeError("Fixture API contains other queued work; use a separate local test database.")
    writer.submit(proposal["task_id"],build_task_result(proposal,writer.worker_id,
                  lambda prompt:json.dumps({"continuation":passage,"rationale":"Advances the goal."})))
    review=wait(reviewer.claim)
    if review["round_id"] != rid or review["type"] != "review":
        raise RuntimeError("Unexpected task in isolated fixture round")
    reviewer.submit(review["task_id"],build_task_result(review,reviewer.worker_id,
                    lambda prompt:json.dumps({"verdict":"accept","rationale":examples["review_result"]["result"]["reason"]})))
    def completed():
        result=request(f"/api/stories/{sid}/rounds/{rid}")
        if result["status"] in ("failed","stale","rejected"):
            raise RuntimeError(f"Fixture round ended with {result['status']}")
        return result if result["status"] == "completed" else None
    result=wait(completed)
    current=request(f"/api/stories/{sid}")
    if (current["version"] != 1 or current["content"] != seed["content"]+"\n\n"+passage
            or current["facts"] != seed["facts"]):
        raise RuntimeError("Saved story differs from expected fixture outcome")
    print(json.dumps({"story_id":sid,"round_id":rid,"status":result["status"],
                      "version":current["version"],"events":result["events"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
