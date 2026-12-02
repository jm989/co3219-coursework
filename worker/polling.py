"""Claim tasks and submit continuity results through the Worker API."""

import logging
from collections.abc import Callable
from random import uniform
from time import sleep
from urllib.error import HTTPError

from worker.task_api import TaskApi
from worker.task_result import build_task_result


logger = logging.getLogger(__name__)


def process_next_task(api: TaskApi, generate: Callable[[str], str]) -> bool:
    """Return whether one task result was recorded."""
    task = api.claim()
    if task is None:
        return False

    task_id = task["task_id"]
    payload = build_task_result(task, api.worker_id, generate)
    try:
        api.submit(task_id, payload)
    except HTTPError as error:
        if error.code != 409:
            raise
        error.close()
        logger.warning("Discarded result for task %s after HTTP 409", task_id)
        return False

    logger.info("Recorded result for task %s", task_id)
    return True


def run_worker(api: TaskApi, generate: Callable[[str], str]) -> None:
    """Poll with a stable worker ID until stopped or a fatal error occurs."""
    while True:
        if not process_next_task(api, generate):
            sleep(2 + uniform(0, 0.25))
