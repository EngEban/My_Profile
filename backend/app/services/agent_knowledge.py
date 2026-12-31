"""Deterministic answers from published CMS content only."""
import re


def _sanitized(answer: str | None, lang: str) -> str | None:
    if not answer:
        return answer
    from app.services.agent_prompt import sanitize_reply
    # Same commitment check as provider output (see agent_brain).
    return sanitize_reply(answer, lang)


def knowledge_answer(db, text: str, lang: str) -> str | None:
    """Answer from published content only; None when nothing matches."""
    from app.models import Experience, Profile, Project, Skill
    low = (text or "").casefold()
    words = {w for w in re.findall(r"[\w\u0600-\u06FF]+", low) if len(w) > 2}
    if any(k in low for k in ("service", "خدمات", "مهارات", "skills", "تقنيات")):
        skills = db.query(Skill).filter(Skill.is_visible.is_(True), Skill.deleted_at.is_(None)).limit(12).all()
        if skills:
            names = ", ".join((s.name_ar or s.name) if lang == "ar" else s.name for s in skills)
            return _sanitized(f"مهارات إيبان المنشورة: {names}. وإذا عندك مشروع، بقدر أستلم طلبك وأوصله إله."
                    if lang == "ar" else f"Eban's published skills: {names}. If you have a project, I can record your request for him.", lang)
    projects = (db.query(Project).filter(Project.status == "published", Project.deleted_at.is_(None))
                .order_by(Project.is_featured.desc(), Project.sort_order.asc()).limit(30).all())
    scored = []
    for p in projects:
        blob = " ".join(str(getattr(p, f, "") or "") for f in
                        ("title", "title_ar", "excerpt", "excerpt_ar", "category")).casefold()
        blob += " " + " ".join(p.technologies or []).casefold() + " " + " ".join(p.tags or []).casefold()
        score = sum(1 for w in words if w in blob)
        if any(k in low for k in ("project", "مشاريع", "مشروع", "أعمال", "اعمال")):
            score += 1
        if score:
            scored.append((score, p))
    if scored:
        scored.sort(key=lambda item: -item[0])
        lines = []
        for _, p in scored[:3]:
            title = (p.title_ar or p.title) if lang == "ar" else p.title
            excerpt = (p.excerpt_ar or p.excerpt) if lang == "ar" else p.excerpt
            lines.append(f"• {title}" + (f" — {excerpt}" if excerpt else "") + f" (/{lang}/projects/{p.slug})")
        head = "من مشاريع إيبان المنشورة:" if lang == "ar" else "From Eban's published projects:"
        return _sanitized(head + "\n" + "\n".join(lines), lang)
    if any(k in low for k in ("who", "about", "من هو", "عنه", "خبرة", "خبره", "experience", "تطوير", "web development")):
        profile = db.query(Profile).order_by(Profile.id.asc()).first()
        if profile:
            bio = (profile.bio_ar or profile.bio or profile.professional_summary_ar or profile.professional_summary) if lang == "ar" \
                else (profile.bio or profile.professional_summary)
            if bio:
                return _sanitized(bio, lang)
        exp = db.query(Experience).filter(Experience.is_visible.is_(True), Experience.deleted_at.is_(None)).limit(3).all()
        if exp:
            return _sanitized("; ".join(f"{e.role} @ {e.organization}" for e in exp), lang)
    return None
