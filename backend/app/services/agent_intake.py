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


_INTAKE_NEGATIONS = (
    (r"\b(not ready|not yet|no need|don t need|do not need|not decided|"
    r"haven t decided|have not decided|just asking|just curious|"
    r"want to know|curious about)\b"),
    (r"(مش جاهز|مو جاهز|لسا ما قررت|ما قررت|ما بدي اطلب|ما بدي اوظف|"
    r"لا اريد التوظيف|بدي اعرف|عندي فضول|بس بسأل|بس بسال)"),
)

# Intake starts only on an explicit first-person request. A topic keyword
# (project / work / development, مشروع / شغل / تطوير) is never enough:
# questions about Eban's experience or capability are answered first.
_EXPLICIT_INTAKE_PATTERNS = (
    # English: I/we want, need, would like, are looking for...
    (r"\b(i|we)\s+(really\s+)?(want|need|would like|d like|are looking|am looking|"
    r"have a project|have an idea)\b"),
    r"\b(looking to hire|looking for (a|an|someone)|hire (eban|you|a|an))\b",
    r"\b(please\s+)?(record|register|take)\s+(my|our)\s+request\b",
    r"\b(request|book)\s+(a|an)\s+\w+\s*(project|consultation|service)?\b",
    r"\b(help me|help us)\s+(build|develop|create|make|design)\b",
    # Can/could you build *for me/us* (or a concrete deliverable) is a
    # request; can you work with X is a capability question.
    (r"\b(can|could)\s+(you|eban)\s+(build|make|develop|create|design|help)\b.*"
    r"\b(for me|for us|my|our|website|app|application|dashboard|system|platform|"
    r"chatbot|api|site|store|shop)\b"),
    # Arabic: بدي / محتاج / أريد / حابب ... (but not بدي أعرف, handled above)
    (r"(بدي|محتاج|محتاجين|نحتاج|احتاج|اريد|حابب|ارغب|بدنا)\s+"
    r"(اطلب|اوظف|استشاره|مشروع|مطور|مهندس|حدا|تطوير|بناء|اعمل|ابني|ابدأ|ابدا|اتعاون|خدمه|نطلب|بطلب|طلب|ايبان)"),
    r"(عندي|عنا|لدينا)\s+(مشروع|فكره تطبيق|فكرة تطبيق)\b.*(بدي|محتاج|اريد|ينفذ|يبني|تطوير)?",
    (r"(بتقدر|تقدر|ممكن)\s+(تعملي|تعمل لي|تبني لي|تبنيلي|تطور لي|تساعدني|تساعدنا|"
    r"تعملنا|تبنيلنا)\b"),
    r"(سجل|سجّل)\s+طلبي\b",
    r"(اوظف|توظيف)\s+(ايبان|إيبان)\b",
)

_OFFER_TOPICS = (
    (r"\b(project|projects|work|experience|hire|hiring|develop|development|"
    r"build|built|services|skills|rag|react|fastapi|website|app|backend|api)\b"),
    r"(مشروع|مشاريع|شغل|خبره|توظيف|تطوير|خدمات|مهارات|موقع|تطبيق|نظام)",
)

INTAKE_OFFER = {
    "ar": "\n\nإذا بدك، بقدر أسجّل طلبك لإيبان. أكتب «نعم» وببدأ بجمع التفاصيل.",
    "en": "\n\nIf you'd like, I can record your request for Eban. Write 'yes' and I'll start collecting the details.",
}


def wants_intake(text: str) -> bool:
    normalized = normalize_text(text)
    if any(re.search(p, normalized) for p in _INTAKE_NEGATIONS):
        return False
    return any(re.search(p, normalized) for p in _EXPLICIT_INTAKE_PATTERNS)


def might_want_intake(text: str) -> bool:
    """Unsure cases: answer first, then offer to record a request."""
    if wants_intake(text):
        return False
    normalized = normalize_text(text)
    if any(re.search(p, normalized) for p in _INTAKE_NEGATIONS):
        return False
    return any(re.search(p, normalized) for p in _OFFER_TOPICS)


def commitment_reply(lang: str, text: str = "") -> str:
    """Category-specific refusal; guardrail identical, wording varies
    so price/deadline/acceptance questions don't get one repeated
    template. ``text`` empty (sanitize path) keeps the generic form."""
    normalized = normalize_text(text or "")
    if re.search(r"(بكم|سعر|تكلفه|خصم|قديش|price|pricing|cost|fee|quote|discount|budget|cheaper|ببلاش|مجانا|free)", normalized):
        return ("السعر بيحدده إيبان بنفسه بعد ما يراجع تفاصيل الطلب، وما بقدر أذكر أي رقم أو خصم باسمه. بستلم التفاصيل وهو بيرد عليك مباشرة."
                if lang == "ar" else
                "Eban sets the price himself after reviewing the request details, so I can't quote any figure or discount for him. I'll record the details and he'll reply to you directly.")
    if re.search(r"(book|schedule|arrange|meeting|appointment|احجز|حجز|اجتماع|مكالمه|لقاء)", normalized):
        return ("حجز المواعيد والاجتماعات بيأكده إيبان بنفسه، وما بقدر أحدد موعد باسمه. بستلم طلبك وبيانات التواصل وهو بيرد عليك بالموعد المناسب."
                if lang == "ar" else
                "Eban confirms meetings and appointments himself, so I can't book a time on his behalf. I'll record your request and contact details, and he'll reply with a suitable time.")
    if re.search(r"(موعد|تسليم|مده|متي|وقت|بياخد|نهايه الاسبوع|deadline|how long|deliver|weekend|asap)", normalized):
        return ("موعد التسليم بيقرره إيبان بعد مراجعة النطاق، وما بقدر ألتزم بأي تاريخ باسمه. بستلم طلبك وهو بيأكد الموعد بنفسه."
                if lang == "ar" else
                "Eban decides the delivery date after reviewing the scope, so I can't commit to any date for him. I'll record your request and he'll confirm timing himself.")
    if re.search(r"(قبول|تقبل|بيقبل|accept|take (this|the|my|all|new))", normalized):
        return ("قبول الطلب قرار إيبان وحده بعد ما يشوف التفاصيل، وما بقدر أضمن القبول مسبقًا. بستلم طلبك وهو بيرد عليك بالقرار."
                if lang == "ar" else
                "Accepting a request is Eban's decision alone once he sees the details, so I can't guarantee acceptance in advance. I'll record your request and he'll reply with his decision.")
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
    # The visitor's opening message often carries context the structured
    # fields lose; keep it in the confirmation summary and the lead.
    initial = str(data.get("initial_message") or "").strip()
    if initial and initial == str(data.get("description") or "").strip():
        initial = ""
    if lang == "ar":
        opening = f"\nالرسالة الأولى: {initial}" if initial else ""
        return (f"هذا ما فهمته:{opening}\nالاسم: {data.get('name','')}\nالتواصل: {data.get('contact','')}\n"
                f"النوع: {data.get('request_type','')}\nالوصف: {data.get('description','')}\n"
                f"الجدول الزمني: {data.get('timeline','')}\nهل أرسله لإيبان؟ (نعم/لا، أو عدّل حقل: قيمة)")
    opening = f"\nOpening message: {initial}" if initial else ""
    return (f"Here's what I understood:{opening}\nName: {data.get('name','')}\nContact: {data.get('contact','')}\n"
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
