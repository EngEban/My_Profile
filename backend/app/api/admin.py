from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import desc, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.session import get_db
from app.models import (
    ActivityLog,
    AdminUser,
    AgentLead,
    AgentSession,
    Article,
    Certification,
    ContactMessage,
    CustomPage,
    Education,
    Experience,
    MediaAsset,
    Project,
    ResearchItem,
    Skill,
    WebsiteSetting,
)
from app.models import ContentRevision as _ContentRevision
from app.schemas.content import (
    ArticleInput,
    CertificationInput,
    CustomPageInput,
    EducationInput,
    ExperienceInput,
    ProfileInput,
    ProjectInput,
    ResearchInput,
    SkillInput,
)
from app.schemas.responses import (
    ActivityPageResponse,
    AdminPageResponse,
    ContentRecordResponse,
    DashboardResponse,
    MediaPageResponse,
    MessageResponse,
    ProfileResponse,
    RevisionPageResponse,
    SettingsResponse,
)
from app.services.content import (
    create_record,
    delete_record,
    get_or_create_profile,
    list_query,
    log_activity,
    not_deleted,
    published,
    serialize,
    serialize_many,
    update_record,
)
from app.services.content import restore_record as _restore_record
from app.services.content import restore_revision as _restore_revision

router = APIRouter(prefix="/admin", tags=["Admin CMS"], dependencies=[Depends(get_current_admin)])


def _list(db: Session, model, search, status, category, page, page_size, deleted=False):
    query = list_query(db, model, search, status, category, deleted_only=deleted)
    total = query.count()
    if hasattr(model, "sort_order"):
        query = query.order_by(model.sort_order.asc(), model.id.desc())
    else:
        query = query.order_by(model.created_at.desc())
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": serialize_many(rows, db), "total": total, "page": page, "page_size": page_size}


def _validate_media_refs(db, payload) -> None:
    data = payload.model_dump(exclude_unset=True)
    image_ids, any_ids = set(), set()
    for key, value in data.items():
        if key in {"cover_media_id", "avatar_media_id", "social_image_media_id"} and value:
            image_ids.add(int(value))
        elif key in {"cv_media_id", "pdf_media_id"} and value:
            any_ids.add(int(value))
        elif key == "media_ids" and value:
            image_ids.update(int(v) for v in value)
    for ids, images_only in ((image_ids, True), (any_ids, False)):
        if not ids:
            continue
        assets = db.query(MediaAsset).filter(MediaAsset.id.in_(ids)).all()
        if {a.id for a in assets} != ids:
            raise HTTPException(status_code=422, detail="One or more selected media files do not exist")
        if images_only and any(not a.mime_type.startswith("image/") for a in assets):
            raise HTTPException(status_code=422, detail="Cover, avatar, social and gallery media must be images")
    related = data.get("related_project_ids") or []
    if related:
        found = {row[0] for row in not_deleted(db.query(Project.id), Project).filter(Project.id.in_(related)).all()}
        if found != set(related):
            raise HTTPException(status_code=422, detail="One or more related projects do not exist")


def _create(db, model, payload, name):
    _validate_media_refs(db, payload)
    row = create_record(db, model, payload.model_dump(exclude_unset=True), name)
    return serialize(row, db)


def _update(db, model, record_id, payload, name):
    _validate_media_refs(db, payload)
    row = update_record(db, model, record_id, payload.model_dump(exclude_unset=True), name)
    return serialize(row, db)


def _delete(db, model, record_id, name):
    delete_record(db, model, record_id, name)
    return {"message": f"{name} deleted"}


@router.get("/dashboard", response_model=DashboardResponse, response_model_exclude_unset=True)
def dashboard(db: Session = Depends(get_db)):
    def _count(model, *filters):
        query = not_deleted(db.query(func.count(model.id)), model)
        for condition in filters:
            query = query.filter(condition)
        return query.scalar() or 0

    counts = {
        "projects": _count(Project),
        "published_projects": _count(Project, Project.status == "published"),
        "draft_projects": _count(Project, Project.status == "draft"),
        "articles": _count(Article),
        "published_articles": _count(Article, Article.status == "published"),
        "research": _count(ResearchItem),
        "messages": _count(ContactMessage),
        "unread_messages": _count(ContactMessage, ContactMessage.status == "unread"),
        "media": _count(MediaAsset),
        "pages": _count(CustomPage),
        "published_pages": _count(CustomPage, CustomPage.status == "published"),
        "navigation_pages": _count(
            CustomPage, CustomPage.status == "published", CustomPage.show_in_navigation.is_(True)
        ),
        "skills": _count(Skill),
        "experience": _count(Experience),
        "education": _count(Education),
        "certifications": _count(Certification),
        "archived_projects": _count(Project, Project.status == "archived"),
        "archived_articles": _count(Article, Article.status == "archived"),
    }
    counts["agent_leads"] = db.query(func.count(AgentLead.id)).scalar() or 0
    counts["agent_sessions"] = db.query(func.count(AgentSession.id)).scalar() or 0
    activities = db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(8).all()
    recent_projects = not_deleted(db.query(Project), Project).order_by(desc(Project.created_at)).limit(5).all()
    recent_articles = not_deleted(db.query(Article), Article).order_by(desc(Article.created_at)).limit(5).all()
    profile = get_or_create_profile(db)
    avatar_exists = bool(profile and profile.avatar_media_id and db.get(MediaAsset, profile.avatar_media_id))
    cv_exists = bool(profile and profile.cv_media_id and db.get(MediaAsset, profile.cv_media_id))
    published_case_study = published(db.query(Project), Project).filter(
        Project.cover_media_id.is_not(None),
        or_(func.trim(Project.contribution) != "", func.trim(Project.contribution_ar) != ""),
        or_(func.trim(Project.results) != "", func.trim(Project.results_ar) != ""),
    ).first() is not None
    has_social_contact = bool(profile and any(
        isinstance(link, dict) and isinstance(link.get("url"), str) and link["url"].strip()
        for link in (profile.social_links or [])
    ))
    has_contact = bool(profile and (profile.email or has_social_contact))  # phone is never public
    seo_rows = []
    for _model in (Project, ResearchItem, Article, CustomPage):
        seo_rows += published(db.query(_model.seo_title, _model.seo_description), _model).all()
    seo_metadata_complete = bool(seo_rows) and all(
        bool((title or "").strip() and (desc or "").strip()) for title, desc in seo_rows
    )
    profile_checks = [
        {"key": "display_name", "label": "Add your name", "complete": bool(profile and (profile.display_name.strip() or profile.display_name_ar.strip()))},
        {"key": "professional_title", "label": "Add your professional title", "complete": bool(profile and (profile.professional_title.strip() or profile.professional_title_ar.strip()))},
        {"key": "bio", "label": "Write your professional introduction", "complete": bool(profile and (profile.bio.strip() or profile.bio_ar.strip() or profile.about.strip() or profile.about_ar.strip()))},
        {"key": "avatar", "label": "Upload a profile photo", "complete": avatar_exists},
        {"key": "cv", "label": "Upload your CV", "complete": cv_exists},
        {"key": "contact", "label": "Add a public contact method (email or social link)", "complete": has_contact},
        {"key": "case_study", "label": "Publish a project case study with cover, contribution and results", "complete": published_case_study},
        {"key": "seo_metadata", "label": f"Complete SEO title and description for published content ({sum(1 for t, d in seo_rows if (t or '').strip() and (d or '').strip())}/{len(seo_rows)})", "complete": seo_metadata_complete},
    ]
    completed_checks = sum(1 for item in profile_checks if item["complete"])
    profile_completion = {
        "completed": completed_checks,
        "total": len(profile_checks),
        "percentage": round((completed_checks / len(profile_checks)) * 100),
        "checks": profile_checks,
    }
    return {
        "counts": counts,
        "profile_completion": profile_completion,
        "recent_activities": [serialize(item, db, False) for item in activities],
        "recent_projects": serialize_many(recent_projects, db),
        "recent_articles": serialize_many(recent_articles, db),
    }


@router.get("/profile", response_model=ProfileResponse, response_model_exclude_unset=True)
def get_profile(db: Session = Depends(get_db)):
    return serialize(get_or_create_profile(db), db)


@router.put("/profile", response_model=ProfileResponse, response_model_exclude_unset=True)
def update_profile(payload: ProfileInput, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    profile = get_or_create_profile(db)
    _validate_media_refs(db, payload)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    log_activity(db, "updated", "profile", profile.id, f"Profile updated by {admin.email}")
    db.commit()
    db.refresh(profile)
    return serialize(profile, db)


@router.get("/projects", response_model=AdminPageResponse, response_model_exclude_unset=True)
def projects(search: str | None = Query(default=None, max_length=120), status: str | None = Query(default=None, pattern="^(draft|published|archived)$"), category: str | None = Query(default=None, max_length=120),
             page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=1, le=100), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Project, search, status, category, page, page_size, deleted)

@router.post("/projects", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_project(payload: ProjectInput, db: Session = Depends(get_db)):
    return _create(db, Project, payload, "project")

@router.put("/projects/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_project(record_id: int, payload: ProjectInput, db: Session = Depends(get_db)):
    return _update(db, Project, record_id, payload, "project")

@router.delete("/projects/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_project(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Project, record_id, "project")


@router.get("/research", response_model=AdminPageResponse, response_model_exclude_unset=True)
def research(search: str | None = Query(default=None, max_length=120), status: str | None = Query(default=None, pattern="^(draft|published|archived)$"), category: str | None = Query(default=None, max_length=120),
            page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=1, le=100), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, ResearchItem, search, status, category, page, page_size, deleted)

@router.post("/research", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_research(payload: ResearchInput, db: Session = Depends(get_db)):
    return _create(db, ResearchItem, payload, "research")

@router.put("/research/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_research(record_id: int, payload: ResearchInput, db: Session = Depends(get_db)):
    return _update(db, ResearchItem, record_id, payload, "research")

@router.delete("/research/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_research(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, ResearchItem, record_id, "research")


@router.get("/articles", response_model=AdminPageResponse, response_model_exclude_unset=True)
def articles(search: str | None = Query(default=None, max_length=120), status: str | None = Query(default=None, pattern="^(draft|published|archived)$"), category: str | None = Query(default=None, max_length=120),
            page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=1, le=100), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Article, search, status, category, page, page_size, deleted)

@router.post("/articles", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_article(payload: ArticleInput, db: Session = Depends(get_db)):
    return _create(db, Article, payload, "article")

@router.put("/articles/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_article(record_id: int, payload: ArticleInput, db: Session = Depends(get_db)):
    return _update(db, Article, record_id, payload, "article")

@router.delete("/articles/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_article(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Article, record_id, "article")


@router.get("/skills", response_model=AdminPageResponse, response_model_exclude_unset=True)
def skills(search: str | None = Query(default=None, max_length=120), category: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=200), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Skill, search, None, category, page, page_size, deleted)

@router.post("/skills", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_skill(payload: SkillInput, db: Session = Depends(get_db)):
    return _create(db, Skill, payload, "skill")

@router.put("/skills/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_skill(record_id: int, payload: SkillInput, db: Session = Depends(get_db)):
    return _update(db, Skill, record_id, payload, "skill")

@router.delete("/skills/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_skill(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Skill, record_id, "skill")


@router.get("/experiences", response_model=AdminPageResponse, response_model_exclude_unset=True)
def experiences(search: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=200), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Experience, search, None, None, page, page_size, deleted)

@router.post("/experiences", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_experience(payload: ExperienceInput, db: Session = Depends(get_db)):
    return _create(db, Experience, payload, "experience")

@router.put("/experiences/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_experience(record_id: int, payload: ExperienceInput, db: Session = Depends(get_db)):
    return _update(db, Experience, record_id, payload, "experience")

@router.delete("/experiences/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_experience(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Experience, record_id, "experience")


@router.get("/education", response_model=AdminPageResponse, response_model_exclude_unset=True)
def education(search: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=200), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Education, search, None, None, page, page_size, deleted)

@router.post("/education", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_education(payload: EducationInput, db: Session = Depends(get_db)):
    return _create(db, Education, payload, "education")

@router.put("/education/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_education(record_id: int, payload: EducationInput, db: Session = Depends(get_db)):
    return _update(db, Education, record_id, payload, "education")

@router.delete("/education/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_education(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Education, record_id, "education")


@router.get("/certifications", response_model=AdminPageResponse, response_model_exclude_unset=True)
def certifications(search: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=200), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, Certification, search, None, None, page, page_size, deleted)

@router.post("/certifications", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_certification(payload: CertificationInput, db: Session = Depends(get_db)):
    return _create(db, Certification, payload, "certification")

@router.put("/certifications/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_certification(record_id: int, payload: CertificationInput, db: Session = Depends(get_db)):
    return _update(db, Certification, record_id, payload, "certification")

@router.delete("/certifications/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_certification(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, Certification, record_id, "certification")


def _validate_custom_page_media(db: Session, payload: CustomPageInput) -> None:
    media_ids = set()
    if payload.social_image_media_id:
        media_ids.add(payload.social_image_media_id)
    for block in payload.blocks:
        media_id = block.get("media_id")
        if media_id not in (None, ""):
            media_ids.add(int(media_id))
    if not media_ids:
        return
    assets = db.query(MediaAsset).filter(MediaAsset.id.in_(media_ids)).all()
    found_ids = {asset.id for asset in assets}
    if found_ids != media_ids:
        raise HTTPException(status_code=422, detail="One or more selected media files do not exist")
    if any(not asset.mime_type.startswith("image/") for asset in assets):
        raise HTTPException(status_code=422, detail="Custom page image blocks and social images require image files")


@router.get("/pages", response_model=AdminPageResponse, response_model_exclude_unset=True)
def pages(search: str | None = Query(default=None, max_length=120), status: str | None = None, page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=1, le=100), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, CustomPage, search, status, None, page, page_size, deleted)

@router.post("/pages", status_code=201, response_model=ContentRecordResponse, response_model_exclude_unset=True)
def create_page(payload: CustomPageInput, db: Session = Depends(get_db)):
    _validate_custom_page_media(db, payload)
    return _create(db, CustomPage, payload, "page")

@router.put("/pages/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_page(record_id: int, payload: CustomPageInput, db: Session = Depends(get_db)):
    _validate_custom_page_media(db, payload)
    return _update(db, CustomPage, record_id, payload, "page")

@router.delete("/pages/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_page(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, CustomPage, record_id, "page")


@router.get("/messages", response_model=AdminPageResponse, response_model_exclude_unset=True)
def messages(status: str | None = Query(default=None, pattern="^(unread|read|archived)$"), search: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(30, ge=1, le=100), deleted: bool = Query(default=False), db: Session = Depends(get_db)):
    return _list(db, ContactMessage, search, status, None, page, page_size, deleted)

@router.patch("/messages/{record_id}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def update_message_status(record_id: int, status: str = Query(..., pattern="^(unread|read|archived)$"), db: Session = Depends(get_db)):
    message = db.get(ContactMessage, record_id)
    if not message or message.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Message not found")
    message.status = status
    log_activity(db, "updated", "message", message.id, f"Message marked {status}")
    db.commit()
    db.refresh(message)
    return serialize(message, db, False)

@router.delete("/messages/{record_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def remove_message(record_id: int, db: Session = Depends(get_db)):
    return _delete(db, ContactMessage, record_id, "message")


@router.get("/media", response_model=MediaPageResponse, response_model_exclude_unset=True)
def media(search: str | None = Query(default=None, max_length=120), page: int = Query(1, ge=1, le=1000), page_size: int = Query(60, ge=1, le=200), db: Session = Depends(get_db)):
    return _list(db, MediaAsset, search, None, None, page, page_size)


@router.get("/settings", response_model=SettingsResponse, response_model_exclude_unset=True)
def get_settings(db: Session = Depends(get_db)):
    return {item.key: item.value for item in db.query(WebsiteSetting).all()}

class GeneralSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    website_title: str = Field(default="", max_length=160)
    website_description: str = Field(default="", max_length=500)
    default_language: str = Field(default="en", pattern="^(en|ar)$")
    allow_arabic: bool = True
    footer_text: str = Field(default="", max_length=300)

class SeoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=500)
    canonical_url: str = Field(default="", max_length=600)
    @field_validator("canonical_url")
    @classmethod
    def _canonical(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if value:
            parsed = urlparse(value)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("canonical_url must be an absolute http(s) URL")
        return value

class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    general: GeneralSettings | None = None
    seo: SeoSettings | None = None

@router.put("/settings", response_model=SettingsResponse, response_model_exclude_unset=True)
def update_settings(payload: SettingsInput, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    # Partial PUT merges section fields: sending only
    # {"general": {"website_title": "x"}} must not wipe the other
    # general fields back to schema defaults.
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is None:
            continue
        setting = db.query(WebsiteSetting).filter(WebsiteSetting.key == key).first()
        if setting:
            merged = dict(setting.value) if isinstance(setting.value, dict) else {}
            merged.update(value)
            setting.value = merged
        else:
            db.add(WebsiteSetting(key=key, value=value))
    log_activity(db, "updated", "settings", None, f"Website settings updated by {admin.email}")
    try:
        db.commit()
    except IntegrityError:
        # A parallel first-write created the section row; merge into it.
        db.rollback()
        for key, value in payload.model_dump(exclude_unset=True).items():
            if value is None:
                continue
            setting = db.query(WebsiteSetting).filter(WebsiteSetting.key == key).first()
            if setting:
                merged = dict(setting.value) if isinstance(setting.value, dict) else {}
                merged.update(value)
                setting.value = merged
            else:
                db.add(WebsiteSetting(key=key, value=value))
        log_activity(db, "updated", "settings", None, f"Website settings updated by {admin.email}")
        db.commit()
    return {item.key: item.value for item in db.query(WebsiteSetting).all()}


@router.get("/activity", response_model=ActivityPageResponse, response_model_exclude_unset=True)
def activity(page: int = Query(1, ge=1, le=1000), page_size: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)):
    query = db.query(ActivityLog).order_by(ActivityLog.created_at.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [serialize(item, db, False) for item in items], "total": total, "page": page, "page_size": page_size}


# --- Soft-delete restore + revision history (generic over CMS resources) ---

_RESOURCE_MODELS = {
    "projects": (Project, "project"), "research": (ResearchItem, "research"),
    "articles": (Article, "article"), "skills": (Skill, "skill"),
    "experiences": (Experience, "experience"), "education": (Education, "education"),
    "certifications": (Certification, "certification"), "pages": (CustomPage, "page"),
    "messages": (ContactMessage, "message"),
}
_ENTITY_MODELS = {name: model for model, name in _RESOURCE_MODELS.values()}


@router.post("/{resource}/{record_id}/restore", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def restore_deleted(resource: str, record_id: int, db: Session = Depends(get_db)):
    if resource == "revisions":  # generic route would otherwise shadow revision restore
        return restore_from_revision(record_id, db)
    entry = _RESOURCE_MODELS.get(resource)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unknown resource")
    model, name = entry
    return serialize(_restore_record(db, model, record_id, name), db)


@router.get("/revisions", response_model=RevisionPageResponse, response_model_exclude_unset=True)
def list_revisions(entity_type: str = Query(..., max_length=80),
                   entity_id: int = Query(..., ge=1),
                   page: int = Query(1, ge=1, le=1000), page_size: int = Query(30, ge=1, le=100),
                   db: Session = Depends(get_db)):
    query = db.query(_ContentRevision).filter(
        _ContentRevision.entity_type == entity_type,
        _ContentRevision.entity_id == entity_id,
    ).order_by(_ContentRevision.created_at.desc(), _ContentRevision.id.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [{"id": r.id, "entity_type": r.entity_type, "entity_id": r.entity_id,
                       "action": r.action, "created_at": r.created_at.isoformat() if r.created_at else None,
                       "snapshot": r.snapshot} for r in rows],
            "total": total, "page": page, "page_size": page_size}


@router.post("/revisions/{revision_id}/restore", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def restore_from_revision(revision_id: int, db: Session = Depends(get_db)):
    revision = db.get(_ContentRevision, revision_id)
    if revision is None or revision.entity_type not in _ENTITY_MODELS:
        raise HTTPException(status_code=404, detail="Revision not found")
    model = _ENTITY_MODELS[revision.entity_type]
    return serialize(_restore_revision(db, model, revision, revision.entity_type), db)
