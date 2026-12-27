"""LLM tools over an approved snapshot plus bounded draft/handoff effects.

Read tools only search/list persona + published-CMS chunks captured while
the DB transaction was open. The two write-ish tools never touch the DB,
network, session mode, or lead submission: they validate with Pydantic and
record an effect in ToolContext for conversation code to apply after the
provider loop. Submission still requires explicit visitor confirmation in
code, and handoff notification is throttled by conversation code.
"""
import json
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.services.agent_retrieval import rank_chunks
from app.services.agent_text import extract_contact, is_forbidden

TOOL_DEFINITIONS = [
    {"type": "function", "function": {
        "name": "search_knowledge",
        "description": "Search Eban's approved knowledge (persona facts, FAQ, services, published projects/skills/articles). Use before answering factual questions.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {
                           "query": {"type": "string", "minLength": 2, "maxLength": 200},
                           "limit": {"type": "integer", "minimum": 1, "maximum": 6}},
                       "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "list_projects",
        "description": "List Eban's published projects from the approved snapshot.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}}}}},
    {"type": "function", "function": {
        "name": "list_skills",
        "description": "List Eban's published skills/services from the approved snapshot.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}}}}},
    {"type": "function", "function": {
        "name": "update_lead_draft",
        "description": "Fill fields of the visitor's request draft from what they explicitly said. This never submits anything; code shows a summary and requires explicit visitor confirmation before any lead is created.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"fields": {
                           "type": "object", "additionalProperties": False,
                           "properties": {
                               "name": {"type": "string", "maxLength": 200},
                               "contact": {"type": "string", "maxLength": 200},
                               "request_type": {"type": "string", "maxLength": 200},
                               "description": {"type": "string", "maxLength": 1000},
                               "timeline": {"type": "string", "maxLength": 200}}}},
                       "required": ["fields"]}}},
    {"type": "function", "function": {
        "name": "request_handoff",
        "description": "Ask code to notify Eban that the visitor wants him personally. This never changes session mode and never submits a lead.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"reason": {
                           "type": "string",
                           "enum": ["visitor_requested_owner", "complex_request",
                                    "urgent_request", "unable_to_answer"]}},
                       "required": ["reason"]}}},
]


@dataclass
class ToolContext:
    """Bounded effects collected during one provider turn."""

    draft: dict = field(default_factory=dict)
    effects: list[dict] = field(default_factory=list)


class _DraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    contact: str | None = Field(default=None, max_length=200)
    request_type: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    timeline: str | None = Field(default=None, max_length=200)

    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("field must be text")
        value = value.strip()
        return value or None


class _UpdateLeadDraftArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: _DraftFields


class _RequestHandoffArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(pattern=r"^(visitor_requested_owner|complex_request|urgent_request|unable_to_answer)$")


def _limit(args: dict, default: int, maximum: int) -> int:
    try:
        return max(1, min(int(args.get("limit", default)), maximum))
    except (TypeError, ValueError):
        return default


def _public(chunk: dict) -> dict:
    return {"source": chunk["source"], "title": chunk["title"],
            "text": chunk["text"][:600]}


def execute_tool(name: str, args, snapshot: list[dict],
                 context: ToolContext | None = None) -> str:
    """Execute one tool; always returns a JSON string, never raises."""
    if not isinstance(args, dict):
        return json.dumps({"error": "arguments must be an object"})
    if name == "update_lead_draft":
        try:
            parsed = _UpdateLeadDraftArgs.model_validate(args)
        except ValidationError:
            return json.dumps({"error": "invalid draft fields"})
        fields = {k: v for k, v in parsed.fields.model_dump().items() if v}
        if not fields:
            return json.dumps({"error": "no draft fields provided"})
        if any(is_forbidden(v) for v in fields.values()):
            return json.dumps({"error": "forbidden draft content"})
        if "contact" in fields:
            extracted = extract_contact(fields["contact"])
            if not extracted:
                return json.dumps({"error": "invalid contact"})
            fields["contact"] = extracted
        ctx = context if context is not None else ToolContext()
        ctx.draft.update(fields)
        ctx.effects.append({"type": "update_lead_draft", "fields": dict(fields)})
        return json.dumps({
            "ok": True, "draft_fields": sorted(ctx.draft),
            "submitted": False, "requires_confirmation": True,
        }, ensure_ascii=False)
    if name == "request_handoff":
        try:
            handoff = _RequestHandoffArgs.model_validate(args)
        except ValidationError:
            return json.dumps({"error": "invalid handoff reason"})
        ctx = context if context is not None else ToolContext()
        ctx.effects.append({"type": "request_handoff", "reason": handoff.reason})
        return json.dumps({"ok": True, "mode_changed": False,
                           "notification": "throttled_by_code"})
    safe = [c for c in snapshot or []
            if not is_forbidden(c.get("title", "") + " " + c.get("text", ""))]
    if name == "search_knowledge":
        query = str(args.get("query") or "").strip()
        if len(query) < 2 or is_forbidden(query):
            return json.dumps({"error": "query is required"})
        results = rank_chunks(safe, query[:200], limit=_limit(args, 4, 6))
        payload: dict = {"results": [_public(c) for c in results]}
        if not results:
            payload["message"] = "no approved information"
        return json.dumps(payload, ensure_ascii=False)
    if name in {"list_projects", "list_skills"}:
        prefixes = ("cms:project:",) if name == "list_projects" else ("cms:skill:", "persona:service:")
        items = [c for c in safe if c["source"].startswith(prefixes)]
        return json.dumps({"results": [_public(c) for c in items[:_limit(args, 6, 10)]]},
                          ensure_ascii=False)
    return json.dumps({"error": f"unknown tool: {name}"})
