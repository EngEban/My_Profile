import hashlib
import hmac

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core.config import settings as app_settings
from app.db.session import get_db
from app.models import (
    Article,
    Certification,
    ContactMessage,
    CustomPage,
    Education,
    Experience,
    Profile,
    Project,
    ResearchItem,
    Skill,
    WebsiteSetting,
)
from app.schemas.content import ContactInput
from app.schemas.responses import (
    ContentRecordResponse,
    MessageResponse,
    NavigationResponse,
    ProfileResponse,
    PublicPageResponse,
    SettingsResponse,
)
from app.services.content import (
    escape_like,
    public_settings,
    published,
    rate_limit_exceeded,
    record_rate_limit_hit,
    serialize_public,
    serialize_public_many,
)

router = APIRouter(prefix="/public", tags=["Public Website"])


def published_list(
    db: Session,
    model,
    search: str | None = None,
    category: str | None = None,
    featured: bool | None = None,
    page: int = 1,
    page_size: int = 12,
):
    query = published(db.query(model), model)
    if hasattr(model, "is_visible"):
        query = query.filter(model.is_visible.is_(True))
    if featured is not None and hasattr(model, "is_featured"):
        query = query.filter(model.is_featured.is_(featured))
    categories = []
    if hasattr(model, "category"):
        categories = [row[0] for row in query.with_entities(model.category).filter(model.category.is_not(None), model.category != "").distinct().order_by(model.category.asc()).all()]
    if category and hasattr(model, "category"):
        query = query.filter(model.category == category)
    if search:
        searchable_fields = (
            "title", "title_ar", "excerpt", "excerpt_ar", "abstract", "abstract_ar",
            "name", "name_ar", "category", "description", "description_ar",
            "content", "content_ar", "methodology", "methodology_ar", "findings", "findings_ar",
            "organization", "organization_ar", "institution", "institution_ar",
            "degree", "degree_ar", "field_of_study", "field_of_study_ar",
        )
        columns = [getattr(model, field) for field in searchable_fields if hasattr(model, field)]
        if columns:
            query = query.filter(or_(*[column.ilike(f"%{escape_like(search.strip())}%", escape="\\") for column in columns]))
    if hasattr(model, "sort_order"):
        query = query.order_by(model.sort_order.asc(), desc(model.created_at))
    elif hasattr(model, "published_at"):
        query = query.order_by(desc(model.published_at), desc(model.created_at))
    else:
        query = query.order_by(desc(model.created_at))
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": serialize_public_many(rows, db, detail=False),
        "total": total,
        "page": page,
        "page_size": page_size,
        "categories": categories,
    }


def published_detail(db: Session, model, slug: str):
    query = published(db.query(model).filter(model.slug == slug), model)
    row = query.first()
    if not row:
        raise HTTPException(status_code=404, detail="Content not found")
    return serialize_public(row, db, detail=True)


@router.get("/profile", response_model=ProfileResponse, response_model_exclude_unset=True)
def profile(db: Session = Depends(get_db)):
    row = db.query(Profile).first()
    return serialize_public(row, db, detail=True) if row else {}

@router.get("/projects", response_model=PublicPageResponse, response_model_exclude_unset=True)
def projects(search: str | None = Query(default=None, max_length=120), category: str | None = Query(default=None, max_length=120), featured: bool | None = None,
            page: int = Query(1, ge=1, le=1000), page_size: int = Query(12, ge=1, le=50), db: Session = Depends(get_db)):
    return published_list(db, Project, search, category, featured, page, page_size)

@router.get("/projects/{slug}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def project(slug: str, db: Session = Depends(get_db)):
    return published_detail(db, Project, slug)

@router.get("/research", response_model=PublicPageResponse, response_model_exclude_unset=True)
def research(search: str | None = Query(default=None, max_length=120), category: str | None = Query(default=None, max_length=120), featured: bool | None = None,
            page: int = Query(1, ge=1, le=1000), page_size: int = Query(12, ge=1, le=50), db: Session = Depends(get_db)):
    return published_list(db, ResearchItem, search, category, featured, page, page_size)

@router.get("/research/{slug}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def research_detail(slug: str, db: Session = Depends(get_db)):
    return published_detail(db, ResearchItem, slug)

@router.get("/articles", response_model=PublicPageResponse, response_model_exclude_unset=True)
def articles(search: str | None = Query(default=None, max_length=120), category: str | None = Query(default=None, max_length=120), featured: bool | None = None,
            page: int = Query(1, ge=1, le=1000), page_size: int = Query(12, ge=1, le=50), db: Session = Depends(get_db)):
    return published_list(db, Article, search, category, featured, page, page_size)

@router.get("/articles/{slug}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def article(slug: str, db: Session = Depends(get_db)):
    return published_detail(db, Article, slug)

@router.get("/skills", response_model=PublicPageResponse, response_model_exclude_unset=True)
def skills(page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    return published_list(db, Skill, page=page, page_size=page_size)

@router.get("/experiences", response_model=PublicPageResponse, response_model_exclude_unset=True)
def experiences(page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    return published_list(db, Experience, page=page, page_size=page_size)

@router.get("/education", response_model=PublicPageResponse, response_model_exclude_unset=True)
def education(page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    return published_list(db, Education, page=page, page_size=page_size)

@router.get("/certifications", response_model=PublicPageResponse, response_model_exclude_unset=True)
def certifications(page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    return published_list(db, Certification, page=page, page_size=page_size)

@router.get("/pages/navigation", response_model=NavigationResponse, response_model_exclude_unset=True)
def page_navigation(db: Session = Depends(get_db)):
    rows = published(db.query(CustomPage), CustomPage).filter(
        CustomPage.show_in_navigation.is_(True)
    ).order_by(CustomPage.navigation_order.asc(), CustomPage.title.asc()).all()
    return {"items": serialize_public_many(rows, db, detail=False), "total": len(rows)}

@router.get("/pages/{slug}", response_model=ContentRecordResponse, response_model_exclude_unset=True)
def custom_page(slug: str, db: Session = Depends(get_db)):
    return published_detail(db, CustomPage, slug)

@router.get("/settings", response_model=SettingsResponse, response_model_exclude_unset=True)
def settings(db: Session = Depends(get_db)):
    return public_settings(db.query(WebsiteSetting).all())

@router.post("/contact", response_model=MessageResponse, response_model_exclude_unset=True)
def contact(payload: ContactInput, request: Request, db: Session = Depends(get_db)):
    # Honeypot fields are invisible to ordinary visitors. Silently accept bot submissions.
    if payload.website.strip():
        return {"message": "Your message has been received"}
    ip = request.client.host if request.client else "unknown"
    ip_hash = hmac.new(app_settings.secret_key.encode("utf-8"), ip.encode("utf-8"), hashlib.sha256).hexdigest()
    email_hash = hmac.new(app_settings.secret_key.encode("utf-8"), str(payload.email).lower().encode("utf-8"), hashlib.sha256).hexdigest()
    if (rate_limit_exceeded(db, "public_contact", ip_hash, limit=5, window_seconds=600)
            or rate_limit_exceeded(db, "public_contact_email", email_hash, limit=5, window_seconds=600)):
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    record_rate_limit_hit(db, "public_contact", ip_hash, window_seconds=600)
    record_rate_limit_hit(db, "public_contact_email", email_hash, window_seconds=600)
    message = ContactMessage(
        name=payload.name.strip(), email=str(payload.email).lower(), subject=payload.subject.strip(),
        message=payload.message.strip(), ip_hash=ip_hash, status="unread",
    )
    db.add(message)
    db.flush()
    from app.services.notifications import enqueue_new_contact_message
    enqueue_new_contact_message(db, message.name, message.email, message.subject, message.message)
    db.commit()
    return {"message": "Your message has been received"}
