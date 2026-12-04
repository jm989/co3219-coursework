"""Read-only reconciliation of interrupted evaluation checkpoints."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from story_api.evaluate import SEED, TERMINAL, utc, uuid, verify_database


def get(api, path):
    request = Request(api + path, headers={"Accept": "application/json"}, method="GET")
    with urlopen(request, timeout=5) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("response_too_large")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("response_not_object")
    return value


def reconcile(checkpoints, api, verify_db=False):
    runs = []
    for path in checkpoints:
        raw = Path(path).read_bytes()
        checkpoint = json.loads(raw)
        run = {"checkpoint": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
               "run_id": checkpoint.get("run_id"), "original_summary": checkpoint.get("summary"),
               "operator_declared_context": checkpoint.get("operator_declared_context"), "cases": []}
        workflow = (checkpoint.get("operator_declared_context") or {}).get("workflow", "v1")
        for case in checkpoint["cases"]:
            result = {"index": case.get("index"), "checkpoint_outcome": case.get("outcome"),
                      "story_id": case.get("story_id"), "round_id": case.get("round_id"),
                      "round_request_key": case.get("round_request_key"),
                      "write_outcome_unknown": case.get("write_outcome_unknown"),
                      "reconciliation": "unresolved"}
            try:
                if not result["story_id"] or not result["round_id"]:
                    result["reason"] = "missing_story_or_round_id; reconcile manually"
                else:
                    sid, rid = uuid(result["story_id"]), uuid(result["round_id"])
                    round_result = get(api, f"/api/stories/{sid}/rounds/{rid}")
                    if round_result.get("id") != rid or round_result.get("story_id") != sid:
                        raise ValueError("identity_mismatch")
                    status = round_result.get("status")
                    result.update(observed_at=utc(), status=status,
                                  reconciliation="in_progress" if status in ("queued", "running") else "unresolved")
                    if status in TERMINAL:
                        story = get(api, f"/api/stories/{sid}")
                        if story.get("id") != sid:
                            raise ValueError("identity_mismatch")
                        commits = sum(e.get("kind") == "round_committed" for e in round_result.get("events", []))
                        content = story.get("content")
                        correct = (story.get("facts") == SEED["facts"] and isinstance(content, str)
                                   and ((status == "completed" and story.get("version") == 1
                                         and round_result.get("version") == 1 and commits == 1
                                         and content.startswith(SEED["content"] + "\n\n")
                                         and len(content) > len(SEED["content"]) + 2)
                                        or (status != "completed" and story.get("version") == 0
                                            and commits == 0 and content == SEED["content"])))
                        result.update(reconciliation="terminal", version=story.get("version"), api_integrity="passed" if correct else "failed",
                                      commit_events=commits,
                                      story_content_sha256=hashlib.sha256(content.encode()).hexdigest() if isinstance(content, str) else None,
                                      database={"status": "not_requested"})
                        if verify_db and correct:
                            result["database"] = verify_database(story, round_result, workflow=workflow) if workflow == "three-role-v2" else verify_database(story, round_result)
                        elif verify_db:
                            result["database"] = {"status": "not_checked", "reason": "api_integrity_failed"}
            except Exception as error:
                result.update(reconciliation="unresolved", error_type=type(error).__name__)
            run["cases"].append(result)
        runs.append(run)
    return {"created_at": utc(), "mode": "read_only_reconciliation", "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--verify-db", action="store_true")
    parser.add_argument("checkpoints", nargs="+")
    args = parser.parse_args()
    parsed = urlsplit(args.api)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        parser.error("API must be an HTTP(S) origin without credentials")
    # Reserve before any network operation. Never replace the original checkpoint.
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as out:
        json.dump(reconcile(args.checkpoints, args.api.rstrip("/"), args.verify_db), out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
