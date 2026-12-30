"""Unified LLM provider layer: presets, fallback chain, usage caps.

Every provider speaks the OpenAI-compatible chat-completions API
(Groq, Gemini's OpenAI endpoint, OpenRouter, Cerebras, Mistral, or a
custom base URL). The chain is ordered by dashboard priority; on
error, rate limit, or daily-cap exhaustion the next provider is
tried, and the deterministic fallback remains the last line. The
legacy env-configured provider is used only when no dashboard
provider is configured, so existing deployments keep working.
"""
import http.client
import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import CursorResult, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import secrets as secret_box
from app.core.config import settings
from app.models import AgentProvider, AgentProviderUsage

logger = logging.getLogger("app.agent.providers")

MAX_PROVIDER_RESPONSE_BYTES = 1_000_000


@dataclass
class ProviderConfig:
    id: int | None  # None for the env fallback provider
    name: str
    base_url: str
    model: str
    api_key: str
    daily_cap: int
    priority: int = 100


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: urllib would resend the Authorization header
    to the redirect target, leaking the provider API key cross-host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request: urllib.request.Request, timeout: float):
    opener = urllib.request.build_opener(_NoRedirectHandler)
    return opener.open(request, timeout=timeout)


def load_chain(db: Session) -> list[ProviderConfig]:
    any_rows = db.query(AgentProvider.id).first() is not None
    rows = (db.query(AgentProvider)
            .filter(AgentProvider.enabled.is_(True))
            .order_by(AgentProvider.priority.asc(), AgentProvider.id.asc()).all())
    chain: list[ProviderConfig] = []
    for row in rows:
        if not row.api_key_encrypted:
            continue
        try:
            api_key = secret_box.decrypt_secret(row.api_key_encrypted)
        except (secret_box.SecretDecryptError, secret_box.SecretsNotConfigured):
            logger.warning("agent provider %s key undecryptable; skipping", row.id)
            continue
        chain.append(ProviderConfig(
            id=row.id, name=row.name, base_url=row.base_url, model=row.model,
            api_key=api_key, daily_cap=row.daily_cap, priority=row.priority))
    if chain:
        return chain
    if any_rows:
        # Dashboard providers exist but are disabled/unusable: the owner
        # turned them off, so env must not silently take over.
        return []
    if settings.agent_llm_enabled and settings.agent_llm_api_key and settings.agent_llm_model:
        return [ProviderConfig(
            id=None, name="env", base_url=settings.agent_llm_base_url,
            model=settings.agent_llm_model, api_key=settings.agent_llm_api_key,
            daily_cap=settings.agent_llm_daily_call_cap)]
    return []


def reserve_provider_call(db: Session, provider_id: int, daily_cap: int) -> bool:
    """Atomically reserve one call against a provider's daily cap."""
    day = datetime.now(UTC).date().isoformat()
    if db.get(AgentProviderUsage, (provider_id, day)) is None:
        try:
            db.add(AgentProviderUsage(provider_id=provider_id, day=day, calls=0))
            db.commit()
        except IntegrityError:
            db.rollback()
    result = cast("CursorResult", db.execute(
        update(AgentProviderUsage)
        .where(AgentProviderUsage.provider_id == provider_id,
               AgentProviderUsage.day == day,
               AgentProviderUsage.calls < daily_cap)
        .values(calls=AgentProviderUsage.calls + 1)))
    db.commit()
    return result.rowcount == 1


def record_provider_tokens(db: Session, provider_id: int, tokens: int) -> None:
    if tokens <= 0:
        return
    day = datetime.now(UTC).date().isoformat()
    db.execute(
        update(AgentProviderUsage)
        .where(AgentProviderUsage.provider_id == provider_id,
               AgentProviderUsage.day == day)
        .values(total_tokens=AgentProviderUsage.total_tokens + tokens))
    db.commit()


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def _clean_tool_calls(raw) -> list[dict] | None:
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    calls = []
    for call in raw:
        if not isinstance(call, dict):
            continue
        function = call.get("function")
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            continue
        arguments = function.get("arguments")
        if isinstance(arguments, dict):
            arguments = json.dumps(arguments)
        elif not isinstance(arguments, str):
            arguments = "{}"
        calls.append({"id": str(call.get("id") or "tool"), "type": "function",
                      "function": {"name": function["name"], "arguments": arguments}})
    return calls


def _assert_provider_host(provider: ProviderConfig) -> None:
    """Resolve + validate the provider host right before connecting
    (DNS-rebinding guard; loopback stays allowed for local models)."""
    from urllib.parse import urlparse

    from app.core.netguard import assert_public_host
    host = urlparse(provider.base_url).hostname or ""
    assert_public_host(
        host, allow_loopback=True,
        allow_internal=settings.agent_allow_internal_provider_hosts)


def chat_completion(provider: ProviderConfig, messages: list[dict],
                    tools: list[dict] | None = None, timeout: float = 10,
                    temperature: float = 0.4, max_tokens: int = 600) -> dict | None:
    """One chat call; normalized assistant message dict or None."""
    payload: dict = {"model": provider.model, "messages": messages,
                     "temperature": temperature, "max_tokens": max_tokens}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    _assert_provider_host(provider)
    request = urllib.request.Request(
        provider.base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {provider.api_key}"},
        method="POST")
    try:
        with _open(request, timeout) as response:
            raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
            logger.warning("provider %s response too large; falling back", provider.name)
            return None
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return None
        message = choices[0].get("message")
        if not isinstance(message, dict):
            return None
        message = {**message, "content": _content_text(message.get("content"))}
        tool_calls = _clean_tool_calls(message.get("tool_calls"))
        if tool_calls is None:
            return None
        if tool_calls:
            message["tool_calls"] = tool_calls
        else:
            message.pop("tool_calls", None)
        usage = data.get("usage")
        if isinstance(usage, dict):
            message = {**message, "_usage": {
                k: usage.get(k) for k in
                ("prompt_tokens", "completion_tokens", "total_tokens")}}
        return message
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException,
            KeyError, IndexError, TypeError, ValueError):
        return None


def test_connection(provider: ProviderConfig, timeout: float = 8) -> dict:
    """GET /models with the stored key; never echoes the key or body."""
    from app.core.netguard import BlockedHostError
    try:
        _assert_provider_host(provider)
    except BlockedHostError:
        return {"ok": False,
                "detail": "Provider host resolves to a non-public address."}
    request = urllib.request.Request(
        provider.base_url.rstrip("/") + "/models",
        headers={"Authorization": f"Bearer {provider.api_key}"}, method="GET")
    try:
        with _open(request, timeout) as response:
            status = response.status
            raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        if status != 200:
            return {"ok": False, "detail": f"Provider returned HTTP {status}"}
        data = json.loads(raw.decode("utf-8"))
        models = data.get("data") if isinstance(data, dict) else None
        ids = [m.get("id") for m in models if isinstance(m, dict)] \
            if isinstance(models, list) else []
        if provider.model and ids and provider.model not in ids:
            return {"ok": True,
                    "detail": f"Connected. Note: model '{provider.model}' "
                              "was not in the provider model list."}
        return {"ok": True, "detail": "Connected successfully."}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "detail": f"Provider returned HTTP {exc.code}"}
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException,
            ValueError):
        return {"ok": False, "detail": "Could not reach the provider."}
