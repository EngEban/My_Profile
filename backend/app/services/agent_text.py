"""Text, language, contact, and guardrail predicates for the profile agent."""
import re

from app.core.config import settings


COMMITMENT_PATTERNS = (
    r"\b(price|cost|quote|discount|deadline|deliver(y|ed)? by|accept(ed)? (the )?(project|job))\b",
    r"(سعر|تكلفة|خصم|موعد التسليم|تقبل المشروع|قبول المشروع)",
)


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


PHONE_RE = re.compile(r"\+?\d[\d\s-]{7,}\d")


def detect_language(text: str, fallback: str = "ar") -> str:
    return "ar" if re.search(r"[\u0600-\u06FF]", text or "") else ("en" if (text or "").strip() else fallback)


def is_forbidden(text: str) -> bool:
    low = (text or "").casefold()
    return any(topic in low for topic in settings.agent_forbidden_topic_list)


def asks_commitment(text: str) -> bool:
    return any(re.search(p, text or "", re.IGNORECASE) for p in COMMITMENT_PATTERNS)


def normalize_text(text: str) -> str:
    value = (text or "").casefold()
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ؤ", "و").replace("ئ", "ي").replace("ى", "ي").replace("ة", "ه")
    value = re.sub(r"[^\w\u0600-\u06FF]+", " ", value.replace("،", " ").replace("؟", " ").replace("؛", " "))
    return re.sub(r"\s+", " ", value).strip()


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


def confirmation(text: str) -> str:
    normalized = normalize_text(text)
    if normalized in {"yes", "y", "ok", "confirm", "send", "نعم", "اه", "ايوه", "تمام", "ارسل", "ابعت"}:
        return "yes"
    if normalized in {"no", "n", "cancel", "لا", "لا شكرا", "الغاء"}:
        return "no"
    return "unclear"


def is_confirmation(text: str) -> bool:
    return confirmation(text) == "yes"
