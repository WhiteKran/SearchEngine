"""OpenAI-compatible chat client with tool-calling support."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_BASE_URL = "https://api.openai.com/v1"


class LLMError(RuntimeError):
    """Raised when the chat API fails or returns an unusable payload."""


def chat_completion(
    messages,
    tools,
    model,
    base_url=None,
    api_key=None,
    temperature=0,
    timeout=600,
):
    """Call POST /chat/completions and return the assistant message dict.

    Works with OpenAI, Ollama's OpenAI-compatible endpoint, and similar servers.
    """
    base = (base_url or os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    key = api_key if api_key is not None else os.getenv("OPENAI_API_KEY", "")
    body = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": temperature,
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except TimeoutError as exc:
        raise LLMError(
            f"Chat API timed out after {timeout}s at {base}. "
            "Try a smaller model, higher --timeout, or --reader pypdf."
        ) from exc
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LLMError(f"Chat API HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise LLMError(
                f"Chat API timed out after {timeout}s at {base}. "
                "Try a smaller model, higher --timeout, or --reader pypdf."
            ) from exc
        raise LLMError(f"Chat API unreachable at {base}: {reason}") from exc
    try:
        message = payload["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"Unexpected chat response: {payload!r}") from exc
    return message


def parse_tool_calls(message):
    """Normalize tool_calls from an assistant message into [(id, name, args_dict)]."""
    calls = message.get("tool_calls") or []
    parsed = []
    for call in calls:
        function = call.get("function") or {}
        name = function.get("name")
        raw_args = function.get("arguments") or "{}"
        if isinstance(raw_args, dict):
            args = raw_args
        else:
            try:
                args = json.loads(raw_args) if raw_args else {}
            except json.JSONDecodeError as exc:
                raise LLMError(f"Invalid tool arguments for {name}: {raw_args!r}") from exc
        if not isinstance(args, dict):
            raise LLMError(f"Tool arguments must be an object for {name}")
        parsed.append((call.get("id") or name, name, args))
    return parsed
