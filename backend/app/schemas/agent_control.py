"""Admin schemas for agent control. Secrets are write-only: request
models accept them, response models only expose a masked indicator."""
from pydantic import BaseModel, Field


class AgentSettingsInput(BaseModel):
    enabled: bool = True
    knowledge: dict = Field(default_factory=dict)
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
