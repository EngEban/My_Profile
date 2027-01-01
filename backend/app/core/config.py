from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "CHANGE-ME-TO-A-LONG-RANDOM-SECRET-KEY"
ENVIRONMENTS = {"development", "test", "staging", "production"}

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "Personal Portfolio CMS API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./portfolio.db"
    secret_key: str = DEFAULT_SECRET
    access_token_expire_minutes: int = 60 * 4
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 12
    max_video_upload_size_mb: int = 100
    admin_email: str | None = None
    admin_password: str | None = None
    public_site_url: str = "http://localhost:8080"
    trusted_proxy_ips: str = "127.0.0.1,::1"
    contact_retention_days: int = 365
    activity_retention_days: int = 365
    deleted_message_retention_days: int = 30
    retention_poll_seconds: int = 3600
    # Operational rows have no long-term value once their window passes.
    rate_limit_retention_days: int = 7
    outbox_retention_days: int = 30
    content_revision_retention_days: int = 365
    content_revision_max_per_entity: int = 50
    agent_llm_usage_retention_days: int = 90
    agent_control_revision_retention_days: int = 365
    # Pending outbox rows older than this expire and are scrubbed of
    # personal text instead of waiting forever for SMTP config.
    notification_outbox_pending_max_days: int = 7
    # Accepted leads are owner business records kept after the agent
    # session purge. 0 (default) keeps them until the owner deletes
    # them; set a positive value only as an explicit owner decision.
    accepted_lead_retention_days: int = 0
    # Optional contact-message email notification (SMTP). Disabled unless
    # SMTP_HOST and NOTIFY_EMAIL_TO are set by the operator; no defaults send mail.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True
    notify_email_to: str | None = None
    notification_outbox_poll_seconds: int = 5
    notification_outbox_max_attempts: int = 5
    # Profile agent: on by default, deterministic answers from published
    # content; no paid provider or secret required. Owner can disable.
    agent_enabled: bool = True
    agent_max_messages_per_session: int = 40
    agent_retention_days: int = 365
    agent_knowledge_path: str = "agent_knowledge/persona.json"
    agent_retrieval_limit: int = 6
    agent_message_ip_limit: int = 60
    agent_message_ip_window_seconds: int = 3600
    agent_message_session_limit: int = 20
    agent_message_session_window_seconds: int = 60
    agent_new_visitor_email_limit: int = 10
    agent_new_visitor_email_window_seconds: int = 3600
    # Comma-separated confidential topics, supplied only via environment.
    agent_forbidden_topics: str = ""
    # Optional OpenAI-compatible LLM. Off by default; enabling it is an
    # operator decision with their own key, model, and spending cap.
    agent_llm_enabled: bool = False
    agent_llm_base_url: str = "https://api.openai.com/v1"
    agent_llm_api_key: str | None = None
    agent_llm_model: str | None = None
    agent_llm_temperature: float = 0.4
    agent_llm_max_tokens: int = 600
    agent_llm_timeout_seconds: int = 10
    agent_llm_daily_call_cap: int = 200
    agent_llm_max_tool_rounds: int = 3
    # Dedicated secret encrypting dashboard-stored provider/SMTP keys
    # (Fernet). Required only when storing secrets from the dashboard;
    # rotating it makes stored secrets undecryptable (re-enter them).
    agent_secrets_key: str | None = None
    # SSRF opt-ins (operator-only): allow dashboard SMTP/provider hosts
    # on private networks (e.g. an internal relay / local model LAN).
    smtp_allow_internal_host: bool = False
    agent_allow_internal_provider_hosts: bool = False

    @field_validator(
        "admin_email", "admin_password", "smtp_host", "smtp_username",
        "smtp_password", "smtp_from", "notify_email_to", "agent_llm_api_key",
        "agent_llm_model", "agent_secrets_key", mode="before",
    )
    @classmethod
    def empty_optional_values_are_none(cls, value):
        """Compose passes optional variables as empty strings when unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ENVIRONMENTS:
            raise ValueError(f"ENVIRONMENT must be one of {sorted(ENVIRONMENTS)}")
        return value

    @field_validator("cookie_samesite")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be lax, strict or none")
        return value

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_expiry(cls, value: int) -> int:
        if not 5 <= value <= 60 * 12:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be between 5 and 720")
        return value

    @field_validator("agent_llm_base_url")
    @classmethod
    def validate_agent_llm_base_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("AGENT_LLM_BASE_URL must be an absolute http(s) URL")
        # The API key travels in the Authorization header: plain http is
        # only acceptable to a loopback provider (local model / tests).
        if parsed.scheme == "http" and (parsed.hostname or "") not in {
                "localhost", "127.0.0.1", "::1"}:
            raise ValueError(
                "AGENT_LLM_BASE_URL must use https (http is allowed only "
                "for localhost providers)")
        return value.strip().rstrip("/")

    @field_validator("agent_llm_temperature")
    @classmethod
    def validate_agent_llm_temperature(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("AGENT_LLM_TEMPERATURE must be between 0 and 1")
        return value

    @field_validator("agent_llm_timeout_seconds")
    @classmethod
    def validate_agent_llm_timeout(cls, value: int) -> int:
        # The browser client times out at 15s; the provider must finish first
        # so the deterministic fallback can still be returned in time.
        if not 1 <= value <= 12:
            raise ValueError("AGENT_LLM_TIMEOUT_SECONDS must be between 1 and 12")
        return value

    @field_validator("max_upload_size_mb", "max_video_upload_size_mb", "contact_retention_days", "activity_retention_days", "deleted_message_retention_days",
                     "retention_poll_seconds", "rate_limit_retention_days", "outbox_retention_days",
                     "content_revision_retention_days", "content_revision_max_per_entity",
                     "agent_llm_usage_retention_days", "smtp_port",
                     "agent_max_messages_per_session", "agent_retention_days", "agent_retrieval_limit",
                     "agent_llm_max_tokens", "agent_llm_timeout_seconds", "agent_llm_daily_call_cap",
                     "agent_llm_max_tool_rounds",
                     "notification_outbox_poll_seconds", "notification_outbox_max_attempts",
                     "agent_message_ip_limit", "agent_message_ip_window_seconds",
                     "agent_message_session_limit", "agent_message_session_window_seconds",
                     "agent_new_visitor_email_limit", "agent_new_visitor_email_window_seconds")
    @classmethod
    def validate_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Value must be positive")
        return value

    @field_validator("accepted_lead_retention_days")
    @classmethod
    def validate_accepted_lead_retention(cls, value: int) -> int:
        if value < 0:
            raise ValueError("ACCEPTED_LEAD_RETENTION_DAYS must be 0 (keep) or positive")
        return value

    @field_validator("admin_email")
    @classmethod
    def validate_admin_email(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip().lower()
            if len(value) > 255 or "@" not in value or " " in value:
                raise ValueError("ADMIN_EMAIL must be a valid email address of at most 255 characters")
        return value

    @field_validator("public_site_url")
    @classmethod
    def validate_public_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("PUBLIC_SITE_URL must be an absolute http(s) URL")
        return value.strip().rstrip("/")

    @field_validator("admin_password")
    @classmethod
    def validate_admin_password(cls, value: str | None) -> str | None:
        if value is not None and not 12 <= len(value) <= 256:
            raise ValueError("ADMIN_PASSWORD must be between 12 and 256 characters")
        return value

    @model_validator(mode="after")
    def validate_deployment(self):
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true when COOKIE_SAMESITE=none")
        if "*" in self.cors_origin_list and self.environment not in {"development", "test"}:
            raise ValueError("CORS_ORIGINS cannot contain a wildcard outside development")
        for origin in self.cors_origin_list:
            parsed = urlparse(origin)
            if origin != "*" and (parsed.scheme not in {"http", "https"} or not parsed.netloc):
                raise ValueError("Each CORS origin must be an absolute http(s) URL")
        if self.environment in {"staging", "production"}:
            if self.secret_key == DEFAULT_SECRET or self.secret_key.startswith("replace-with") or len(self.secret_key) < 32:
                raise ValueError("Set a unique SECRET_KEY of at least 32 characters outside development")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true outside development. Use HTTPS for admin sessions.")
            if urlparse(self.public_site_url).scheme != "https":
                raise ValueError("PUBLIC_SITE_URL must use https outside development")
        elif self.secret_key != DEFAULT_SECRET and len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return self

    @property
    def agent_forbidden_topic_list(self) -> list[str]:
        return [t.strip().casefold() for t in self.agent_forbidden_topics.split(",") if t.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
