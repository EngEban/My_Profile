"""Read-only LLM tools over an approved-knowledge snapshot.

Tools never touch the database, the network, or visitor data: they only
search/list the persona + published-CMS chunks captured while the DB
transaction was open, so the provider loop can run after commit/rollback.
Unknown tools and invalid arguments return an error payload, never raise.
"""
import json

from app.services.agent_retrieval import rank_chunks
from app.services.agent_text import is_forbidden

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
]


def _limit(args: dict, default: int, maximum: int) -> int:
    try:
        return max(1, min(int(args.get("limit", default)), maximum))
    except (TypeError, ValueError):
        return default


def _public(chunk: dict) -> dict:
    return {"source": chunk["source"], "title": chunk["title"],
            "text": chunk["text"][:600]}


def execute_tool(name: str, args, snapshot: list[dict]) -> str:
    """Execute one read-only tool; always returns a JSON string."""
    if not isinstance(args, dict):
        return json.dumps({"error": "arguments must be an object"})
    safe = [c for c in snapshot or []
            if not is_forbidden(c.get("title", "") + " " + c.get("text", ""))]
    if name == "search_knowledge":
        query = str(args.get("query") or "").strip()
        if len(query) < 2 or is_forbidden(query):
            return json.dumps({"error": "query is required"})
        results = rank_chunks(safe, query[:200], limit=_limit(args, 4, 6))
        return json.dumps({"results": [_public(c) for c in results]}, ensure_ascii=False)
    if name in {"list_projects", "list_skills"}:
        prefixes = ("cms:project:",) if name == "list_projects" else ("cms:skill:", "persona:service:")
        items = [c for c in safe if c["source"].startswith(prefixes)]
        return json.dumps({"results": [_public(c) for c in items[:_limit(args, 6, 10)]]},
                          ensure_ascii=False)
    return json.dumps({"error": f"unknown tool: {name}"})
