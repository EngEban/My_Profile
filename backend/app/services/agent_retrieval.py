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
    "have", "has", "are", "is", "do", "does", "did", "how", "when", "where",
    "who", "why", "any", "all", "this", "that", "from", "into", "will",
    "شو", "هل", "في", "من", "على", "إلى", "الى", "أن", "ان", "ما", "هو", "هي",
    "غير", "رايك", "موضوع", "عندي", "بدي", "عايز", "لو", "عشان", "كيف",
    "متى", "وين", "ليش", "عندك", "بتقدر", "تقدر", "ممكن", "ايش", "بتشتغل", "وشو",
}

# A chunk must clear both a BM25-style score floor and a query-token
# coverage floor; one generic keyword inside a long unrelated question
# is not approved information about that question.
RELEVANCE_SCORE_THRESHOLD = 0.35
RELEVANCE_COVERAGE_THRESHOLD = 0.34


def _normalize(text: str) -> str:
    text = ARABIC_MARKS_RE.sub("", (text or "").casefold())
    return (text.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
            .replace("ة", "ه").replace("ى", "ي"))


SYNONYMS = {"مين": "من", "خبرته": "خبره", "خدماتك": "خدمات", "مشاريعك": "مشاريع"}


def _clean_token(token: str) -> str:
    token = token.strip("؟?،,.!؛:()[]{}\"'")
    # Light Arabic normalization: definite article and conjunction prefix
    # are not part of the meaningful whole token (الذكاء -> ذكاء,
    # وخدمات -> خدمات). This is still whole-token matching afterwards.
    if token.startswith("وال") and len(token) > 5:
        token = token[3:]
    elif token.startswith("ال") and len(token) > 4:
        token = token[2:]
    elif token.startswith("و") and len(token) > 3:
        token = token[1:]
    return token


def _token_list(text: str) -> list[str]:
    return [_clean_token(t) for t in TOKEN_RE.findall(_normalize(text))]


def _tokens(text: str) -> set[str]:
    tokens = {t for t in _token_list(text)
              if len(t) >= 2 and t not in STOPWORDS}
    return tokens | {SYNONYMS[t] for t in tokens if t in SYNONYMS}


def cms_chunks(db, lang: str) -> list[dict]:
    from app.models import Article, Experience, Profile, Project, Skill
    chunks: list[dict] = []
    profile = db.query(Profile).order_by(Profile.id.asc()).first()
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
    query_sequence = [t for t in _token_list(text)
                      if len(t) >= 2 and t not in STOPWORDS]
    docs, seen = [], set()
    for chunk in chunks:
        key = (chunk["source"], chunk["title"], chunk["text"])
        if key in seen:
            continue
        seen.add(key)
        # Whole-token matching only: counts are keyed by complete tokens,
        # so "ml" never matches inside "html".
        doc_tokens = [t for t in _token_list(
            chunk["title"] + " " + chunk["text"] + " "
            + " ".join(str(k) for k in chunk["keywords"]))
            if len(t) >= 2 and t not in STOPWORDS]
        docs.append((chunk, Counter(doc_tokens), doc_tokens))
    if not docs:
        return []
    avg_len = sum(sum(c.values()) for _, c, _ in docs) / len(docs) or 1
    scored = []
    for chunk, counts, doc_tokens in docs:
        score = 0.0
        matched = set()
        doc_len = sum(counts.values()) or 1
        for token in query_tokens:
            tf = counts.get(token, 0)
            if not tf:
                continue
            matched.add(token)
            df = sum(1 for _, c, _ in docs if token in c)
            idf = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
            score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * doc_len / avg_len))
        for keyword in chunk["keywords"]:
            keyword_tokens = _tokens(str(keyword))
            if keyword_tokens and keyword_tokens <= query_tokens:
                score += 1.5
                matched |= keyword_tokens
        if len(query_sequence) > 1 and any(
                doc_tokens[i:i + len(query_sequence)] == query_sequence
                for i in range(len(doc_tokens) - len(query_sequence) + 1)):
            score += 2.0
        if chunk["source"].startswith("persona:faq") and matched:
            score += 0.5
        coverage = len(matched) / len(query_tokens) if query_tokens else 0
        if (score >= RELEVANCE_SCORE_THRESHOLD
                and coverage >= RELEVANCE_COVERAGE_THRESHOLD):
            scored.append((score, {**chunk, "score": round(score, 4)}))
    scored.sort(key=lambda item: -item[0])
    effective = limit
    if effective is None:
        from app.services.agent_control import snapshot
        snap = snapshot()
        effective = snap["retrieval_limit"] if snap else settings.agent_retrieval_limit
    ranked = [chunk for _, chunk in scored]
    # Same source/title in both languages (e.g. a bilingual page chunk)
    # must not repeat in one reply; keep the first, language-matching one.
    seen_titles: set[tuple[str, str]] = set()
    deduped = []
    for chunk in ranked:
        title_key = (chunk["source"], (chunk["title"] or "").strip().casefold())
        if title_key[1] and title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        deduped.append(chunk)
    return deduped[:effective]


def all_chunks(db, lang: str) -> list[dict]:
    """Approved-knowledge snapshot for read-only tools (DB open)."""
    persona = load_persona()
    return [c for c in persona_chunks(persona, lang) + cms_chunks(db, lang)
            if c["text"] and not is_forbidden(c["title"] + " " + c["text"])]


def retrieve(db, text: str, lang: str, limit: int | None = None) -> list[dict]:
    return rank_chunks(all_chunks(db, lang), text, limit=limit)
