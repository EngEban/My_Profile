from contextlib import asynccontextmanager
import logging
from uuid import uuid4
from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import inspect
from app.core.config import settings
from app.db.session import engine, SessionLocal, get_db
from app import models  # noqa: F401 - register model metadata
from app.api import auth, admin, public, media
from app.models import AdminUser, Project, ResearchItem, Article, CustomPage
from sqlalchemy.orm import Session
from app.core.security import hash_password
from xml.sax.saxutils import escape

logger = logging.getLogger("portfolio.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema changes are managed only by Alembic migrations, never at application startup.
    # Optional bootstrap credentials are only used when explicitly supplied in the environment.
    if settings.admin_email and settings.admin_password:
        db = SessionLocal()
        try:
            existing = db.query(AdminUser).filter(AdminUser.email == settings.admin_email.lower()).first()
            if not existing:
                db.add(AdminUser(email=settings.admin_email.lower(), password_hash=hash_password(settings.admin_password)))
                db.commit()
        finally:
            db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Backend API for a dynamic personal portfolio and content management system.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

@app.middleware("http")
async def security_headers_and_request_id(request: Request, call_next):
    # Generate our own correlation id: do not trust arbitrary inbound header values.
    request_id = uuid4().hex
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled API exception", extra={"request_id": request_id, "path": request.url.path})
        response = JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred.", "request_id": request_id},
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response

app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(public.router, prefix=settings.api_v1_prefix)
app.include_router(admin.router, prefix=settings.api_v1_prefix)
app.include_router(media.router, prefix=settings.api_v1_prefix)
settings.upload_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(settings.upload_path)), name="uploads")


@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    sitemap_url = f"{settings.public_site_url.rstrip('/')}/sitemap.xml"
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /api/\nSitemap: {sitemap_url}\n")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(db: Session = Depends(get_db)):
    base_url = settings.public_site_url.rstrip("/")
    entries: list[tuple[str, str, str, object | None, str | None]] = []
    for language in ("en", "ar"):
        for path, frequency, priority in (
            ("", "weekly", "1.0"), ("/about", "monthly", "0.7"),
            ("/projects", "weekly", "0.8"), ("/research", "weekly", "0.8"),
            ("/blog", "weekly", "0.8"), ("/skills", "monthly", "0.6"),
            ("/contact", "yearly", "0.5"),
        ):
            entries.append((f"/{language}{path}", frequency, priority, None, path or "/"))
    for model, prefix in ((Project, "/projects/"), (ResearchItem, "/research/"), (Article, "/blog/"), (CustomPage, "/pages/")):
        rows = db.query(model.slug, model.updated_at).filter(model.status == "published").all()
        for slug, updated_at in rows:
            shared_path = f"{prefix}{slug}"
            for language in ("en", "ar"):
                entries.append((f"/{language}{shared_path}", "monthly", "0.6", updated_at, shared_path))
    grouped: dict[str, list[tuple[str, str, str, object | None, str | None]]] = {}
    for entry in entries:
        grouped.setdefault(entry[4] or entry[0], []).append(entry)
    xml_items = []
    for path, frequency, priority, updated_at, shared_path in entries:
        loc = escape(f"{base_url}{path}")
        lastmod = f"<lastmod>{updated_at.date().isoformat()}</lastmod>" if updated_at else ""
        alternates = "".join(
            f'<xhtml:link rel="alternate" hreflang="{alt_lang}" href="{escape(base_url + "/" + alt_lang + (shared_path if shared_path != "/" else ""))}" />'
            for alt_lang in ("en", "ar")
        )
        alternates += f'<xhtml:link rel="alternate" hreflang="x-default" href="{escape(base_url + "/en" + (shared_path if shared_path != "/" else ""))}" />'
        xml_items.append(
            "<url>" + f"<loc>{loc}</loc>{lastmod}{alternates}"
            + f"<changefreq>{frequency}</changefreq><priority>{priority}</priority></url>"
        )
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           'xmlns:xhtml="http://www.w3.org/1999/xhtml">' + "".join(xml_items) + "</urlset>")
    return Response(content=xml, media_type="application/xml")

@app.get("/health", tags=["System"])
def health():
    required_tables = {"admin_users", "projects", "custom_pages", "rate_limit_hits"}
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
            existing_tables = set(inspect(connection).get_table_names())
        missing_tables = sorted(required_tables - existing_tables)
        if missing_tables:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "connected", "missing_tables": missing_tables},
            )
        return {"status": "ok", "database": "connected", "schema": "ready"}
    except SQLAlchemyError:
        logger.exception("Database health check failed")
        return JSONResponse(status_code=503, content={"status": "error", "database": "unavailable"})


@app.get("/", tags=["System"])
def root():
    return {"name": settings.app_name, "docs": "/docs", "health": "/health"}
