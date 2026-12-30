"""Owner-approved persona loading and persona knowledge chunks."""
import json
import logging
import threading
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger("app.agent.persona")

# (resolved path, mtime_ns, size) -> parsed persona. The file is read on
# every agent turn otherwise; a corrupt file must degrade to "no persona"
# (cached, so it is not re-parsed and re-logged per message) instead of
# raising a 500 on every conversation.
_CACHE: dict[tuple[str, int, int], dict] = {}
_CACHE_LOCK = threading.Lock()


def load_persona(path: str | None = None) -> dict:
    if path is None:
        try:
            from app.services.agent_control import snapshot
            snap = snapshot()
        except Exception:  # noqa: BLE001 - degrade to file persona
            snap = None
        if snap is not None and snap.get("knowledge"):
            return snap["knowledge"]
    configured = path or settings.agent_knowledge_path
    candidates = [Path(configured)]
    if not candidates[0].is_absolute():
        candidates.append(Path(__file__).resolve().parents[2] / configured)
        candidates.append(Path.cwd() / configured)
    for candidate in candidates:
        try:
            stat = candidate.stat()
        except OSError:
            continue
        if not candidate.is_file():
            continue
        key = (str(candidate.resolve()), stat.st_mtime_ns, stat.st_size)
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            return cached
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning(
                "Persona file %s is unreadable or corrupt JSON; "
                "continuing without persona knowledge", candidate)
            data = {}
        if not isinstance(data, dict):
            logger.warning("Persona file %s is not a JSON object; ignoring it", candidate)
            data = {}
        with _CACHE_LOCK:
            _CACHE.clear()
            _CACHE[key] = data
        return data
    return {}


def _chunk(source: str, title, text, keywords=()) -> dict:
    safe_keywords = keywords if isinstance(keywords, (list, tuple)) else ()
    return {"source": source, "title": str(title or ""),
            "text": str(text or "").strip(),
            "keywords": [str(k) for k in safe_keywords]}


def persona_chunks(persona: dict, lang: str) -> list[dict]:
    chunks: list[dict] = []
    raw_owner = persona.get("owner")
    owner: dict = raw_owner if isinstance(raw_owner, dict) else {}
    positioning = owner.get(f"positioning_{lang}") or owner.get("positioning_en") or ""
    title = owner.get(f"title_{lang}") or owner.get("title_en") or ""
    if positioning:
        chunks.append(_chunk("persona:owner", title, positioning,
                             ("who", "about", "من", "خبرة", "مهندس", "engineer")))
    _items = persona.get("services")
    for service in _items if isinstance(_items, list) else []:
        if not isinstance(service, dict):
            continue
        text = service.get(f"description_{lang}") or service.get("description_en") or ""
        name = service.get(f"title_{lang}") or service.get("title_en") or service.get("id", "service")
        if text:
            chunks.append(_chunk(f"persona:service:{service.get('id','')}", name, text,
                                 service.get("keywords") or ()))
    _items = persona.get("approved_facts")
    for fact in _items if isinstance(_items, list) else []:
        if not isinstance(fact, dict):
            continue
        text = fact.get(f"{lang}") or fact.get("en") or ""
        if text and "TODO_OWNER" not in text:
            chunks.append(_chunk(f"persona:fact:{fact.get('id','')}", "Approved fact", text,
                                 fact.get("keywords") or ()))
    _items = persona.get("faq")
    for faq in _items if isinstance(_items, list) else []:
        if not isinstance(faq, dict):
            continue
        question = faq.get(f"question_{lang}") or faq.get("question_en") or ""
        answer = faq.get(f"answer_{lang}") or faq.get("answer_en") or ""
        if answer:
            chunks.append(_chunk(f"persona:faq:{faq.get('id','')}", question, answer,
                                 faq.get("keywords") or ()))
    return chunks
