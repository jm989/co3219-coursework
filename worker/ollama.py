"""Synchronous model generation for the continuity worker."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    """The worker could not obtain a completed model reply."""


class Ollama:
    def __init__(self, base_url: str, model: str, timeout: float = 120):
        if not 0 < timeout <= 180:
            raise ValueError("OLLAMA_TIMEOUT must be greater than 0 and at most 180 seconds")
        self.url = f"{base_url.rstrip('/')}/api/generate"
        self.model = model
        self.timeout = timeout

    def generate(self, prompt: str) -> str:
        # The tailnet server has rejected structured output. The continuity
        # prompts request JSON, and the handlers validate the returned text.
        request = Request(
            self.url,
            data=json.dumps({
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "options": {"num_predict": 420},
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = json.load(response)
        except HTTPError as error:
            error.close()
            raise OllamaError(f"Ollama returned HTTP {error.code}") from error
        except (OSError, HTTPException) as error:
            raise OllamaError(f"Ollama request failed: {error}") from error
        except ValueError as error:
            raise OllamaError("Ollama returned invalid JSON") from error

        if not isinstance(body, dict) or body.get("done") is not True:
            raise OllamaError("Ollama did not return a completed generation")
        if body.get("done_reason") == "length":
            raise OllamaError("Ollama generation reached the output token limit")
        text = body.get("response")
        if not isinstance(text, str) or not text.strip():
            raise OllamaError("Ollama returned no generated text")
        return text
