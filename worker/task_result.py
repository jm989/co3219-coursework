import json
from collections.abc import Callable
from uuid import uuid4

from worker.continuity import Role, propose, review


def build_task_result(
    task: dict, worker_id: str, generate: Callable[[str], str], *, role: Role = "continuity"
) -> dict:
    context = task["story_context"]
    story = context["text"]
    if context["facts"]:
        story += "\nEstablished facts:\n" + "\n".join(context["facts"])

    def generate_for_task(prompt: str) -> str:
        instructions = json.dumps(task["instructions"], ensure_ascii=False)
        return generate(f"{prompt}\nCoordinator instructions: {instructions}")

    if task["type"] == "propose":
        proposal = propose(story, generate_for_task, role=role)
        result = {"type": "proposal", "text": proposal["continuation"]}
    elif task["type"] == "review":
        proposal = task["proposal"]
        feedback = review(story, proposal["text"], generate_for_task, role=role)
        result = {
            "type": "review",
            "proposal_id": proposal["proposal_id"],
            "decision": "approve" if feedback["verdict"] == "accept" else "reject",
            "reason": feedback["rationale"],
        }
    else:
        raise ValueError(f"Unsupported task type: {task['type']}")

    return {
        "worker_id": worker_id,
        "lease_id": task["lease_id"],
        "submission_id": str(uuid4()),
        "base_version": task["base_version"],
        "result": result,
    }
