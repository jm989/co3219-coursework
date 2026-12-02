import json
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def _post_request(url: str, payload: dict) -> Request:
    return Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )


class TaskApi:
    def __init__(self, base_url: str, worker_id: str, timeout: float = 5):
        self.base_url = base_url.rstrip("/")
        self.claim_url = f"{self.base_url}/v1/tasks/claim"
        self.worker_id = worker_id
        self.timeout = timeout

    def claim(self) -> dict | None:
        request = _post_request(self.claim_url, {
            "worker_id": self.worker_id,
            "capabilities": ["propose", "review"],
        })
        with urlopen(request, timeout=self.timeout) as response:
            if response.status == 204:
                return None
            if response.status != 200:
                raise ValueError(f"Unexpected claim status: {response.status}")
            task = json.load(response)
            if not isinstance(task, dict):
                raise ValueError("The claim response must be a JSON object")
            return task

    def submit(self, task_id: str, payload: dict) -> dict:
        encoded_task_id = quote(task_id, safe="")
        url = f"{self.base_url}/v1/tasks/{encoded_task_id}/result"
        submission_id = payload["submission_id"]
        request = _post_request(url, payload)

        for attempt in range(1, 4):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    if response.status != 200:
                        raise ValueError(f"Unexpected result status: {response.status}")
                    acknowledgement = json.load(response)
            except HTTPError as error:
                if not 500 <= error.code < 600 or attempt == 3:
                    raise
                error.close()
            except (TimeoutError, ConnectionError, URLError):
                if attempt == 3:
                    raise
            else:
                if (
                    not isinstance(acknowledgement, dict)
                    or acknowledgement.get("status") != "recorded"
                    or acknowledgement.get("task_id") != task_id
                    or acknowledgement.get("submission_id") != submission_id
                ):
                    raise ValueError("Result acknowledgement did not match the submission")
                return acknowledgement

            sleep(0.25 * 2 ** (attempt - 1))
