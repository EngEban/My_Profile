"""Admin schemas for agent control. Secrets are write-only: request
models accept them, response models only expose a masked indicator."""
from pydantic import BaseModel, Field, field_validator


class AgentSettingsInput(BaseModel):
    enabled: bool = True
    knowledge: dict = Field(default_factory=dict)

    @field_validator("knowledge")
    @classmethod
    def _validate_knowledge(cls, value: dict) -> dict:
        """Reject malformed knowledge at save time, not mid-conversation."""
        if not isinstance(value, dict):
            raise ValueError("knowledge must be an object")
        owner = value.get("owner")
        if owner is not None and not isinstance(owner, dict):
            raise ValueError("knowledge.owner must be an object")
        for key in ("services", "approved_facts", "faq", "examples"):
            items = value.get(key)
            if items is None:
                continue
            if not isinstance(items, list) or any(
                    not isinstance(item, dict) for item in items):
                raise ValueError(f"knowledge.{key} must be a list of objects")
            for item in items:
                for field, field_value in item.items():
                    if field == "keywords":
                        if not isinstance(field_value, (list, tuple)) or any(
                                not isinstance(k, str) for k in field_value):
                            raise ValueError(
                                f"knowledge.{key}.keywords must be a list of strings")
                    elif not isinstance(field_value, (str, int, float, bool)):
                        raise ValueError(
                            f"knowledge.{key}.{field} must be a scalar value")
        return value
    extra_instructions_en: str = Field(default="", max_length=4000)
    extra_instructions_ar: str = Field(default="", max_length=4000)
    forbidden_topics: str = Field(default="", max_length=4000)
    max_messages_per_session: int = Field(default=40, ge=1, le=500)
    retention_days: int = Field(default=365, ge=1, le=3650)
    retrieval_limit: int = Field(default=6, ge=1, le=50)
    message_ip_limit: int = Field(default=60, ge=1, le=10000)
    message_ip_window_seconds: int = Field(default=3600, ge=10, le=86400)
    message_session_limit: int = Field(default=20, ge=1, le=1000)
    message_session_window_seconds: int = Field(default=60, ge=5, le=3600)
    new_visitor_email_limit: int = Field(default=10, ge=1, le=1000)
    new_visitor_email_window_seconds: int = Field(default=3600, ge=10, le=86400)
    llm_temperature: float = Field(default=0.4, ge=0, le=1)
    llm_max_tokens: int = Field(default=600, ge=16, le=8000)
    llm_timeout_seconds: int = Field(default=10, ge=1, le=12)
    llm_max_tool_rounds: int = Field(default=3, ge=1, le=8)


class AgentSettingsResponse(AgentSettingsInput):
    secrets_configured: bool = False
    updated_at: str | None = None


class ProviderInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    preset: str = Field(default="custom", max_length=40)
    base_url: str = Field(min_length=1, max_length=600)
    model: str = Field(min_length=1, max_length=200)
    # Write-only: omit/empty keeps the stored key on update.
    api_key: str | None = Field(default=None, max_length=500)
    priority: int = Field(default=100, ge=1, le=10000)
    enabled: bool = True
    daily_cap: int = Field(default=200, ge=1, le=100000)


class ProviderResponse(BaseModel):
    id: int
    name: str
    preset: str
    base_url: str
    model: str
    api_key_masked: str = ""
    has_api_key: bool = False
    priority: int
    enabled: bool
    daily_cap: int
    calls_today: int = 0
    tokens_today: int = 0


class ProviderListResponse(BaseModel):
    items: list[ProviderResponse]
    presets: list[dict]
    secrets_configured: bool = False


class NotificationSettingsInput(BaseModel):
    enabled: bool = False
    smtp_host: str = Field(default="", max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="", max_length=255)
    # Write-only: omit/empty keeps the stored password on update.
    smtp_password: str | None = Field(default=None, max_length=500)
    smtp_from: str = Field(default="", max_length=255)
    notify_email_to: str = Field(default="", max_length=255)
    smtp_use_tls: bool = True


class NotificationSettingsResponse(BaseModel):
    enabled: bool
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password_masked: str = ""
    has_smtp_password: bool = False
    smtp_from: str
    notify_email_to: str
    smtp_use_tls: bool
    secrets_configured: bool = False
    env_fallback_active: bool = False


class TestResultResponse(BaseModel):
    ok: bool
    detail: str


class RevisionItemResponse(BaseModel):
    id: int
    section: str
    snapshot: dict
    created_at: str | None = None
    restorable: bool = False


class RevisionListResponse(BaseModel):
    items: list[RevisionItemResponse]
    total: int
    page: int
    page_size: int


class RestoreRevisionResponse(BaseModel):
    ok: bool
    section: str
    settings: AgentSettingsResponse | None = None
    notifications: NotificationSettingsResponse | None = None
