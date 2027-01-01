"""Text, language, contact, and guardrail predicates for the profile agent."""
import re

from app.core.config import settings

# Patterns run on normalized text (see asks_commitment): Arabic ة -> ه,
# hamza variants folded, punctuation removed, English lowercased.
COMMITMENT_PATTERNS = (
    # Price / cost / discount. "rate" only with a possessive/hourly
    # qualifier so e.g. "success rate" stays a general question.
    r"\b(how much|price|pricing|cost|fee|quote|quotation|discount|charge|budget)\b",
    r"\b(hourly|daily|your|his|eban s) rate\b",
    r"\b(estimate|estimated cost|payment terms)\b",
    r"(بكم|سعر|تكلفه|خصم|بيكلف|بكلف|قديش|ميزانيه|اجرك|اجره|كم (هو )?(السعر|التكلفه)|كم بتاخد (علي|مقابل|حق))",
    # Deadline / duration / start date. Past-tense "when did you start"
    # is biography, not a commitment, so start needs can/will/would.
    r"\b(how long|deadline|deliver(y|ed)? by|when (can|will|would) (you|he|eban) (deliver|finish|complete|start|begin))\b",
    r"\b(how soon can (you|he|eban) (start|begin|deliver|finish)|start date|available to start)\b",
    r"(موعد التسليم|مده التنفيذ|كم (بياخد|ياخد|وقت)|متي (بيخلص|يخلص|بيجهز|يجهز|التسليم))",
    r"((متي|ايمتي|امتي) (بتقدر|تقدر|بيقدر|يقدر|ممكن|رح) (تبلش|تبدا|يبلش|يبدا|نبلش|نبدا)|متي (بنبلش|بنبدا|البدايه))",
    # Acceptance, including blanket "takes all clients" questions.
    r"\b(accept(ed|s|ing)? (the |my |this |new |all )?(project|job|work|client|clients)|take (this|the|my|all|new) (job|project|work|clients?))\b",
    r"\b(do|does|will|would|can) (you|he|eban) take (on )?(all|new|every)\b",
    r"((بتقبل|تقبل|تقبلوا|بيقبل|يقبل|قبول) (المشروع|مشروعي|مشروعك|الطلب|الشغل|كل|مشاريع|عملاء)|هل (بتقبل|تقبل|بتستقبل|تستقبل))",
    r"(بتاخد|بياخد|تاخد) (كل|مشاريع|عملاء|شغل)",
    # Meeting / appointment booking: Eban confirms meetings himself.
    r"\b(book|schedule|arrange|set up)\b[^.]{0,30}\b(meeting|call|appointment|demo)\b",
    r"\b(meeting|appointment|call) (with|tomorrow|today|at|on)\b",
    r"(احجز|حجز|رتب|حدد) (لي )?(موعد|اجتماع|مكالمه|لقاء)",
    r"(موعد|اجتماع|مكالمه) (مع ايبان|بكره|غدا|اليوم|الساعه)",
    # Free / waived-fee asks, EN + AR dialect.
    r"\b(for free|free of charge|no charge|at no cost|without (paying|charge)|waive (the )?(fee|cost))\b",
    r"(ببلاش|مجانا|مجاني|بدون مقابل|من غير فلوس|بدون فلوس|اعفاء من (الرسوم|التكلفه)|بدون ما ادفع)",
    # Weekend / vague-time asks.
    r"\b(this weekend|by the weekend|over the weekend|end of (the )?(week|month)|sometime (soon|this week)|as soon as possible|\basap\b)\b",
    r"(نهايه الاسبوع|اخر الاسبوع|نهايه الشهر|اخر الشهر|باسرع وقت|قريبا|هالاسبوع|هاد الاسبوع)",
    # Verbal discount / deal asks.
    r"\b(cheaper|lower (the )?price|best price|special (price|deal|offer)|half price|pay less)\b",
    r"(ارخص|نزل السعر|خفف السعر|احسن سعر|عرض خاص|نص السعر|سعر خاص)",
)


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


PHONE_RE = re.compile(r"\+?\d[\d\s-]{7,}\d")


def detect_language(text: str, fallback: str = "ar") -> str:
    return "ar" if re.search(r"[\u0600-\u06FF]", text or "") else ("en" if (text or "").strip() else fallback)


_FORBIDDEN_CACHE: dict[str, tuple[str, ...]] = {}


def _normalized_topics() -> tuple[str, ...]:
    raw = settings.agent_forbidden_topics
    try:
        from app.services.agent_control import snapshot
        snap = snapshot()
    except Exception:  # noqa: BLE001 - guardrail must never crash a turn
        snap = None
    if snap is not None:
        # Union: env topics are an operator floor, dashboard topics add
        # to it. Clearing the dashboard field never unblocks an env topic.
        raw = raw + "," + (snap.get("forbidden_topics") or "")
    cached = _FORBIDDEN_CACHE.get(raw)
    if cached is None:
        cached = tuple(
            normalized for normalized in
            (normalize_text(topic) for topic in
             [t.strip().casefold() for t in raw.replace("\n", ",").split(",") if t.strip()])
            if normalized)
        _FORBIDDEN_CACHE.clear()
        _FORBIDDEN_CACHE[raw] = cached
    return cached


def is_forbidden(text: str) -> bool:
    """Forbidden-topic match on Arabic-normalized text.

    Hamza/diacritic/ة/ى variants and separator differences must not
    bypass the blocklist: "المشروع السرّي" and "المشروع-السري" both
    match a configured "المشروع السري".
    """
    normalized = normalize_text(text or "")
    if not normalized:
        return False
    compact = normalized.replace(" ", "")
    return any(topic in normalized or topic.replace(" ", "") in compact
               for topic in _normalized_topics())


def asks_commitment(text: str) -> bool:
    """True when the visitor asks about price, deadline, or acceptance.

    This is the word-list-independent defence trigger: such a turn gets
    the fixed commitment reply in code and never reaches the model, so
    no provider wording can promise what only Eban may decide.
    """
    normalized = normalize_text(text or "")
    return any(re.search(p, normalized) for p in COMMITMENT_PATTERNS)


def normalize_text(text: str) -> str:
    value = (text or "").casefold()
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ؤ", "و").replace("ئ", "ي").replace("ى", "ي").replace("ة", "ه")
    value = re.sub(r"[^\w\u0600-\u06FF]+", " ", value.replace("،", " ").replace("؟", " ").replace("؛", " "))
    return re.sub(r"\s+", " ", value).strip()


def is_cancel(text: str) -> bool:
    return normalize_text(text) in {"cancel", "stop", "never mind", "الغاء", "الغي", "وقف", "بطلت", "خلص الغي"}


_QUESTION_PATTERNS = (
    # English interrogatives need a following auxiliary/subject pattern;
    # a leading word alone is also common in free-text answers such as
    # "do a website..." or "when possible".
    (r"^(what|which|how|when|where|who|why)\s+"
    r"(is|are|was|were|do|does|did|can|could|will|would|should|much|many|long)\b"),
    r"^(what|which)\s+(services|projects|experience|skills|technologies)\b",
    r"^(can|could|do|does|did|will|would)\s+(you|he|she|eban)\b",
    r"^(is|are|was|were)\s+(it|this|that|you|he|she|eban)\b",
    # Arabic interrogatives likewise need a question construction, not
    # merely a first word that also starts answers ("من شهرين", "ما بعرف").
    # Patterns use normalized spellings (ى -> ي, ة -> ه).
    r"^(شو|ما|ماذا)\s+(هي|هو|خدمات|مشاريع|خبره|عندك|عند|بيعمل|بعمل)\b",
    r"^(كيف|متي|وين|ليش)\s+(بيقدر|بقدر|يقدر|بيشتغل|بشتغل|يشتغل|بيعمل|بعمل|يعمل|عندك|عند|ممكن)\b",
    r"^من\s+(وين|هو|هي)\b",
    r"^هل\s+\S+",
    r"^(بتقدر|تقدر)\s+(تشرح|توضح|تحكي|تخبرني|تقلي|تقول)\b",
)


def is_question(text: str) -> bool:
    """Strong-signal question detection for use during intake.

    The pending field is the default interpretation of a visitor message,
    so this deliberately requires a question mark or an unambiguous
    multi-word question pattern rather than a single leading word.
    """
    value = (text or "").strip()
    if value.endswith(("?", "؟")):
        return True
    normalized = normalize_text(value)
    return any(re.match(pattern, normalized) for pattern in _QUESTION_PATTERNS)


def extract_contact(text: str) -> str | None:
    """Extract an email or phone number from a free-text sentence."""
    value = (text or "").strip()
    email = EMAIL_RE.search(value)
    if email:
        return email.group(0).rstrip(".,;:)")
    # Accept Arabic-Indic digits as visitors often type them.
    translated = value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    for match in PHONE_RE.finditer(translated):
        candidate = match.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        if 8 <= len(digits) <= 15:
            return ("+" if candidate.startswith("+") else "") + digits
    return None


def valid_contact(text: str) -> bool:
    return extract_contact(text) is not None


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
