"""Backwards-compatible facade plus optional LLM provider orchestration.

Persona, retrieval, and prompt/guardrail code live in focused modules.
Provider completion stays here so existing monkeypatch points
(``agent_brain._provider_reply`` / ``prepare_answer``) keep working.
"""
import json
import urllib.error
import urllib.request

from app.core.config import settings
from app.services.agent_persona import _chunk, load_persona, persona_chunks  # noqa: F401
from app.services.agent_prompt import (  # noqa: F401
    _western_digits, build_system_prompt, example_messages, sanitize_reply,
)
from app.services.agent_retrieval import (  # noqa: F401
    ARABIC_MARKS_RE, STOPWORDS, TOKEN_RE, _normalize, _tokens, all_chunks,
    cms_chunks, rank_chunks, retrieve,
)
from app.services.agent_tools import TOOL_DEFINITIONS, execute_tool
from app.services.agent_text import is_forbidden


def _provider_chat(messages: list[dict], tools: list[dict] | None = None) -> dict | None:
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
        with urllib.request.urlopen(request, timeout=settings.agent_llm_timeout_seconds) as response:
            data = json.loads(response.read().decode("utf-8"))
        message = data["choices"][0]["message"]
        return message if isinstance(message, dict) else None
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
        return None


def _provider_reply(messages: list[dict], tools: list[dict] | None = None):
    """Backwards-compatible provider entry point (monkeypatch point).

    Returns the assistant message dict when tools are offered, else text.
    """
    message = _provider_chat(messages, tools=tools)
    if tools:
        return message
    content = (message or {}).get("content")
    return content if isinstance(content, str) and content else None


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
    return {"chunks": chunks, "snapshot": snapshot, "messages": messages, "fallback": fallback,
            "llm_available": bool(settings.agent_llm_enabled and settings.agent_llm_api_key
                                  and settings.agent_llm_model)}


def complete_prepared(prepared: dict, lang: str, *, allow_provider: bool = True) -> str | None:
    """Call the provider (no DB access) or return the deterministic fallback.

    Read-only tools run against the approved-knowledge snapshot captured in
    prepare_answer(); the loop is bounded by AGENT_LLM_MAX_TOOL_ROUNDS.
    """
    if allow_provider and prepared.get("llm_available"):
        messages = list(prepared["messages"])
        snapshot = prepared.get("snapshot") or prepared.get("chunks") or []
        approved = [c["text"] for c in snapshot]
        for _ in range(max(1, settings.agent_llm_max_tool_rounds) + 1):
            try:
                message = _provider_reply(messages, tools=TOOL_DEFINITIONS)
            except TypeError:  # legacy monkeypatched provider without tools
                message = _provider_reply(messages)
            if isinstance(message, str):
                message = {"content": message}
            if not message:
                break
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                reply = sanitize_reply(message.get("content") or "", lang,
                                       approved_texts=approved)
                if reply:
                    return reply
                break
            messages.append({"role": "assistant", "content": message.get("content"),
                             "tool_calls": tool_calls})
            for call in tool_calls[:4]:
                function = call.get("function") or {}
                try:
                    args = json.loads(function.get("arguments") or "{}")
                except (TypeError, ValueError):
                    args = {}
                messages.append({
                    "role": "tool", "tool_call_id": call.get("id") or "tool",
                    "content": execute_tool(function.get("name") or "", args, snapshot)})
    return prepared.get("fallback")


def answer(db, text: str, lang: str, history: list[dict] | None = None) -> str | None:
    prepared = prepare_answer(db, text, lang, history)
    return complete_prepared(prepared, lang)
