"""Owner-approved persona loading and persona knowledge chunks."""
import json
from functools import lru_cache
from pathlib import Path

from app.core.config import settings


def load_persona(path: str | None = None) -> dict:
    configured = path or settings.agent_knowledge_path
    candidates = [Path(configured)]
    if not candidates[0].is_absolute():
        candidates.append(Path(__file__).resolve().parents[2] / configured)
        candidates.append(Path.cwd() / configured)
    for candidate in candidates:
        if candidate.is_file():
            data = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    return {}


def _chunk(source: str, title: str, text: str, keywords=()) -> dict:
    return {"source": source, "title": title, "text": text.strip(),
            "keywords": [str(k) for k in keywords]}


def persona_chunks(persona: dict, lang: str) -> list[dict]:
    chunks: list[dict] = []
    owner = persona.get("owner") or {}
    positioning = owner.get(f"positioning_{lang}") or owner.get("positioning_en") or ""
    title = owner.get(f"title_{lang}") or owner.get("title_en") or ""
    if positioning:
        chunks.append(_chunk("persona:owner", title, positioning,
                             ("who", "about", "من", "خبرة", "مهندس", "engineer")))
    for service in persona.get("services") or []:
        text = service.get(f"description_{lang}") or service.get("description_en") or ""
        name = service.get(f"title_{lang}") or service.get("title_en") or service.get("id", "service")
        if text:
            chunks.append(_chunk(f"persona:service:{service.get('id','')}", name, text,
                                 service.get("keywords") or ()))
    for fact in persona.get("approved_facts") or []:
        text = fact.get(f"{lang}") or fact.get("en") or ""
        if text and "TODO_OWNER" not in text:
            chunks.append(_chunk(f"persona:fact:{fact.get('id','')}", "Approved fact", text,
                                 fact.get("keywords") or ()))
    for faq in persona.get("faq") or []:
        question = faq.get(f"question_{lang}") or faq.get("question_en") or ""
        answer = faq.get(f"answer_{lang}") or faq.get("answer_en") or ""
        if answer:
            chunks.append(_chunk(f"persona:faq:{faq.get('id','')}", question, answer,
                                 faq.get("keywords") or ()))
    return chunks
