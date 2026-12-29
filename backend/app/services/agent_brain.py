"""Backwards-compatible facade plus optional LLM provider orchestration.

Persona, retrieval, and prompt/guardrail code live in focused modules.
Provider completion stays here so existing monkeypatch points
(``agent_brain._provider_reply`` / ``prepare_answer``) keep working.
"""
import http.client
import json
import logging
import time
import urllib.error
import urllib.request

from app.core.config import settings
from app.services.agent_persona import _chunk, load_persona, persona_chunks  # noqa: F401
from app.services.agent_prompt import (  # noqa: F401
    _western_digits,
    build_system_prompt,
    example_messages,
    sanitize_reply,
)
from app.services.agent_retrieval import (  # noqa: F401
    ARABIC_MARKS_RE,
    STOPWORDS,
    TOKEN_RE,
    _normalize,
    _tokens,
    all_chunks,
    cms_chunks,
    rank_chunks,
    retrieve,
)
from app.services.agent_text import is_forbidden
from app.services.agent_tools import TOOL_DEFINITIONS, ToolContext, execute_tool

logger = logging.getLogger("app.agent.llm")

# A chat completion is small; anything larger is a broken/hostile
# provider response and must fall back instead of being parsed whole.
MAX_PROVIDER_RESPONSE_BYTES = 1_000_000


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: urllib would resend the Authorization header
    to the redirect target, leaking the provider API key cross-host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _content_text(content) -> str:
    """Normalize provider content (str or OpenAI content-parts list)."""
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
    """Validated tool_calls, or None when the shape is malformed."""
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


def _provider_chat(messages: list[dict], tools: list[dict] | None = None,
                   timeout: float | None = None) -> dict | None:
    """One OpenAI-compatible chat call; returns the assistant message dict."""
    if not settings.agent_llm_enabled:
        return None
    if not settings.agent_llm_api_key or not settings.agent_llm_model:
        return None
    payload = {
        "model": settings.agent_llm_model,
        "messages": messages,
        "temperature": settings.agent_llm_temperature,
        "max_tokens": settings.agent_llm_max_tokens,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    request = urllib.request.Request(
        settings.agent_llm_base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {settings.agent_llm_api_key}"},
        method="POST",
    )
    try:
        opener = urllib.request.build_opener(_NoRedirectHandler)
        with opener.open(
                request,
                timeout=settings.agent_llm_timeout_seconds if timeout is None else timeout) as response:
            raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
            logger.warning("agent_llm provider response exceeded %d bytes; falling back",
                           MAX_PROVIDER_RESPONSE_BYTES)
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
        # Normalize malformed-but-recoverable shapes here so every caller
        # sees str content and dict tool_calls; anything else -> None.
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


def _provider_reply(messages: list[dict], tools: list[dict] | None = None,
                    timeout: float | None = None):
    """Backwards-compatible provider entry point (monkeypatch point).

    Returns the assistant message dict when tools are offered, else text.
    """
    try:
        message = _provider_chat(messages, tools=tools, timeout=timeout)
    except TypeError:  # legacy monkeypatched provider without timeout
        message = _provider_chat(messages, tools=tools)
    if tools:
        return message
    content = _content_text((message or {}).get("content"))
    return content or None


def prepare_answer(db, text: str, lang: str, history: list[dict] | None = None) -> dict:
    """Retrieve and build everything the provider needs, while DB is open.

    Callers commit/roll back their transaction after this returns and only
    then call complete_prepared(), so no DB transaction is held open during
    the provider call.
    """
    snapshot = all_chunks(db, lang)
    chunks = rank_chunks(snapshot, text)
    messages = []
    if settings.agent_llm_enabled:
        messages = [{"role": "system", "content": build_system_prompt(lang, chunks)}]
        messages.extend(example_messages(lang))
        for item in (history or [])[-10:]:
            role = "assistant" if item.get("role") in {"agent", "owner"} else "user"
            content = str(item.get("content") or "")[:2000]
            if content and not is_forbidden(content):
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": text[:2000]})
    fallback = None
    if chunks:
        top = chunks[0]
        if top["source"].startswith("persona:faq"):
            fallback = top["text"]
        else:
            lines = [f"• {c['title']} — {c['text']}" if c["title"] else f"• {c['text']}" for c in chunks[:3]]
            head = "من المعلومات المعتمدة عندي:" if lang == "ar" else "From my approved information:"
            tail = ("\nإذا بدك، بحكيلي هدفك وبجهز طلبك لإيبان، والقرار النهائي عنده."
                    if lang == "ar" else
                    "\nIf you'd like, tell me your goal and I'll prepare your request for Eban; he makes the final decision.")
            fallback = head + "\n" + "\n".join(lines) + tail
    if fallback:
        # Deterministic replies get the same commitment check as provider
        # output: a price/deadline inside a published excerpt or FAQ must
        # not be quoted back as an offer.
        fallback = sanitize_reply(fallback, lang)
    return {"chunks": chunks, "snapshot": snapshot, "messages": messages, "fallback": fallback,
            "tool_context": ToolContext(),
            "llm_available": bool(settings.agent_llm_enabled and settings.agent_llm_api_key
                                  and settings.agent_llm_model)}


def complete_prepared(prepared: dict, lang: str, *, allow_provider: bool = True,
                      reserve_provider_call=None) -> str | None:
    """Call the provider or return the deterministic fallback.

    Read-only tools run against the approved-knowledge snapshot captured in
    prepare_answer(). One total deadline covers the whole tool loop, and
    reserve_provider_call (when given) is charged before every provider
    request, not once per turn.
    """
    started = time.monotonic()
    tool_names: list[str] = []
    usage: dict = {}
    fallback_reason = "provider_disabled"
    try:
        if allow_provider and prepared.get("llm_available"):
            fallback_reason = "provider_error"
            deadline = time.monotonic() + settings.agent_llm_timeout_seconds
            messages = list(prepared["messages"])
            snapshot = prepared.get("snapshot") or prepared.get("chunks") or []
            approved = [c["text"] for c in snapshot]
            context = prepared.get("tool_context")
            if context is None:
                context = ToolContext()
                prepared["tool_context"] = context
            for _ in range(max(1, settings.agent_llm_max_tool_rounds) + 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    fallback_reason = "timeout"
                    break
                if reserve_provider_call is not None and not reserve_provider_call():
                    fallback_reason = "daily_cap"
                    break
                try:
                    try:
                        message = _provider_reply(messages, tools=TOOL_DEFINITIONS,
                                                  timeout=remaining)
                    except TypeError:  # legacy monkeypatched provider signature
                        try:
                            message = _provider_reply(messages, tools=TOOL_DEFINITIONS)
                        except TypeError:
                            message = _provider_reply(messages)
                except Exception:  # noqa: BLE001 - provider failure must fall back, never 500
                    # Any provider failure falls back deterministically; it
                    # must never break or block the conversation.
                    fallback_reason = "provider_error"
                    break
                if isinstance(message, str):
                    message = {"content": message}
                if not isinstance(message, dict) or not message:
                    fallback_reason = "provider_error"
                    break
                message = {**message, "content": _content_text(message.get("content"))}
                if isinstance(message.get("_usage"), dict):
                    for key, value in message["_usage"].items():
                        if isinstance(value, int):
                            usage[key] = usage.get(key, 0) + value
                tool_calls = _clean_tool_calls(message.get("tool_calls"))
                if tool_calls is None:
                    fallback_reason = "provider_error"
                    break
                if not tool_calls:
                    reply = sanitize_reply(message.get("content") or "", lang,
                                           approved_texts=approved)
                    if reply:
                        fallback_reason = "none"
                        return reply
                    fallback_reason = "sanitized_empty"
                    break
                messages.append({"role": "assistant", "content": message.get("content"),
                                 "tool_calls": tool_calls})
                for call in tool_calls[:4]:
                    function = call.get("function") or {}
                    tool_name = function.get("name") or ""
                    tool_names.append(tool_name)
                    try:
                        args = json.loads(function.get("arguments") or "{}")
                    except (TypeError, ValueError):
                        args = {}
                    messages.append({
                        "role": "tool", "tool_call_id": call.get("id") or "tool",
                        "content": execute_tool(tool_name, args, snapshot,
                                                context=context)})
            else:
                fallback_reason = "tool_round_limit"
        fallback = prepared.get("fallback")
        return sanitize_reply(fallback, lang) if fallback else fallback
    finally:
        # Metrics only: never message text, contact details, or other PII.
        logger.info(
            "agent_llm model=%s latency_ms=%d prompt_tokens=%s "
            "completion_tokens=%s total_tokens=%s tool_names=%s "
            "fallback_reason=%s",
            settings.agent_llm_model or "none",
            int((time.monotonic() - started) * 1000),
            usage.get("prompt_tokens"), usage.get("completion_tokens"),
            usage.get("total_tokens"), ",".join(tool_names) or "none",
            fallback_reason)


def answer(db, text: str, lang: str, history: list[dict] | None = None) -> str | None:
    prepared = prepare_answer(db, text, lang, history)
    return complete_prepared(prepared, lang)
