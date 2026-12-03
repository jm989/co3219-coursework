"""Start a storytelling worker from the command line."""

import argparse
import json
import logging
import signal
from functools import partial
from os import environ
from urllib.error import HTTPError

from worker.continuity import propose
from worker.ollama import Ollama, OllamaError
from worker.polling import run_worker
from worker.task_api import TaskApi


def required_env(name: str) -> str:
    value = environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} before starting the worker")
    return value


def generation_timed_out(_signum, _frame):
    raise OllamaError("Ollama exceeded the generation deadline")


def generate_with_deadline(ollama: Ollama, prompt: str) -> str:
    previous_handler = signal.signal(signal.SIGALRM, generation_timed_out)
    try:
        # The worker runs in the main thread on macOS and Linux. This timer
        # bounds the whole call, including DNS, headers and the response body.
        signal.setitimer(signal.ITIMER_REAL, ollama.timeout)
        return ollama.generate(prompt)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a CO3219 storytelling worker.")
    parser.add_argument("--check-ollama", action="store_true",
                        help="generate one sample proposal without connecting to the Story API")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logger = logging.getLogger("worker")

    try:
        try:
            timeout = float(environ.get("OLLAMA_TIMEOUT", "120"))
        except ValueError as error:
            raise ValueError("OLLAMA_TIMEOUT must be a number of seconds") from error
        ollama = Ollama(required_env("OLLAMA_BASE_URL"), required_env("OLLAMA_MODEL"), timeout)
        generate = partial(generate_with_deadline, ollama)
        if args.check_ollama:
            story = "Mina waited outside the locked archive. Ivo held its only key."
            print(json.dumps(propose(story, generate), indent=2, ensure_ascii=False))
        else:
            workflow = environ.get("WORKFLOW", "v1")
            if workflow == "v1":
                api = TaskApi(required_env("STORY_API_URL"), required_env("WORKER_ID"))
                run_worker(api, generate)
            elif workflow == "three-role-v2":
                from worker.v2 import V2State, V2TaskApi, run_worker as run_v2_worker

                capabilities = [value.strip() for value in
                                required_env("WORKER_CAPABILITIES").split(",")]
                worker_id = required_env("WORKER_ID")
                api = V2TaskApi(required_env("STORY_API_URL"), worker_id, capabilities)
                with V2State(required_env("WORKER_STATE_DIR"), worker_id, capabilities) as state:
                    run_v2_worker(api, state, generate)
            else:
                raise ValueError("WORKFLOW must be v1 or three-role-v2")
    except KeyboardInterrupt:
        return 130
    except HTTPError as error:
        error.close()
        logger.error("Story API returned HTTP %s", error.code)
        return 1
    except (OllamaError, OSError, ValueError, KeyError) as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
