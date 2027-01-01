import re
from datetime import date
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

SAFE_URL_SCHEMES = {"http", "https", "mailto", "tel"}

def validate_safe_url(value: str) -> str:
    """Allow only web/mail/phone links or local paths; block javascript:/data: etc."""
    value = (value or "").strip()
    if not value:
        return value
    if len(value) > 600:
        raise ValueError("URL must be at most 600 characters")
    if any(ord(ch) < 32 for ch in value):
        raise ValueError("URL contains control characters")
    if value.startswith("/") and not value.startswith("//"):
        return value
    parsed = urlparse(value)
    if parsed.scheme.lower() not in SAFE_URL_SCHEMES:
        raise ValueError("URL must use https, http, mailto, tel or a local path")
    if parsed.scheme.lower() in {"http", "https"} and not parsed.netloc:
        raise ValueError("URL must include a host")
    return value

VIDEO_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
               "youtube-nocookie.com", "www.youtube-nocookie.com",
               "vimeo.com", "www.vimeo.com", "player.vimeo.com"}

def validate_video_url(value: str) -> str:
    """Project videos are embeds only: YouTube/Vimeo https URLs, no uploads."""
    value = (value or "").strip()
    if not value:
        return value
    if len(value) > 600 or any(ord(ch) < 32 for ch in value):
        raise ValueError("Video URL must be at most 600 characters")
    parsed = urlparse(value)
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() not in VIDEO_HOSTS:
        raise ValueError("Video URL must be an https YouTube or Vimeo link")
    return value

def _validate_date(value: str, max_length: int = 30) -> str:
    value = (value or "").strip()
    if not value:
        return value
    # Columns are String(30)/String(40): an unbounded tail after the
    # YYYY-MM-DD prefix used to pass here and 500 on Postgres.
    if len(value) > max_length:
        raise ValueError(f"Date must be at most {max_length} characters")
    try:
        date.fromisoformat(value[:10])
    except ValueError as exc:
        raise ValueError("Date must use YYYY-MM-DD") from exc
    tail = value[10:]
    if tail and not re.fullmatch(r"[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?", tail):
        raise ValueError("Date must use YYYY-MM-DD")
    return value

class InputBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _bound_payload(self):
        for name, value in self.__dict__.items():
            if isinstance(value, str) and len(value) > 50000:
                raise ValueError(f"{name} must be at most 50000 characters")
            if isinstance(value, list):
                if len(value) > 200:
                    raise ValueError(f"{name} must contain at most 200 items")
                for item in value:
                    if isinstance(item, str) and len(item) > 2000:
                        raise ValueError(f"{name} items must be at most 2000 characters")
        return self

    @model_validator(mode="after")
    def _validate_urls_and_dates(self):
        if hasattr(self, "video_url"):
            self.video_url = validate_video_url(self.video_url or "")
        for name in ("documentation_url", "github_url", "live_url", "paper_url", "credential_url"):
            if hasattr(self, name):
                setattr(self, name, validate_safe_url(getattr(self, name) or ""))
        for name in ("start_date", "completion_date", "publication_date", "issue_date", "end_date"):
            if hasattr(self, name):
                setattr(self, name, _validate_date(getattr(self, name) or ""))
        if hasattr(self, "published_at"):
            self.published_at = _validate_date(self.published_at or "", max_length=40)
        refs = getattr(self, "references", None)
        if isinstance(refs, list):
            for ref in refs:
                if isinstance(ref, dict) and ref.get("url"):
                    ref["url"] = validate_safe_url(str(ref["url"]))
        socials = getattr(self, "social_links", None)
        if isinstance(socials, list):
            for link in socials:
                if isinstance(link, dict) and link.get("url"):
                    link["url"] = validate_safe_url(str(link["url"]))
        email = getattr(self, "email", None)
        if isinstance(email, str) and email.strip():
            # Reuse EmailStr validation without making the field required.
            from pydantic import TypeAdapter
            TypeAdapter(EmailStr).validate_python(email.strip())
            self.email = email.strip().lower()
        return self

    @field_validator("status", mode="before", check_fields=False)
    @classmethod
    def _validate_status(cls, value):
        if value not in (None, "draft", "published", "archived"):
            raise ValueError("Status must be draft, published, or archived")
        return value


class ProjectInput(InputBase):
    slug: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = Field(default="", max_length=220)
    excerpt: str = Field(default="", max_length=500)
    excerpt_ar: str = Field(default="", max_length=500)
    description: str = ""
    description_ar: str = ""
    problem: str = ""
    problem_ar: str = ""
    solution: str = ""
    solution_ar: str = ""
    contribution: str = ""
    contribution_ar: str = ""
    architecture: str = ""
    architecture_ar: str = ""
    engineering_decisions: str = ""
    engineering_decisions_ar: str = ""
    challenges: str = ""
    challenges_ar: str = ""
    results: str = ""
    results_ar: str = ""
    documentation_url: str = Field(default="", max_length=600)
    video_url: str = Field(default="", max_length=600)
    features: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    category: str = Field(default="Other", max_length=120)
    github_url: str = Field(default="", max_length=600)
    live_url: str = Field(default="", max_length=600)
    project_status: str = Field(default="Completed", max_length=80)
    start_date: str = Field(default="", max_length=30)
    completion_date: str = Field(default="", max_length=30)
    status: str = Field(default="draft", max_length=20)
    is_featured: bool = False
    sort_order: int = 0
    cover_media_id: int | None = None
    video_media_id: int | None = None
    media_ids: list[int] = Field(default_factory=list)
    seo_title: str = Field(default="", max_length=255)
    seo_description: str = Field(default="", max_length=500)


class ResearchInput(InputBase):
    slug: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = Field(default="", max_length=220)
    abstract: str = ""
    abstract_ar: str = ""
    description: str = ""
    description_ar: str = ""
    methodology: str = ""
    methodology_ar: str = ""
    findings: str = ""
    findings_ar: str = ""
    category: str = Field(default="AI Research", max_length=120)
    technologies: list[str] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)
    related_project_ids: list[int] = Field(default_factory=list)
    paper_url: str = Field(default="", max_length=600)
    doi: str = Field(default="", max_length=255)
    publication_date: str = Field(default="", max_length=30)
    pdf_media_id: int | None = None
    cover_media_id: int | None = None
    status: str = Field(default="draft", max_length=20)
    is_featured: bool = False
    seo_title: str = Field(default="", max_length=255)
    seo_description: str = Field(default="", max_length=500)


class ArticleInput(InputBase):
    slug: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = Field(default="", max_length=220)
    excerpt: str = Field(default="", max_length=600)
    excerpt_ar: str = Field(default="", max_length=600)
    content: str = ""
    content_ar: str = ""
    author: str = Field(default="", max_length=160)
    category: str = Field(default="General", max_length=120)
    tags: list[str] = Field(default_factory=list)
    reading_time: int = Field(default=1, ge=1, le=300)
    status: str = Field(default="draft", max_length=20)
    is_featured: bool = False
    published_at: str = Field(default="", max_length=40)
    pdf_media_id: int | None = None
    cover_media_id: int | None = None
    seo_title: str = Field(default="", max_length=255)
    seo_description: str = Field(default="", max_length=500)
    social_image_media_id: int | None = None


class SkillInput(InputBase):
    name: str = Field(min_length=1, max_length=120)
    name_ar: str = Field(default="", max_length=120)
    category: str = Field(default="Other", max_length=120)
    icon: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=500)
    description_ar: str = Field(default="", max_length=500)
    proficiency: int | None = Field(default=None, ge=0, le=100)
    sort_order: int = 0
    is_visible: bool = True


class ExperienceInput(InputBase):
    role: str = Field(min_length=1, max_length=180)
    role_ar: str = Field(default="", max_length=180)
    organization: str = Field(default="", max_length=180)
    organization_ar: str = Field(default="", max_length=180)
    description: str = ""
    description_ar: str = ""
    start_date: str = Field(default="", max_length=30)
    end_date: str = Field(default="", max_length=30)
    location: str = Field(default="", max_length=180)
    location_ar: str = Field(default="", max_length=180)
    is_current: bool = False
    sort_order: int = 0
    is_visible: bool = True


class EducationInput(InputBase):
    institution: str = Field(min_length=1, max_length=180)
    institution_ar: str = Field(default="", max_length=180)
    degree: str = Field(default="", max_length=180)
    degree_ar: str = Field(default="", max_length=180)
    field_of_study: str = Field(default="", max_length=180)
    field_of_study_ar: str = Field(default="", max_length=180)
    description: str = ""
    description_ar: str = ""
    start_date: str = Field(default="", max_length=30)
    end_date: str = Field(default="", max_length=30)
    sort_order: int = 0
    is_visible: bool = True


class CertificationInput(InputBase):
    name: str = Field(min_length=1, max_length=200)
    name_ar: str = Field(default="", max_length=200)
    issuer: str = Field(default="", max_length=180)
    issuer_ar: str = Field(default="", max_length=180)
    issue_date: str = Field(default="", max_length=30)
    credential_url: str = Field(default="", max_length=600)
    description: str = ""
    description_ar: str = ""
    sort_order: int = 0
    is_visible: bool = True


class ProfileInput(InputBase):
    display_name: str = Field(default="", max_length=160)
    display_name_ar: str = Field(default="", max_length=160)
    professional_title: str = Field(default="", max_length=220)
    professional_title_ar: str = Field(default="", max_length=220)
    headline: str = Field(default="", max_length=300)
    headline_ar: str = Field(default="", max_length=300)
    bio: str = ""
    bio_ar: str = ""
    about: str = ""
    about_ar: str = ""
    professional_summary: str = ""
    professional_summary_ar: str = ""
    location: str = Field(default="", max_length=180)
    location_ar: str = Field(default="", max_length=180)
    email: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=60)
    avatar_media_id: int | None = None
    cv_media_id: int | None = None
    interests: list[str] = Field(default_factory=list)
    interests_ar: list[str] = Field(default_factory=list)
    career_goals: list[str] = Field(default_factory=list)
    career_goals_ar: list[str] = Field(default_factory=list)
    social_links: list[dict[str, str]] = Field(default_factory=list)
    homepage_sections: dict[str, bool] = Field(default_factory=dict)


class ContactInput(InputBase):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr = Field(max_length=255)
    subject: str = Field(default="", max_length=220)
    message: str = Field(min_length=10, max_length=5000)
    website: str = Field(default="", max_length=200)  # Honeypot: must remain empty.

    @field_validator("name", "subject", mode="before")
    @classmethod
    def _single_line(cls, value):
        # Name/subject end up in an email Subject header; CR/LF there
        # breaks message construction and silently exhausts the outbox.
        if isinstance(value, str):
            return re.sub(r"[\r\n]+", " ", value).strip()
        return value


class MediaAltTextInput(InputBase):
    alt_text: str = Field(default="", max_length=255)


class CustomPageInput(InputBase):
    slug: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = Field(default="", max_length=220)
    excerpt: str = Field(default="", max_length=600)
    excerpt_ar: str = Field(default="", max_length=600)
    blocks: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    status: str = Field(default="draft", max_length=20)
    show_in_navigation: bool = False
    navigation_label: str = Field(default="", max_length=120)
    navigation_label_ar: str = Field(default="", max_length=120)
    navigation_order: int = Field(default=100, ge=0, le=10000)
    seo_title: str = Field(default="", max_length=255)
    seo_description: str = Field(default="", max_length=500)
    social_image_media_id: int | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in {"draft", "published", "archived"}:
            raise ValueError("Status must be draft, published, or archived")
        return value

    @field_validator("blocks")
    @classmethod
    def validate_blocks(cls, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        allowed = {"heading", "text", "image", "button", "callout", "features"}
        string_fields = {"title", "title_ar", "content", "content_ar", "caption", "caption_ar", "label", "label_ar", "alt_text", "alt_text_ar"}
        normalized: list[dict[str, Any]] = []
        for index, block in enumerate(blocks):
            if not isinstance(block, dict) or block.get("type") not in allowed:
                raise ValueError(f"Block {index + 1} has an unsupported type")
            item = dict(block)
            for field_name in string_fields:
                value = item.get(field_name)
                if value is not None and (not isinstance(value, str) or len(value) > 20000):
                    raise ValueError(f"Block {index + 1} field {field_name} must be text of at most 20000 characters")
            if item.get("type") == "button":
                destination = item.get("url", "")
                if not isinstance(destination, str) or len(destination) > 1000:
                    raise ValueError(f"Block {index + 1} has an invalid button URL")
                parsed = urlparse(destination)
                safe_external = parsed.scheme in {"http", "https", "mailto", "tel"}
                safe_relative = destination.startswith("/") and not destination.startswith("//")
                if destination and not (safe_external or safe_relative):
                    raise ValueError(f"Block {index + 1} button URL must use https, http, mailto, tel or a local path")
                item["url"] = destination
            if item.get("type") == "image" and item.get("media_id") not in (None, ""):
                try:
                    media_id = int(item["media_id"])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Block {index + 1} image media ID must be numeric") from exc
                if media_id <= 0:
                    raise ValueError(f"Block {index + 1} image media ID must be positive")
                item["media_id"] = media_id
            if item.get("type") == "heading":
                level = item.get("level", 2)
                if level not in (2, 3, "2", "3"):
                    raise ValueError(f"Block {index + 1} heading level must be 2 or 3")
                item["level"] = int(level)
            normalized.append(item)
        return normalized
