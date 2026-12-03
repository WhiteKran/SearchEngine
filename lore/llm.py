"""LLM backend helpers: OpenAI-compatible (.env) or local Ollama."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_backend_override: str | None = None


def set_llm_backend(backend: str | None) -> str:
    """Force openai, ollama, or clear override (None -> env/auto)."""
    global _backend_override
    if backend is None or backend == "auto":
        _backend_override = None
        return default_backend()
    name = backend.strip().lower()
    if name not in {"openai", "ollama"}:
        raise ValueError("Backend must be 'openai' or 'ollama'.")
    if name == "openai" and not (
        os.getenv("OPENAI_BASE_URL") or os.getenv("LORE_LLM_BASE_URL")
    ):
        raise ValueError("openai backend needs OPENAI_BASE_URL in .env")
    _backend_override = name
    return name


def default_backend() -> str:
    """Active backend: session override, LORE_BACKEND, else openai if configured."""
    if _backend_override in {"openai", "ollama"}:
        return _backend_override
    env = (os.getenv("LORE_BACKEND") or "").strip().lower()
    if env in {"openai", "ollama"}:
        return env
    if os.getenv("OPENAI_BASE_URL") or os.getenv("LORE_LLM_BASE_URL"):
        return "openai"
    return "ollama"


def default_model_name(backend: str | None = None) -> str | None:
    """Model for the chosen backend (OPENAI_MODEL vs LORE_MODEL/OLLAMA_MODEL)."""
    name = backend or default_backend()
    if name == "openai":
        return os.getenv("OPENAI_MODEL") or os.getenv("LORE_MODEL") or None
    return os.getenv("LORE_MODEL") or os.getenv("OLLAMA_MODEL") or None


def default_timeout_seconds(fallback: int = 300) -> int:
    raw = os.getenv("LORE_LLM_TIMEOUT") or os.getenv("OPENAI_TIMEOUT_SECONDS")
    if raw:
        try:
            return int(raw)
        except ValueError:
            pass
    return fallback


def llm_settings(backend: str | None = None) -> dict:
    """Resolve compose settings for openai or ollama."""
    name = backend or default_backend()
    temperature = float(os.getenv("OPENAI_TEMPERATURE", "0") or "0")
    max_tokens = int(os.getenv("OPENAI_MAX_TOKENS", "512") or "512")
    seed_raw = os.getenv("OPENAI_SEED")
    seed = int(seed_raw) if seed_raw not in (None, "") else None
    if name == "openai":
        base = (
            os.getenv("OPENAI_BASE_URL") or os.getenv("LORE_LLM_BASE_URL") or ""
        ).rstrip("/")
        if not base:
            raise ValueError("openai backend needs OPENAI_BASE_URL in .env")
        return {
            "backend": "openai",
            "base_url": base,
            "api_key": os.getenv("OPENAI_API_KEY") or os.getenv("LORE_LLM_API_KEY") or "",
            "temperature": temperature,
            "max_tokens": max_tokens,
            "seed": seed,
            "label": base,
        }
    ollama_host = (
        os.getenv("OLLAMA_HOST") or "http://127.0.0.1:11434"
    ).rstrip("/")
    return {
        "backend": "ollama",
        "base_url": ollama_host,
        "api_key": "",
        "temperature": temperature,
        "max_tokens": max_tokens,
        "seed": seed,
        "label": "ollama",
    }


def _post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    request = Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise ValueError(f"LLM HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise ValueError(f"LLM request failed: {exc.reason}") from exc


def chat_json(
    model: str,
    messages: list[dict],
    schema: dict,
    *,
    timeout: float = 300,
    max_tokens: int | None = None,
    backend: str | None = None,
) -> dict:
    """Chat completion that must return an object matching schema properties."""
    settings = llm_settings(backend)
    tokens = max_tokens if max_tokens is not None else settings["max_tokens"]
    if settings["backend"] == "openai":
        return _chat_openai(model, messages, schema, settings, timeout, tokens)
    return _chat_ollama(model, messages, schema, settings, timeout, tokens)


def _chat_openai(
    model: str,
    messages: list[dict],
    schema: dict,
    settings: dict,
    timeout: float,
    max_tokens: int,
) -> dict:
    headers = {}
    if settings["api_key"]:
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": settings["temperature"],
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "lore_answer",
                "strict": True,
                "schema": schema,
            },
        },
    }
    if settings["seed"] is not None:
        payload["seed"] = settings["seed"]
    url = f"{settings['base_url']}/chat/completions"
    try:
        envelope = _post_json(url, payload, headers, timeout)
    except ValueError:
        # Some gateways only support json_object, not json_schema.
        payload["response_format"] = {"type": "json_object"}
        envelope = _post_json(url, payload, headers, timeout)
    try:
        content = envelope["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("OpenAI-compatible response missing message content.") from exc
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return json.loads(content)


def _chat_ollama(
    model: str,
    messages: list[dict],
    schema: dict,
    settings: dict,
    timeout: float,
    max_tokens: int,
) -> dict:
    payload = {
        "model": model,
        "stream": False,
        "format": schema,
        "options": {
            "temperature": settings["temperature"],
            "num_predict": max_tokens,
        },
        "messages": messages,
    }
    if settings["seed"] is not None:
        payload["options"]["seed"] = settings["seed"]
    envelope = _post_json(f"{settings['base_url']}/api/chat", payload, {}, timeout)
    try:
        return json.loads(envelope["message"]["content"])
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Ollama response missing JSON message content.") from exc
