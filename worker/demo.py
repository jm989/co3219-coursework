"""Run a proposal and review with deterministic model responses."""

import json

from worker.continuity import propose, review


STORY = "Mina waited outside the locked archive. Ivo held its only key."
CONTINUATION = "Ivo turned the key, and Mina stepped into the archive."


def main() -> None:
    proposal = propose(STORY, lambda _: json.dumps({
        "continuation": CONTINUATION,
        "rationale": "Ivo uses the only key to open the locked archive.",
    }))
    assessment = review(STORY, proposal["continuation"], lambda _: json.dumps({
        "verdict": "accept",
        "rationale": "Ivo has the key and opens the archive before Mina enters.",
    }))
    print(json.dumps({"proposal": proposal, "review": assessment}, indent=2))


if __name__ == "__main__":
    main()
