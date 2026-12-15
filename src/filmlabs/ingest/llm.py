# The drafting step's model client (plan 8.2 step 2; open question 2,
# decided in Phase 3): any OpenAI-compatible chat endpoint, configured
# by environment variables. One call per submission; a few thousand
# tokens each, so a small cheap model is enough — the model drafts, it
# never decides correctness (plan 8.2).

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

ENV_BASE_URL = "FILMLABS_LLM_BASE_URL"
ENV_MODEL = "FILMLABS_LLM_MODEL"
ENV_API_KEY = "FILMLABS_LLM_API_KEY"

DEFAULT_MODEL = "gpt-4o-mini"


class LLMConfigError(RuntimeError):
    pass


def config_from_env(env: dict[str, str] | None = None) -> tuple[str, str, str]:
    """(base_url, model, api_key); raises LLMConfigError when unset."""
    source = os.environ if env is None else env
    base_url = source.get(ENV_BASE_URL)
    model = source.get(ENV_MODEL, DEFAULT_MODEL)
    api_key = source.get(ENV_API_KEY)
    missing = [
        name for name, value in ((ENV_BASE_URL, base_url), (ENV_API_KEY, api_key)) if not value
    ]
    if missing:
        raise LLMConfigError("drafting needs " + ", ".join(missing) + " (plan 8.2 step 2)")
    assert base_url is not None and api_key is not None
    return base_url, model, api_key


def complete(base_url: str, model: str, api_key: str, system: str, user: str) -> str:
    """One chat completion; returns the assistant message text."""
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
    ).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Default "Python-urllib" gets blocked by Cloudflare (error 1010).
            "User-Agent": "filmlabs-ingest/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        # The body says why (bad key, no access to the model, wrong path).
        # Status and a body snippet only; never the request headers.
        detail = exc.read(300).decode("utf-8", "replace").strip()
        raise LLMConfigError(f"model endpoint returned HTTP {exc.code}: {detail}") from exc
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices:
        raise LLMConfigError("model returned no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise LLMConfigError("model returned no message content")
    return content
