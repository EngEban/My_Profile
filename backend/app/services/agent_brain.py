"""Backwards-compatible facade plus optional LLM provider orchestration.

Persona, retrieval, and prompt/guardrail code live in focused modules.
Provider completion stays here so existing monkeypatch points
(``agent_brain._provider_reply`` / ``prepare_answer``) keep working.
"""
import json
import logging
import re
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
    """Legacy env-provider chat call (monkeypatch point kept)."""
    if not settings.agent_llm_enabled:
        return None
    if not settings.agent_llm_api_key or not settings.agent_llm_model:
        return None
    from app.services.agent_providers import ProviderConfig, chat_completion
    provider = ProviderConfig(
        id=None, name="env", base_url=settings.agent_llm_base_url,
        model=settings.agent_llm_model, api_key=settings.agent_llm_api_key,
        daily_cap=settings.agent_llm_daily_call_cap)
    return chat_completion(
        provider, messages, tools=tools,
        timeout=settings.agent_llm_timeout_seconds if timeout is None else timeout,
        temperature=settings.agent_llm_temperature,
        max_tokens=settings.agent_llm_max_tokens)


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


def _is_arabic_text(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text or ""))


def compose_fallback(chunks: list[dict], lang: str) -> str | None:
    """One coherent reply in the visitor's language, composed from the
    relevant knowledge — never a raw bilingual excerpt dump. Sentences
    are de-duplicated and language-filtered; source titles are dropped."""
    if not chunks:
        return None
    if chunks[0]["source"].startswith("persona:faq"):
        return chunks[0]["text"]
    matching = [c for c in chunks
                if _is_arabic_text(c["text"]) == (lang == "ar")]
    pool = matching or chunks[:1]
    sentences: list[str] = []
    seen: set[str] = set()
    for chunk in pool:
        for raw in re.split(r"(?<=[.!؟?])\s+", chunk["text"].strip()):
            sentence = raw.strip(" \n\t•-")
            key = sentence.casefold()
            if len(sentence) < 15 or key in seen:
                continue
            if _is_arabic_text(sentence) != (lang == "ar"):
                continue
            seen.add(key)
            sentences.append(sentence if sentence[-1] in ".!؟?" else sentence + ".")
            if len(sentences) >= 3:
                break
        if len(sentences) >= 3:
            break
    if not sentences:
        return None
    body = " ".join(sentences)
    if lang == "ar":
        return (body + "\nإذا عندك هدف أو مشروع معين ببالك، احكيلي عنه وبجهز طلبك "
                "لإيبان، والقرار النهائي عنده.")
    return (body + "\nIf you have a specific goal or project in mind, tell me "
            "about it and I'll prepare your request for Eban; he makes the "
            "final decision.")


def prepare_answer(db, text: str, lang: str, history: list[dict] | None = None) -> dict:
    """Retrieve and build everything the provider needs, while DB is open.

    Callers commit/roll back their transaction after this returns and only
    then call complete_prepared(), so no DB transaction is held open during
    the provider call.
    """
    from app.services.agent_control import refresh_snapshot
    from app.services.agent_providers import load_chain
    snap = refresh_snapshot(db)
    chain = load_chain(db)
    snapshot = all_chunks(db, lang)
    chunks = rank_chunks(snapshot, text)
    messages = []
    if chain:
        system = build_system_prompt(lang, chunks)
        extra = snap.get(f"extra_instructions_{lang}") or ""
        if extra.strip():
            # Owner instructions augment style/knowledge only; the hard
            # boundaries in build_system_prompt above them stay in code.
            system += "\n\nOwner extra instructions:\n" + extra.strip()[:4000]
        messages = [{"role": "system", "content": system}]
        messages.extend(example_messages(lang))
        for item in (history or [])[-10:]:
            role = "assistant" if item.get("role") in {"agent", "owner"} else "user"
            content = str(item.get("content") or "")[:2000]
            if content and not is_forbidden(content):
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": text[:2000]})
    fallback = compose_fallback(chunks, lang)
    if fallback:
        # Deterministic replies get the same commitment check as provider
        # output: a price/deadline inside a published excerpt or FAQ must
        # not be quoted back as an offer.
        fallback = sanitize_reply(fallback, lang)
    return {"chunks": chunks, "snapshot": snapshot, "messages": messages, "fallback": fallback,
            "tool_context": ToolContext(),
            "llm_available": bool(chain),
            "providers": chain,
            "llm_temperature": snap["llm_temperature"],
            "llm_max_tokens": snap["llm_max_tokens"],
            "llm_timeout_seconds": snap["llm_timeout_seconds"],
            "llm_max_tool_rounds": snap["llm_max_tool_rounds"]}


def _call_provider(provider, messages, timeout, prepared=None):
    """One provider call; provider=None is the legacy env path."""
    if provider is None or provider.id is None:
        try:
            return _provider_reply(messages, tools=TOOL_DEFINITIONS, timeout=timeout)
        except TypeError:  # legacy monkeypatched provider signature
            try:
                return _provider_reply(messages, tools=TOOL_DEFINITIONS)
            except TypeError:
                return _provider_reply(messages)
    from app.services.agent_providers import chat_completion
    return chat_completion(
        provider, messages, tools=TOOL_DEFINITIONS, timeout=timeout,
        temperature=(prepared or {}).get(
            "llm_temperature", settings.agent_llm_temperature),
        max_tokens=(prepared or {}).get(
            "llm_max_tokens", settings.agent_llm_max_tokens))


def _reserve(reserve_provider_call, provider) -> bool:
    if reserve_provider_call is None:
        return True
    if provider is not None and provider.id is not None:
        try:
            return bool(reserve_provider_call(provider.id, provider.daily_cap))
        except TypeError:  # legacy zero-arg reserve callback
            return bool(reserve_provider_call())
    return bool(reserve_provider_call())


def complete_prepared(prepared: dict, lang: str, *, allow_provider: bool = True,
                      reserve_provider_call=None, record_tokens=None) -> str | None:
    """Try providers in priority order, else deterministic fallback.

    Read-only tools run against the approved-knowledge snapshot captured
    in prepare_answer(). One total deadline covers the whole chain, and
    reserve_provider_call is charged before every provider request.
    """
    started = time.monotonic()
    tool_names: list[str] = []
    usage: dict = {}
    fallback_reason = "provider_disabled"
    model_label = settings.agent_llm_model or "none"
    try:
        if allow_provider and prepared.get("llm_available"):
            fallback_reason = "provider_error"
            deadline = time.monotonic() + prepared.get(
                "llm_timeout_seconds", settings.agent_llm_timeout_seconds)
            snapshot = prepared.get("snapshot") or prepared.get("chunks") or []
            approved = [c["text"] for c in snapshot]
            context = prepared.get("tool_context")
            if context is None:
                context = ToolContext()
                prepared["tool_context"] = context
            providers = prepared.get("providers") or [None]
            for provider in providers:
                if provider is not None:
                    model_label = provider.model
                messages = list(prepared["messages"])
                for _ in range(max(1, prepared.get(
                        "llm_max_tool_rounds", settings.agent_llm_max_tool_rounds)) + 1):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        fallback_reason = "timeout"
                        break
                    if not _reserve(reserve_provider_call, provider):
                        fallback_reason = "daily_cap"
                        break
                    try:
                        message = _call_provider(provider, messages, remaining, prepared)
                    except Exception:  # noqa: BLE001 - fall to next provider
                        fallback_reason = "provider_error"
                        break
                    if isinstance(message, str):
                        message = {"content": message}
                    if not isinstance(message, dict) or not message:
                        fallback_reason = "provider_error"
                        break
                    message = {**message,
                               "content": _content_text(message.get("content"))}
                    if isinstance(message.get("_usage"), dict):
                        for key, value in message["_usage"].items():
                            if isinstance(value, int):
                                usage[key] = usage.get(key, 0) + value
                        total = message["_usage"].get("total_tokens")
                        if (record_tokens is not None and provider is not None
                                and provider.id is not None
                                and isinstance(total, int) and total > 0):
                            try:
                                record_tokens(provider.id, total)
                            except Exception:  # noqa: BLE001 - accounting only
                                logger.warning("provider token accounting failed")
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
                    messages.append({"role": "assistant",
                                     "content": message.get("content"),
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
                if fallback_reason == "timeout":
                    break
        fallback = prepared.get("fallback")
        return sanitize_reply(fallback, lang) if fallback else fallback
    finally:
        # Metrics only: never message text, contact details, or other PII.
        logger.info(
            "agent_llm model=%s latency_ms=%d prompt_tokens=%s "
            "completion_tokens=%s total_tokens=%s tool_names=%s "
            "fallback_reason=%s",
            model_label,
            int((time.monotonic() - started) * 1000),
            usage.get("prompt_tokens"), usage.get("completion_tokens"),
            usage.get("total_tokens"), ",".join(tool_names) or "none",
            fallback_reason)


def answer(db, text: str, lang: str, history: list[dict] | None = None) -> str | None:
    prepared = prepare_answer(db, text, lang, history)
    return complete_prepared(prepared, lang)
