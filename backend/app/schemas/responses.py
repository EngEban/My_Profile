"""Typed API response contracts.

The CMS serializers intentionally return resource-specific columns, so content
records allow additional fields while the stable envelope and commonly used
fields are explicit in OpenAPI and in the generated TypeScript contract.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class MessageResponse(ContractModel):
    message: str


class AdminSummary(ContractModel):
    id: int
    email: str


class LoginResponse(MessageResponse):
    admin: AdminSummary


class AdminMeResponse(AdminSummary):
    last_login_at: datetime | None = None
    mfa_enabled: bool = False


class MfaSetupResponse(MessageResponse):
    secret: str
    provisioning_uri: str


class GalleryMedia(ContractModel):
    id: int
    url: str
    filename: str
    alt_text: str = ""
    srcset: str = ""
    width: int | None = None
    height: int | None = None


class ContentRecordResponse(ContractModel):
    id: int | None = None
    slug: str | None = None
    title: str | None = None
    title_ar: str | None = None
    name: str | None = None
    name_ar: str | None = None
    role: str | None = None
    role_ar: str | None = None
    status: str | None = None
    category: str | None = None
    excerpt: str | None = None
    excerpt_ar: str | None = None
    description: str | None = None
    description_ar: str | None = None
    abstract: str | None = None
    abstract_ar: str | None = None
    cover_media: str | None = None
    cover_media_alt: str | None = None
    cover_media_srcset: str | None = None
    cover_media_width: int | None = None
    cover_media_height: int | None = None
    gallery_media: list[GalleryMedia] = []
    video_media: str | None = None
    technologies: list[str] = []
    tags: list[str] = []
    created_at: str | None = None
    updated_at: str | None = None
    deleted_at: str | None = None


class ProfileResponse(ContentRecordResponse):
    display_name: str | None = None
    display_name_ar: str | None = None
    professional_title: str | None = None
    professional_title_ar: str | None = None
    headline: str | None = None
    headline_ar: str | None = None
    bio: str | None = None
    bio_ar: str | None = None
    about: str | None = None
    about_ar: str | None = None
    professional_summary: str | None = None
    professional_summary_ar: str | None = None
    location: str | None = None
    location_ar: str | None = None
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None
    avatar_srcset: str | None = None
    cv: str | None = None
    avatar_media_id: int | None = None
    cv_media_id: int | None = None
    interests: list[str] = []
    interests_ar: list[str] = []
    career_goals: list[str] = []
    career_goals_ar: list[str] = []
    social_links: list[dict[str, Any]] = []
    homepage_sections: dict[str, bool] = {}


class AdminPageResponse(ContractModel):
    items: list[ContentRecordResponse]
    total: int
    page: int
    page_size: int


class PublicPageResponse(AdminPageResponse):
    categories: list[str] = []


class NavigationResponse(ContractModel):
    items: list[ContentRecordResponse]
    total: int


class GeneralSettingsResponse(ContractModel):
    website_title: str | None = None
    website_description: str | None = None
    default_language: str | None = None
    allow_arabic: bool | None = None
    footer_text: str | None = None


class SeoSettingsResponse(ContractModel):
    title: str | None = None
    description: str | None = None
    canonical_url: str | None = None


class SettingsResponse(ContractModel):
    general: GeneralSettingsResponse | None = None
    seo: SeoSettingsResponse | None = None


class DashboardCounts(ContractModel):
    projects: int
    published_projects: int
    draft_projects: int
    articles: int
    published_articles: int
    research: int
    messages: int
    unread_messages: int
    media: int
    pages: int
    published_pages: int
    navigation_pages: int
    skills: int = 0
    experience: int = 0
    education: int = 0
    certifications: int = 0
    archived_projects: int = 0
    archived_articles: int = 0
    agent_leads: int = 0
    agent_sessions: int = 0


class ProfileCheck(ContractModel):
    key: str
    label: str
    complete: bool


class ProfileCompletion(ContractModel):
    completed: int
    total: int
    percentage: int
    checks: list[ProfileCheck]


class ActivityRecord(ContractModel):
    id: int
    action: str
    entity_type: str
    entity_id: int | None = None
    description: str = ""
    created_at: str | None = None


class DashboardResponse(ContractModel):
    counts: DashboardCounts
    profile_completion: ProfileCompletion
    recent_activities: list[ActivityRecord]
    recent_projects: list[ContentRecordResponse]
    recent_articles: list[ContentRecordResponse]


class ActivityPageResponse(ContractModel):
    items: list[ActivityRecord]
    total: int
    page: int
    page_size: int


class RevisionRecord(ContractModel):
    id: int
    entity_type: str
    entity_id: int
    action: str
    created_at: str | None = None
    snapshot: dict[str, Any] = {}


class RevisionPageResponse(ContractModel):
    items: list[RevisionRecord]
    total: int
    page: int
    page_size: int


class MediaVariant(ContractModel):
    url: str
    width: int


class MediaRecordResponse(ContractModel):
    id: int
    filename: str
    stored_name: str
    url: str
    mime_type: str
    size_bytes: int
    alt_text: str | None = None
    width: int | None = None
    height: int | None = None
    variants: list[MediaVariant] = []
    created_at: str | None = None
    updated_at: str | None = None


class MediaPageResponse(ContractModel):
    items: list[MediaRecordResponse]
    total: int
    page: int
    page_size: int


class AgentSessionResponse(ContractModel):
    session_token: str
    language: str
    greeting: str
    llm_enabled: bool
    greeting_message_id: int
    suggestions: list[str] = []


class AgentMessageRecord(ContractModel):
    id: int
    role: str
    content: str
    channel: str
    created_at: str | None = None


class AgentPollResponse(ContractModel):
    mode: str
    language: str
    items: list[AgentMessageRecord]


class AgentMessageResponse(ContractModel):
    reply: str | None = None
    language: str
    lead_created: bool
    mode: str
    visitor_message_id: int
    reply_message_id: int | None = None
    duplicate: bool = False
    superseded: bool = False


class AgentLeadRecord(ContractModel):
    id: int
    session_id: int | None = None
    name: str = ""
    contact: str = ""
    request_type: str = ""
    description: str = ""
    timeline: str = ""
    summary: str = ""
    priority: str = "normal"
    fit: str = "review"
    seriousness: str = "partial"
    status: str = "new"
    draft_reply: str = ""
    created_at: str | None = None


class AgentLeadPageResponse(ContractModel):
    items: list[AgentLeadRecord]
    total: int
    page: int
    page_size: int


class AgentSessionSummary(ContractModel):
    id: int
    language: str
    mode: str
    created_at: str | None = None
    updated_at: str | None = None
    unread_count: int = 0
    last_message: AgentMessageRecord | None = None


class AgentSessionsResponse(ContractModel):
    items: list[AgentSessionSummary]
    total: int = 0
    total_unread: int = 0
    page: int = 1
    page_size: int = 100


class AgentTranscriptSession(ContractModel):
    id: int
    language: str
    mode: str


class AgentTranscriptResponse(ContractModel):
    session: AgentTranscriptSession
    items: list[AgentMessageRecord]
    total: int
    has_more: bool
    next_after_id: int


class AgentTransitionResponse(ContractModel):
    id: int
    mode: str
    message_id: int | None = None


class HealthResponse(ContractModel):
    status: str
    schema_: str | None = Field(default=None, alias="schema")


class RootResponse(ContractModel):
    name: str
    health: str
