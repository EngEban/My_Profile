"""Backwards-compatible facade for the profile-agent service modules.

New code should import the focused module it needs (agent_text,
agent_intake, or agent_knowledge); existing callers keep working here.
"""
from app.services.agent_intake import (  # noqa: F401
    DISCLAIMER,
    FIT_KEYWORDS,
    FOCUS_STEER,
    FOCUS_STEER_AFTER,
    INTAKE_FIELDS,
    INTAKE_INTENT,
    INTAKE_OFFER,
    QUESTIONS,
    URGENT_KEYWORDS,
    _keyword_present,
    classify,
    commitment_reply,
    draft_reply,
    forbidden_reply,
    might_want_intake,
    next_intake_field,
    summary_text,
    wants_intake,
)
from app.services.agent_knowledge import knowledge_answer  # noqa: F401
from app.services.agent_text import (  # noqa: F401
    COMMITMENT_PATTERNS,
    EMAIL_RE,
    FIELD_ALIASES,
    PHONE_RE,
    asks_commitment,
    confirmation,
    detect_language,
    extract_contact,
    is_cancel,
    is_confirmation,
    is_forbidden,
    is_question,
    normalize_text,
    parse_field_edit,
    valid_contact,
)
