"""OpenAI-compatible chat-completions transport for LLM/codegen calls.

Provider selection (env-driven, in priority order):

1. Our own gateway — CLAWD_GATEWAY_URL (default https://gateway.clawdcompute.us).
   Key: GATEWAY_API_KEY, falling back to OPENROUTER_API_KEY when the gateway
   key is unset (the gateway is OpenRouter-backed, so the same key works).
2. OpenRouter direct — https://openrouter.ai/api/v1, OPENROUTER_API_KEY.
   Tried when the gateway attempt fails (HTTP/URL error) and an OpenRouter
   key is configured.

Model ids: CLAWD_CODEGEN_MODEL names a *gateway* catalog id by default
("claude-opus-5-5"). When calling OpenRouter directly, ids are translated
through OPENROUTER_MODEL_MAP (single place; gateway-only ids have no direct
OpenRouter equivalent, so the map points them at the closest OpenRouter id).
Ids that already contain "/" pass through unchanged; unmapped bare ids are
sent as-is.

No Anthropic API is used anywhere. Keys are read from the environment at
call time and are never logged or returned.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

GATEWAY_DEFAULT_URL = "https://gateway.clawdcompute.us"
OPENROUTER_URL = "https://openrouter.ai/api/v1"

# Gateway catalog id -> OpenRouter id. claude-opus-5-5 exists only in the
# gateway catalog; its closest OpenRouter equivalent is anthropic/claude-opus-4.5.
OPENROUTER_MODEL_MAP = {
    "claude-opus-5-5": "anthropic/claude-opus-4.5",
}


class LLMError(Exception):
    """A provider answered, but badly (or was unreachable and no fallback remained)."""


class NoKeyConfigured(LLMError):
    """Neither GATEWAY_API_KEY nor OPENROUTER_API_KEY is set."""


@dataclass
class Provider:
    name: str  # "gateway" | "openrouter"
    base_url: str  # without trailing slash, WITHOUT /v1 suffix handling done in endpoint()
    api_key: str

    def endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        return base + "/chat/completions" if base.endswith("/v1") else base + "/v1/chat/completions"

    def model_id(self, model: str) -> str:
        if self.name == "openrouter":
            return OPENROUTER_MODEL_MAP.get(model, model)
        return model


def select_providers(env: dict | None = None) -> list[Provider]:
    """Ordered provider list for the current environment. Empty when no key is set."""
    e = (env if env is not None else os.environ).get
    gateway_key = (e("GATEWAY_API_KEY") or "").strip()
    openrouter_key = (e("OPENROUTER_API_KEY") or "").strip()
    gateway_url = (e("CLAWD_GATEWAY_URL") or GATEWAY_DEFAULT_URL).strip() or GATEWAY_DEFAULT_URL
    out: list[Provider] = []
    gw_key = gateway_key or openrouter_key
    if gw_key:
        out.append(Provider("gateway", gateway_url, gw_key))
    if openrouter_key:
        out.append(Provider("openrouter", OPENROUTER_URL, openrouter_key))
    return out


def _post(provider: Provider, payload: dict, timeout: float, opener) -> dict:
    req = urllib.request.Request(
        provider.endpoint(), method="POST",
        headers={"Authorization": f"Bearer {provider.api_key}", "Content-Type": "application/json"},
        data=json.dumps(payload).encode(),
    )
    with opener(req, timeout=timeout) as r:
        return json.load(r)


def _content(msg: dict) -> str:
    content = msg["choices"][0]["message"]["content"]
    if isinstance(content, list):  # some providers return content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def chat_completion(messages: list[dict], model: str, *, max_tokens: int = 16000,
                    timeout: float = 300, env: dict | None = None, opener=None) -> str:
    """One chat completion; returns the assistant text.

    Tries providers in select_providers() order, falling through on
    transport/HTTP errors. Raises NoKeyConfigured when no key is set and
    LLMError when every configured provider failed.
    """
    providers = select_providers(env)
    if not providers:
        raise NoKeyConfigured(
            "no LLM key configured: set GATEWAY_API_KEY (our gateway) or OPENROUTER_API_KEY; "
            "Anthropic is no longer used")
    opener = opener or urllib.request.urlopen
    errors: list[str] = []
    for p in providers:
        payload = {"model": p.model_id(model), "max_tokens": max_tokens, "messages": messages}
        try:
            return _content(_post(p, payload, timeout, opener))
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError, KeyError, IndexError) as exc:
            code = getattr(exc, "code", None)
            errors.append(f"{p.name}: HTTP {code}" if code else f"{p.name}: {type(exc).__name__}")
    raise LLMError("all LLM providers failed (" + "; ".join(errors) + ")")
