"""Optional local-LLM client for the opinion layer.

Talks to the optional ``llm`` Compose profile (Ollama) over an internal HTTP
endpoint. It returns a plain ``prompt -> text`` callable that
``synthesize_opinion`` already accepts. It is opt-in: nothing calls it unless the
operator enables it, and it is never used by the collector's MCP route by
default, so private holdings are not sent to a model implicitly.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

DEFAULT_LLM_URL = "http://llm:11434"
DEFAULT_LLM_MODEL = "llama3.2:3b"
ALLOWED_HOSTS = {"llm", "127.0.0.1", "localhost"}
MAX_RESPONSE_BYTES = 1_000_000
REQUEST_TIMEOUT_SECONDS = 60


def validate_base_url(url: str) -> str:
    parsed = urlsplit(str(url))
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("LLM base URL must be an internal HTTP endpoint")
    return str(url).rstrip("/")


def _post_json(url: str, payload: dict, timeout: int) -> dict | None:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("LLM response exceeded the size limit")
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, dict) else None


def ollama_llm(
    model: str = DEFAULT_LLM_MODEL,
    base_url: str = DEFAULT_LLM_URL,
    timeout: int = REQUEST_TIMEOUT_SECONDS,
    post=_post_json,
):
    """Return a ``callable(prompt) -> str`` backed by Ollama's /api/generate."""
    base = validate_base_url(base_url)
    if not model or not str(model).strip():
        raise ValueError("model is required")

    def call(prompt: str) -> str:
        if not prompt or not str(prompt).strip():
            raise ValueError("prompt is required")
        response = post(
            base + "/api/generate",
            {"model": model, "prompt": prompt, "stream": False},
            timeout,
        )
        text = (response or {}).get("response")
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("LLM returned no text")
        return text

    return call


def build_llm_from_env(env=None, post=_post_json):
    """Return a configured LLM callable, or ``None`` when it is not enabled."""
    environment = env if env is not None else os.environ
    url = environment.get("OBSERVATORY_LLM_URL")
    if not url:
        return None
    model = environment.get("OBSERVATORY_LLM_MODEL") or DEFAULT_LLM_MODEL
    return ollama_llm(model=model, base_url=url, post=post)
