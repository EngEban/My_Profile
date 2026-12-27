"""Retrieval over approved persona knowledge and published CMS content."""
import math
import re
from collections import Counter

from app.core.config import settings
from app.services.agent_persona import _chunk, load_persona, persona_chunks
from app.services.agent_text import is_forbidden


TOKEN_RE = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)


ARABIC_MARKS_RE = re.compile(r"[\u064B-\u065F\u0670]")


STOPWORDS = {
    "the", "and", "for", "with", "what", "can", "you", "your", "about",
    "شو", "هل", "في", "من", "على", "إلى", "الى", "أن", "ان", "ما", "هو", "هي",
    "غير", "رايك", "موضوع", "عندي", "بدي", "عايز", "لو", "عشان",
}


def _normalize(text: str) -> str:
    text = ARABIC_MARKS_RE.sub("", (text or "").casefold())
    return (text.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
            .replace("ة", "ه").replace("ى", "ي"))


SYNONYMS = {"مين": "من", "خبرته": "خبره", "خدماتك": "خدمات", "مشاريعك": "مشاريع"}


def _tokens(text: str) -> set[str]:
    tokens = {t for t in TOKEN_RE.findall(_normalize(text))
              if len(t) > 2 and t not in STOPWORDS}
    return tokens | {SYNONYMS[t] for t in tokens if t in SYNONYMS}


def cms_chunks(db, lang: str) -> list[dict]:
    from app.models import Article, Experience, Profile, Project, Skill
    chunks: list[dict] = []
    profile = db.query(Profile).first()
    if profile:
        bio = ((profile.bio_ar or profile.bio or profile.professional_summary_ar
                or profile.professional_summary) if lang == "ar"
               else (profile.bio or profile.professional_summary))
        if bio:
            chunks.append(_chunk("cms:profile", "Profile", bio,
                                 ("who", "about", "من", "خبرة", "experience")))
    for skill in (db.query(Skill).filter(Skill.is_visible.is_(True), Skill.deleted_at.is_(None))
                  .order_by(Skill.sort_order.asc()).limit(30).all()):
        name = (skill.name_ar or skill.name) if lang == "ar" else skill.name
        desc = (skill.description_ar or skill.description) if lang == "ar" else skill.description
        chunks.append(_chunk(f"cms:skill:{skill.id}", name,
                             desc or f"{name} — {skill.category}",
                             (skill.name, skill.category, "skills", "مهارات", "خدمات")))
    for project in (db.query(Project)
                    .filter(Project.status == "published", Project.deleted_at.is_(None))
                    .order_by(Project.is_featured.desc(), Project.sort_order.asc()).limit(40).all()):
        title = (project.title_ar or project.title) if lang == "ar" else project.title
        excerpt = (project.excerpt_ar or project.excerpt) if lang == "ar" else project.excerpt
        body = " ".join(filter(None, [excerpt, f"/{lang}/projects/{project.slug}"]))
        chunks.append(_chunk(f"cms:project:{project.slug}", title, body,
                             [project.category, *(project.technologies or []), *(project.tags or []),
                              "project", "مشروع", "مشاريع"]))
    for exp in (db.query(Experience).filter(Experience.is_visible.is_(True),
                                            Experience.deleted_at.is_(None))
                .order_by(Experience.sort_order.asc()).limit(15).all()):
        role = (exp.role_ar or exp.role) if lang == "ar" else exp.role
        org = (exp.organization_ar or exp.organization) if lang == "ar" else exp.organization
        desc = (exp.description_ar or exp.description) if lang == "ar" else exp.description
        chunks.append(_chunk(f"cms:experience:{exp.id}", f"{role} @ {org}", desc or role,
                             ("experience", "خبرة", "work", "شغل")))
    for article in (db.query(Article).filter(Article.status == "published",
                                             Article.deleted_at.is_(None))
                    .order_by(Article.is_featured.desc()).limit(20).all()):
        title = (article.title_ar or article.title) if lang == "ar" else article.title
        excerpt = (article.excerpt_ar or article.excerpt) if lang == "ar" else article.excerpt
        chunks.append(_chunk(f"cms:article:{article.slug}", title, excerpt or title,
                             [article.category, *(article.tags or []), "article", "مقال"]))
    return [c for c in chunks if c["text"] and not is_forbidden(c["title"] + " " + c["text"])]


def rank_chunks(chunks: list[dict], text: str, limit: int | None = None) -> list[dict]:
    """BM25-style ranking with phrase/keyword boosts and de-duplication."""
    query_tokens = _tokens(text)
    if not query_tokens:
        return []
    normalized_query = _normalize(text)
    docs, seen = [], set()
    for chunk in chunks:
        key = (chunk["source"], chunk["title"], chunk["text"])
        if key in seen:
            continue
        seen.add(key)
        haystack = _normalize(chunk["title"] + " " + chunk["text"] + " "
                              + " ".join(chunk["keywords"]))
        docs.append((chunk, Counter(TOKEN_RE.findall(haystack)), haystack))
    if not docs:
        return []
    avg_len = sum(sum(c.values()) for _, c, _ in docs) / len(docs) or 1
    scored = []
    for chunk, counts, haystack in docs:
        score = 0.0
        doc_len = sum(counts.values()) or 1
        for token in query_tokens:
            tf = counts.get(token, 0)
            if not tf:
                continue
            df = sum(1 for _, c, _ in docs if token in c)
            idf = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
            score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * doc_len / avg_len))
        score += sum(1.5 for keyword in chunk["keywords"]
                     if _normalize(str(keyword)) and _normalize(str(keyword)) in normalized_query)
        if len(normalized_query) > 3 and normalized_query in haystack:
            score += 2.0
        if chunk["source"].startswith("persona:faq") and score:
            score += 0.5
        if score > 0:
            scored.append((score, {**chunk, "score": round(score, 4)}))
    scored.sort(key=lambda item: -item[0])
    return [chunk for _, chunk in scored[:(limit or settings.agent_retrieval_limit)]]


def all_chunks(db, lang: str) -> list[dict]:
    """Approved-knowledge snapshot for read-only tools (DB open)."""
    persona = load_persona()
    return [c for c in persona_chunks(persona, lang) + cms_chunks(db, lang)
            if c["text"] and not is_forbidden(c["title"] + " " + c["text"])]


def retrieve(db, text: str, lang: str, limit: int | None = None) -> list[dict]:
    return rank_chunks(all_chunks(db, lang), text, limit=limit)
