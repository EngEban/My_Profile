"""Intake flow data, intent detection, summaries, and lead classification."""
import re

from app.services.agent_text import EMAIL_RE, PHONE_RE, normalize_text


INTAKE_INTENT = (
    r"\b(project|hire|hiring|consult|build|develop|job|work with|request|freelance)\b",
    r"(مشروع|توظيف|استشارة|اطلب|أطلب|طلب|تعاون|تطوير|بناء نظام|شغل)",
)


FIT_KEYWORDS = ("python", "fastapi", "ai", "ml", "llm", "rag", "machine learning",
                "backend", "api", "data", "ذكاء", "تعلم آلي", "بايثون", "بيانات")


URGENT_KEYWORDS = ("urgent", "asap", "immediately", "عاجل", "بأسرع", "فوراً", "فورا")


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


FOCUS_STEER_AFTER = 6


FOCUS_STEER = {
    "ar": "\n\nعشان ما نطوّل عليك، خلينا نركز على أهم شي: شو هدف مشروعك والنتيجة اللي بدك إياها؟ اكتب «بدي أطلب مشروع» وبجمع طلبك بكفاءة وبوصله لإيبان، وهو بيتواصل معك بأقرب وقت.",
    "en": "\n\nSo we don't keep you chatting forever, let's focus on what matters most: what's your project goal and the outcome you need? Write 'I want to request a project' and I'll collect it efficiently for Eban, who will contact you as soon as possible.",
}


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
    seriousness = ("complete" if complete and contact_ok
                   and not data.get("_partial_fields") else "partial")
    return {"priority": priority, "fit": fit, "seriousness": seriousness}


def draft_reply(data: dict, lang: str) -> str:
    name = data.get("name") or ""
    if lang == "ar":
        return (f"مرحباً {name}، شكراً لتواصلك. راجعت طلبك بخصوص «{data.get('request_type','')}» "
                "وسأرد عليك بالتفاصيل والخطوات التالية بعد مراجعة النطاق. — مسودة للمراجعة، لا تُرسل تلقائياً")
    return (f"Hi {name}, thanks for reaching out. I've reviewed your {data.get('request_type','')} request "
            "and will reply with details and next steps after reviewing the scope. — draft only, not auto-sent")
