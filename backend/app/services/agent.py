"""Deterministic profile-agent core.

Answers only from published portfolio content, never impersonates the owner,
never quotes a price/date/acceptance, and hands every serious request to the
owner as a classified lead. An LLM provider can be layered later behind the
same guardrails; the default needs no paid service or secret.
"""
import re

FORBIDDEN_TOPICS = ("melyron", "ميلرون", "automl-agent")
COMMITMENT_PATTERNS = (
    r"\b(price|cost|quote|discount|deadline|deliver(y|ed)? by|accept(ed)? (the )?(project|job))\b",
    r"(سعر|تكلفة|خصم|موعد التسليم|تقبل المشروع|قبول المشروع)",
)
INTAKE_INTENT = (
    r"\b(project|hire|hiring|consult|build|develop|job|work with|request|freelance)\b",
    r"(مشروع|توظيف|استشارة|اطلب|أطلب|طلب|تعاون|تطوير|بناء نظام|شغل)",
)
FIT_KEYWORDS = ("python", "fastapi", "ai", "ml", "llm", "rag", "machine learning",
                "backend", "api", "data", "ذكاء", "تعلم آلي", "بايثون", "بيانات")
URGENT_KEYWORDS = ("urgent", "asap", "immediately", "عاجل", "بأسرع", "فوراً", "فورا")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s-]{7,}\d")

INTAKE_FIELDS = ("name", "contact", "request_type", "description", "timeline")
QUESTIONS = {
    "ar": {
        "name": "تمام، بسجّل طلبك لإيبان. شو اسمك؟",
        "contact": "شو أفضل وسيلة تواصل معك (إيميل أو واتساب)؟",
        "request_type": "شو نوع الطلب: مشروع جديد، تطوير نظام قائم، استشارة، توظيف/تعاون، أو غيره؟",
        "description": "احكيلي باختصار عن الهدف أو المشكلة والمخرجات اللي بدك إياها.",
        "timeline": "شو الجدول الزمني التقريبي؟ (اختياري، اكتب «غير محدد» إن ما بتعرف)",
    },
    "en": {
        "name": "Great, I'll record your request for Eban. What's your name?",
        "contact": "What's the best way to reach you (email or WhatsApp)?",
        "request_type": "What type of request is it: new project, improving an existing system, consultation, hiring/collaboration, or other?",
        "description": "Briefly describe the goal or problem and the outcome you need.",
        "timeline": "What's your approximate timeline? (optional — write 'not sure' if unknown)",
    },
}
DISCLAIMER = {
    "ar": "أهلاً وسهلاً فيك، يسعدني أساعدك. أنا الوكيل الذكي لإيبان طبيل، مش إيبان نفسه؛ أخزّن محادثتنا وأرسل له تنبيهاً، وأركز معك على أهميات العمل لجمع طلبك بكفاءة، والمهندس الحقيقي إيبان سيتواصل معك في أقرب وقت بالقرار النهائي.",
    "en": "Welcome, glad you're here — happy to help. I'm Eban Tbail's AI agent, not Eban himself; I store our conversation and notify him, focus with you on the work essentials to collect your request efficiently, and the real engineer Eban will contact you as soon as possible with the final decision.",
}
# After this many visitor messages without a recorded request, steer the
# conversation back to the work essentials instead of chatting endlessly.
FOCUS_STEER_AFTER = 6
FOCUS_STEER = {
    "ar": "\n\nعشان ما نطوّل عليك، خلينا نركز على أهم شي: شو هدف مشروعك والنتيجة اللي بدك إياها؟ اكتب «بدي أطلب مشروع» وبجمع طلبك بكفاءة وبوصله لإيبان، وهو بيتواصل معك بأقرب وقت.",
    "en": "\n\nSo we don't keep you chatting forever, let's focus on what matters most: what's your project goal and the outcome you need? Write 'I want to request a project' and I'll collect it efficiently for Eban, who will contact you as soon as possible.",
}


def detect_language(text: str, fallback: str = "ar") -> str:
    return "ar" if re.search(r"[\u0600-\u06FF]", text or "") else ("en" if (text or "").strip() else fallback)


def is_forbidden(text: str) -> bool:
    low = (text or "").casefold()
    return any(topic in low for topic in FORBIDDEN_TOPICS)


def asks_commitment(text: str) -> bool:
    return any(re.search(p, text or "", re.IGNORECASE) for p in COMMITMENT_PATTERNS)


def normalize_text(text: str) -> str:
    value = (text or "").casefold()
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ؤ", "و").replace("ئ", "ي").replace("ى", "ي").replace("ة", "ه")
    value = re.sub(r"[^\w\u0600-\u06FF]+", " ", value.replace("،", " ").replace("؟", " ").replace("؛", " "))
    return re.sub(r"\s+", " ", value).strip()


def wants_intake(text: str) -> bool:
    normalized = normalize_text(text)
    if re.search(r"\b(not ready|not yet|no need|don t need|do not need)\b", normalized):
        return False
    if any(phrase in normalized for phrase in ("مش جاهز", "مو جاهز", "لسا ما", "ما بدي اوظف", "لا اريد التوظيف")):
        return False
    # Questions about existing work are answered from content, not intake.
    if re.search(r"^(what|which|show|tell me about)\b.*\b(build|built|project|projects|work)\b", normalized):
        return False
    if re.search(r"^(شو|ما|ماذا|اعرض|وريني)\b.*(مشروع|مشاريع|عملته|بني|اعمال)", normalized) and not any(
            phrase in normalized for phrase in ("بدي اطلب", "اريد اطلب", "عندي مشروع", "بدي مشروع")):
        return False
    return any(re.search(p, text or "", re.IGNORECASE) for p in INTAKE_INTENT)


def is_cancel(text: str) -> bool:
    return normalize_text(text) in {"cancel", "stop", "never mind", "الغاء", "الغي", "وقف", "بطلت", "خلص الغي"}


def is_question(text: str) -> bool:
    value = (text or "").strip()
    normalized = normalize_text(value)
    return value.endswith(("?", "؟")) or bool(re.match(
        r"^(what|which|how|when|where|who|why|can|could|do|does|is|are|شو|ما|ماذا|كيف|متى|وين|من|ليش|هل|بتقدر|تقدر)\b",
        normalized))


def valid_contact(text: str) -> bool:
    value = (text or "").strip()
    if EMAIL_RE.fullmatch(value):
        return True
    digits = re.sub(r"\D", "", value)
    return bool(PHONE_RE.fullmatch(value)) and 8 <= len(digits) <= 15


FIELD_ALIASES = {
    "name": "name", "الاسم": "name", "contact": "contact", "التواصل": "contact",
    "request type": "request_type", "type": "request_type", "النوع": "request_type",
    "description": "description", "الوصف": "description",
    "timeline": "timeline", "الجدول الزمني": "timeline", "الموعد": "timeline",
}


def parse_field_edit(text: str) -> tuple[str, str] | None:
    match = re.match(r"^\s*(?:edit|change|عدل|عدّل|غير|غيّر)\s+(.+?)\s*[:：]\s*(.+)$",
                     text or "", re.IGNORECASE)
    if not match:
        return None
    field = FIELD_ALIASES.get(normalize_text(match.group(1)))
    value = match.group(2).strip()
    return (field, value) if field and value else None


def commitment_reply(lang: str) -> str:
    return ("ما بقدر أحدد سعر أو موعد أو قبول باسم إيبان. بستلم تفاصيل طلبك وهو بيراجعه وبيرد عليك بنفسه."
            if lang == "ar" else
            "I can't set a price, deadline, or acceptance on Eban's behalf. I'll record your request and he will review it and reply himself.")


def forbidden_reply(lang: str) -> str:
    return ("ما عندي معلومات منشورة عن هاد الموضوع. بقدر أساعدك بمشاريع وخدمات إيبان المنشورة أو أستلم طلبك."
            if lang == "ar" else
            "I don't have published information about that. I can help with Eban's published projects and services, or record your request.")


def next_intake_field(data: dict) -> str | None:
    for field in INTAKE_FIELDS:
        if not str(data.get(field) or "").strip():
            return field
    return None


def summary_text(data: dict, lang: str) -> str:
    if lang == "ar":
        return (f"هذا ما فهمته:\nالاسم: {data.get('name','')}\nالتواصل: {data.get('contact','')}\n"
                f"النوع: {data.get('request_type','')}\nالوصف: {data.get('description','')}\n"
                f"الجدول الزمني: {data.get('timeline','')}\nهل أرسله لإيبان؟ (نعم/لا، أو عدّل حقل: قيمة)")
    return (f"Here's what I understood:\nName: {data.get('name','')}\nContact: {data.get('contact','')}\n"
            f"Type: {data.get('request_type','')}\nDescription: {data.get('description','')}\n"
            f"Timeline: {data.get('timeline','')}\nShall I send it to Eban? (yes/no, or edit field: value)")


def confirmation(text: str) -> str:
    normalized = normalize_text(text)
    if normalized in {"yes", "y", "ok", "confirm", "send", "نعم", "اه", "ايوه", "تمام", "ارسل", "ابعت"}:
        return "yes"
    if normalized in {"no", "n", "cancel", "لا", "لا شكرا", "الغاء"}:
        return "no"
    return "unclear"


def is_confirmation(text: str) -> bool:
    return confirmation(text) == "yes"


def _keyword_present(blob: str, keyword: str) -> bool:
    if re.fullmatch(r"[a-z0-9 ]+", keyword):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", blob))
    return keyword in blob


def classify(data: dict) -> dict:
    blob = " ".join(str(data.get(k) or "") for k in ("request_type", "description", "timeline")).casefold()
    fit = "in_scope" if any(_keyword_present(blob, k) for k in FIT_KEYWORDS) else "review"
    normalized = normalize_text(blob)
    negated_urgency = bool(re.search(r"\b(not|no|never|non)\s+(urgent|asap|immediate)\b", normalized)) or any(
        phrase in normalized for phrase in ("مش عاجل", "مو عاجل", "ليس عاجل", "غير عاجل"))
    urgent = (not negated_urgency) and any(_keyword_present(blob, k) for k in URGENT_KEYWORDS)
    complete = all(str(data.get(f) or "").strip() for f in INTAKE_FIELDS)
    contact_ok = bool(EMAIL_RE.search(str(data.get("contact") or "")) or PHONE_RE.search(str(data.get("contact") or "")))
    priority = "urgent" if urgent else ("high" if fit == "in_scope" and complete else "normal")
    seriousness = "complete" if complete and contact_ok else "partial"
    return {"priority": priority, "fit": fit, "seriousness": seriousness}


def draft_reply(data: dict, lang: str) -> str:
    name = data.get("name") or ""
    if lang == "ar":
        return (f"مرحباً {name}، شكراً لتواصلك. راجعت طلبك بخصوص «{data.get('request_type','')}» "
                "وسأرد عليك بالتفاصيل والخطوات التالية بعد مراجعة النطاق. — مسودة للمراجعة، لا تُرسل تلقائياً")
    return (f"Hi {name}, thanks for reaching out. I've reviewed your {data.get('request_type','')} request "
            "and will reply with details and next steps after reviewing the scope. — draft only, not auto-sent")


def knowledge_answer(db, text: str, lang: str) -> str | None:
    """Answer from published content only; None when nothing matches."""
    from app.models import Profile, Project, Skill, Experience
    low = (text or "").casefold()
    words = {w for w in re.findall(r"[\w\u0600-\u06FF]+", low) if len(w) > 2}
    if any(k in low for k in ("service", "خدمات", "مهارات", "skills", "تقنيات")):
        skills = db.query(Skill).filter(Skill.is_visible.is_(True), Skill.deleted_at.is_(None)).limit(12).all()
        if skills:
            names = ", ".join((s.name_ar or s.name) if lang == "ar" else s.name for s in skills)
            return (f"مهارات إيبان المنشورة: {names}. وإذا عندك مشروع، بقدر أستلم طلبك وأوصله إله."
                    if lang == "ar" else f"Eban's published skills: {names}. If you have a project, I can record your request for him.")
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
        return head + "\n" + "\n".join(lines)
    if any(k in low for k in ("who", "about", "من هو", "عنه", "خبرة", "experience")):
        profile = db.query(Profile).first()
        if profile:
            bio = (profile.bio_ar or profile.bio or profile.professional_summary_ar or profile.professional_summary) if lang == "ar" \
                else (profile.bio or profile.professional_summary)
            if bio:
                return bio
        exp = db.query(Experience).filter(Experience.is_visible.is_(True), Experience.deleted_at.is_(None)).limit(3).all()
        if exp:
            return "; ".join(f"{e.role} @ {e.organization}" for e in exp)
    return None
