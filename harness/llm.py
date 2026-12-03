"""OpenAI-compatible Chat Completions HTTP client."""

import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional


class LLMError(Exception):
    """Raised when an LLM API call fails due to network, HTTP, or payload errors."""


def call_llm(
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    """
    Send a POST request to `<base_url>/chat/completions` and return parsed JSON.

    Retries HTTP 429 responses up to 2 times with short waits (total wait <= 3 seconds).
    """
    url = base_url.rstrip("/") + "/chat/completions"
    body: Dict[str, Any] = {
        "model": model,
        "messages": messages,
    }
    if tools:
        body["tools"] = tools

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        # Custom User-Agent prevents 403/1010 blocks from some provider CDNs.
        "User-Agent": "my-coding-harness/1.0",
    }

    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    retry_delays = (1.0, 2.0)  # Total wait = 3.0s (well within 5s contract limit)

    for attempt in range(len(retry_delays) + 1):
        request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise LLMError(f"Invalid JSON response from the model: {exc}") from exc
                if not isinstance(data, dict) or not data.get("choices"):
                    raise LLMError("Unexpected response format from the model (missing 'choices').")
                return data
        except urllib.error.HTTPError as error:
            err_body = error.read().decode("utf-8", errors="replace")
            if error.code == 429 and attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise LLMError(f"API error {error.code}: {err_body}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            detail = getattr(error, "reason", None) or str(error)
            raise LLMError(f"Could not reach the server: {detail}") from error

    raise LLMError("API error 429: rate limit exceeded after retries.")
