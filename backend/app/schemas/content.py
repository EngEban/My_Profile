from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator
from typing import Any
from urllib.parse import urlparse


class InputBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectInput(InputBase):
    slug: str | None = None
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = ""
    excerpt: str = ""
    excerpt_ar: str = ""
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
    documentation_url: str = ""
    features: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    category: str = "Other"
    github_url: str = ""
    live_url: str = ""
    project_status: str = "Completed"
    start_date: str = ""
    completion_date: str = ""
    status: str = "draft"
    is_featured: bool = False
    sort_order: int = 0
    cover_media_id: int | None = None
    media_ids: list[int] = Field(default_factory=list)
    seo_title: str = ""
    seo_description: str = ""


class ResearchInput(InputBase):
    slug: str | None = None
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = ""
    abstract: str = ""
    abstract_ar: str = ""
    description: str = ""
    description_ar: str = ""
    methodology: str = ""
    methodology_ar: str = ""
    findings: str = ""
    findings_ar: str = ""
    category: str = "AI Research"
    technologies: list[str] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)
    related_project_ids: list[int] = Field(default_factory=list)
    paper_url: str = ""
    doi: str = ""
    publication_date: str = ""
    pdf_media_id: int | None = None
    cover_media_id: int | None = None
    status: str = "draft"
    is_featured: bool = False
    seo_title: str = ""
    seo_description: str = ""


class ArticleInput(InputBase):
    slug: str | None = None
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = ""
    excerpt: str = ""
    excerpt_ar: str = ""
    content: str = ""
    content_ar: str = ""
    author: str = ""
    category: str = "General"
    tags: list[str] = Field(default_factory=list)
    reading_time: int = Field(default=1, ge=1, le=300)
    status: str = "draft"
    is_featured: bool = False
    published_at: str = ""
    cover_media_id: int | None = None
    seo_title: str = ""
    seo_description: str = ""
    social_image_media_id: int | None = None


class SkillInput(InputBase):
    name: str = Field(min_length=1, max_length=120)
    name_ar: str = ""
    category: str = "Other"
    icon: str = ""
    description: str = ""
    description_ar: str = ""
    proficiency: int | None = Field(default=None, ge=0, le=100)
    sort_order: int = 0
    is_visible: bool = True


class ExperienceInput(InputBase):
    role: str = Field(min_length=1, max_length=180)
    role_ar: str = ""
    organization: str = ""
    organization_ar: str = ""
    description: str = ""
    description_ar: str = ""
    start_date: str = ""
    end_date: str = ""
    location: str = ""
    location_ar: str = ""
    is_current: bool = False
    sort_order: int = 0
    is_visible: bool = True


class EducationInput(InputBase):
    institution: str = Field(min_length=1, max_length=180)
    institution_ar: str = ""
    degree: str = ""
    degree_ar: str = ""
    field_of_study: str = ""
    field_of_study_ar: str = ""
    description: str = ""
    description_ar: str = ""
    start_date: str = ""
    end_date: str = ""
    sort_order: int = 0
    is_visible: bool = True


class CertificationInput(InputBase):
    name: str = Field(min_length=1, max_length=200)
    name_ar: str = ""
    issuer: str = ""
    issuer_ar: str = ""
    issue_date: str = ""
    credential_url: str = ""
    description: str = ""
    description_ar: str = ""
    sort_order: int = 0
    is_visible: bool = True


class ProfileInput(InputBase):
    display_name: str = ""
    display_name_ar: str = ""
    professional_title: str = ""
    professional_title_ar: str = ""
    headline: str = ""
    headline_ar: str = ""
    bio: str = ""
    bio_ar: str = ""
    about: str = ""
    about_ar: str = ""
    professional_summary: str = ""
    professional_summary_ar: str = ""
    location: str = ""
    location_ar: str = ""
    email: str = ""
    phone: str = ""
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
    email: EmailStr
    subject: str = Field(default="", max_length=220)
    message: str = Field(min_length=10, max_length=5000)
    website: str = ""  # Honeypot: must remain empty.


class MediaAltTextInput(InputBase):
    alt_text: str = Field(default="", max_length=255)


class CustomPageInput(InputBase):
    slug: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=1, max_length=220)
    title_ar: str = Field(default="", max_length=220)
    excerpt: str = Field(default="", max_length=600)
    excerpt_ar: str = Field(default="", max_length=600)
    blocks: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    status: str = "draft"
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
