from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow():
    return datetime.now(UTC)


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class AdminUser(TimestampMixin, Base):
    __tablename__ = "admin_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(String(500))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mfa_last_used_step: Mapped[int | None] = mapped_column(Integer)


class MediaAsset(TimestampMixin, Base):
    __tablename__ = "media_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    url: Mapped[str] = mapped_column(String(600), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    variants: Mapped[list] = mapped_column(JSON, default=list, nullable=False)


class Profile(TimestampMixin, Base):
    __tablename__ = "profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Singleton guard: the one real profile carries singleton_key=1 and
    # the unique constraint makes a duplicate first-create race lose.
    # Legacy duplicate rows (if any) keep NULL, which unique allows.
    # server_default (not Python default) so an explicit NULL for a
    # legacy duplicate row is stored as NULL instead of becoming 1.
    singleton_key: Mapped[int | None] = mapped_column(Integer, unique=True, server_default="1")
    display_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    display_name_ar: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    professional_title: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    professional_title_ar: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    headline: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    headline_ar: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    bio_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    about: Mapped[str] = mapped_column(Text, default="", nullable=False)
    about_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    professional_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    professional_summary_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    location: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    location_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    avatar_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    cv_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    interests: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    interests_ar: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    career_goals: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    career_goals_ar: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    social_links: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    homepage_sections: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class Project(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (Index("ix_projects_status_featured", "status", "is_featured"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    title_ar: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    excerpt: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    excerpt_ar: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    problem: Mapped[str] = mapped_column(Text, default="", nullable=False)
    problem_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    solution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    solution_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    contribution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    contribution_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    architecture: Mapped[str] = mapped_column(Text, default="", nullable=False)
    architecture_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    engineering_decisions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    engineering_decisions_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    challenges: Mapped[str] = mapped_column(Text, default="", nullable=False)
    challenges_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    results: Mapped[str] = mapped_column(Text, default="", nullable=False)
    results_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    documentation_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    video_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    features: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    technologies: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="Other", nullable=False)
    github_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    live_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    project_status: Mapped[str] = mapped_column(String(80), default="Completed", nullable=False)
    start_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    completion_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cover_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    video_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    media_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    seo_title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    seo_description: Mapped[str] = mapped_column(String(500), default="", nullable=False)


class ResearchItem(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "research_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    title_ar: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    abstract: Mapped[str] = mapped_column(Text, default="", nullable=False)
    abstract_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    methodology: Mapped[str] = mapped_column(Text, default="", nullable=False)
    methodology_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    findings: Mapped[str] = mapped_column(Text, default="", nullable=False)
    findings_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="AI Research", nullable=False)
    technologies: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    references: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    related_project_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    paper_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    doi: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    publication_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    pdf_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    cover_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    seo_title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    seo_description: Mapped[str] = mapped_column(String(500), default="", nullable=False)


class Article(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "articles"
    __table_args__ = (Index("ix_articles_status_published", "status", "published_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    title_ar: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    excerpt: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    excerpt_ar: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    author: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="General", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    reading_time: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    published_at: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    pdf_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    cover_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    seo_title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    seo_description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    social_image_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))


class Skill(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "skills"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="Other", nullable=False)
    icon: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    proficiency: Mapped[int | None] = mapped_column(Integer)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Experience(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "experiences"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(180), nullable=False)
    role_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    organization: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    organization_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    end_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    location: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    location_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Education(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "education"
    id: Mapped[int] = mapped_column(primary_key=True)
    institution: Mapped[str] = mapped_column(String(180), nullable=False)
    institution_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    degree: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    degree_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    field_of_study: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    field_of_study_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    end_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Certification(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "certifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    issuer: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    issuer_ar: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    issue_date: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    credential_url: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ContactMessage(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "contact_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="unread", index=True, nullable=False)
    ip_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class WebsiteSetting(TimestampMixin, Base):
    __tablename__ = "website_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    value: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class CustomPage(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "custom_pages"
    __table_args__ = (Index("ix_custom_pages_status_navigation", "status", "show_in_navigation", "navigation_order"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    title_ar: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    excerpt: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    excerpt_ar: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    blocks: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    show_in_navigation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    navigation_label: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    navigation_label_ar: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    navigation_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    seo_title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    seo_description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    social_image_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))


class RateLimitHit(Base):
    __tablename__ = "rate_limit_hits"
    __table_args__ = (Index("ix_rate_limit_scope_key_created", "scope", "key_hash", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ContentRevision(Base):
    """Immutable snapshot taken before an update/delete so content can be restored."""
    __tablename__ = "content_revisions"
    __table_args__ = (Index("ix_content_revisions_entity", "entity_type", "entity_id", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AgentSession(TimestampMixin, Base):
    __tablename__ = "agent_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(5), default="ar", nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="agent", index=True, nullable=False)  # agent|owner|closed
    state: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # Compare-and-swap version for multi-worker state transitions.
    state_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_owner_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_last_read_message_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    owner_ack_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ip_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class AgentMessage(Base):
    __tablename__ = "agent_messages"
    __table_args__ = (
        Index("ix_agent_messages_session_created", "session_id", "created_at"),
        Index("uq_agent_messages_session_client_id", "session_id", "client_message_id",
              unique=True, sqlite_where=text("client_message_id IS NOT NULL"),
              postgresql_where=text("client_message_id IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("agent_sessions.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # visitor|agent|owner
    content: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(String(10), default="text", nullable=False)  # text|voice
    client_message_id: Mapped[str | None] = mapped_column(String(128))
    response_payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class NotificationOutbox(TimestampMixin, Base):
    """Durable email outbox; workers claim rows atomically before sending."""
    __tablename__ = "notification_outbox"
    __table_args__ = (Index("ix_notification_outbox_due", "status", "next_attempt_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reply_to: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lock_token: Mapped[str | None] = mapped_column(String(64))
    last_error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentLlmUsage(Base):
    __tablename__ = "agent_llm_usage"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # UTC YYYY-MM-DD
    calls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class AgentLead(TimestampMixin, Base):
    __tablename__ = "agent_leads"
    __table_args__ = (
        # Idempotency per intake, not per session: one session may
        # produce several leads over time (no unique session_id).
        Index("uq_agent_leads_session_intake", "session_id", "intake_key",
              unique=True, sqlite_where=text("intake_key IS NOT NULL"),
              postgresql_where=text("intake_key IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("agent_sessions.id", ondelete="SET NULL"), index=True)
    intake_key: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    contact: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    request_type: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    timeline: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="normal", index=True, nullable=False)
    fit: Mapped[str] = mapped_column(String(20), default="review", nullable=False)
    seriousness: Mapped[str] = mapped_column(String(20), default="partial", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="new", index=True, nullable=False)
    draft_reply: Mapped[str] = mapped_column(Text, default="", nullable=False)


class RetentionState(Base):
    """Singleton claim row so daily retention runs once across workers."""
    __tablename__ = "retention_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentControlSettings(TimestampMixin, Base):
    """Singleton dashboard control row for the profile agent.

    Knowledge mirrors the persona.json structure (owner/services/
    approved_facts/faq, EN+AR) so retrieval code is unchanged; the row
    is seeded from persona.json + env on first use.
    """
    __tablename__ = "agent_control_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    singleton_key: Mapped[int | None] = mapped_column(Integer, unique=True, server_default="1")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    knowledge: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    extra_instructions_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extra_instructions_ar: Mapped[str] = mapped_column(Text, default="", nullable=False)
    forbidden_topics: Mapped[str] = mapped_column(Text, default="", nullable=False)
    max_messages_per_session: Mapped[int] = mapped_column(Integer, default=40, nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    retrieval_limit: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    message_ip_limit: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    message_ip_window_seconds: Mapped[int] = mapped_column(Integer, default=3600, nullable=False)
    message_session_limit: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    message_session_window_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    new_visitor_email_limit: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    new_visitor_email_window_seconds: Mapped[int] = mapped_column(Integer, default=3600, nullable=False)
    llm_temperature: Mapped[float] = mapped_column(Float, default=0.4, nullable=False)
    llm_max_tokens: Mapped[int] = mapped_column(Integer, default=600, nullable=False)
    llm_timeout_seconds: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    llm_max_tool_rounds: Mapped[int] = mapped_column(Integer, default=3, nullable=False)


class AgentProvider(TimestampMixin, Base):
    """One LLM provider in the fallback chain; key stored encrypted."""
    __tablename__ = "agent_providers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    preset: Mapped[str] = mapped_column(String(40), default="custom", nullable=False)
    base_url: Mapped[str] = mapped_column(String(600), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    daily_cap: Mapped[int] = mapped_column(Integer, default=200, nullable=False)


class AgentProviderUsage(Base):
    __tablename__ = "agent_provider_usage"
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("agent_providers.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # UTC YYYY-MM-DD
    calls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class NotificationSettings(TimestampMixin, Base):
    """Singleton SMTP settings; password stored encrypted."""
    __tablename__ = "notification_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    singleton_key: Mapped[int | None] = mapped_column(Integer, unique=True, server_default="1")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    smtp_host: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    smtp_port: Mapped[int] = mapped_column(Integer, default=587, nullable=False)
    smtp_username: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    smtp_password_encrypted: Mapped[str | None] = mapped_column(Text)
    smtp_from: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    notify_email_to: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    smtp_use_tls: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # True once the owner saves from the dashboard: dashboard state then
    # wins over env fallback (disabled really means disabled).
    owner_configured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AgentControlRevision(Base):
    """Snapshot before a control-settings change (never contains secrets)."""
    __tablename__ = "agent_control_revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    section: Mapped[str] = mapped_column(String(40), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
