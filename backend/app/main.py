import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from email.utils import format_datetime
from urllib.parse import quote
from uuid import uuid4
from xml.sax.saxutils import escape

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app import models  # noqa: F401 - register model metadata
from app.api import admin, agent, auth, media, public
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal, engine, get_db
from app.models import AdminUser, Article, CustomPage, Project, ResearchItem, WebsiteSetting
from app.schemas.responses import HealthResponse, RootResponse
from app.services.content import published

logger = logging.getLogger("portfolio.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment == "production" and not settings.agent_forbidden_topic_list:
        # Never log the topics themselves; only that none are configured.
        logger.warning(
            "AGENT_FORBIDDEN_TOPICS is empty in production; "
            "no confidential topics are blocked for the profile agent.")
    # Schema changes are managed only by Alembic migrations, never at application startup.
    # Optional bootstrap credentials are only used when explicitly supplied in the environment.
    if settings.admin_email and settings.admin_password:
        db = SessionLocal()
        try:
            if db.query(AdminUser).count() == 0:
                db.add(AdminUser(email=settings.admin_email.lower(), password_hash=hash_password(settings.admin_password)))
                try:
                    db.commit()
                except IntegrityError:
                    # Parallel worker won the bootstrap race; the unique
                    # email constraint kept exactly one admin.
                    db.rollback()
                    logger.info("Bootstrap admin already created by another worker.")
                else:
                    logger.warning("Bootstrap admin created from environment; remove ADMIN_EMAIL/ADMIN_PASSWORD now.")
        finally:
            db.close()
    # Retention: daily purge claimed atomically so multiple workers are safe.
    async def _retention_worker():
        from app.services.retention import run_retention_if_due
        while True:
            try:
                db = SessionLocal()
                try:
                    await asyncio.to_thread(run_retention_if_due, db)
                finally:
                    db.close()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Retention cleanup failed")
            await asyncio.sleep(settings.retention_poll_seconds)
    retention_worker = asyncio.create_task(_retention_worker())
    # Notification outbox worker: sends queued email outside public requests.
    async def _outbox_worker():
        from app.services.notifications import process_outbox_once
        while True:
            try:
                db = SessionLocal()
                try:
                    await asyncio.to_thread(process_outbox_once, db)
                finally:
                    db.close()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Notification outbox worker failed")
            await asyncio.sleep(settings.notification_outbox_poll_seconds)
    worker = asyncio.create_task(_outbox_worker())
    try:
        yield
    finally:
        worker.cancel()
        retention_worker.cancel()
        for task in (worker, retention_worker):
            with suppress(asyncio.CancelledError):
                await task


_docs_enabled = settings.environment in {"development", "test"}
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Backend API for a dynamic personal portfolio and content management system.",
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Protection", "X-Agent-Session"],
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
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
    if settings.environment in {"staging", "production"}:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith(f"{settings.api_v1_prefix}/public/") and request.method == "GET":
        # The agent poll is private conversation data, and error
        # responses must never be publicly cached (a cached 404/500
        # would outlive the fix or the publish).
        if request.url.path.startswith(f"{settings.api_v1_prefix}/public/agent/"):
            response.headers["Cache-Control"] = "no-store"
        elif response.status_code < 400:
            response.headers.setdefault("Cache-Control", "public, max-age=60, stale-while-revalidate=300")
        else:
            response.headers["Cache-Control"] = "no-store"
    if request.url.path.startswith("/uploads/") and request.url.path.lower().endswith(".pdf"):
        response.headers["Content-Disposition"] = "attachment"
        response.headers["Content-Security-Policy"] = "sandbox"
    logger.info("request", extra={"request_id": request_id, "method": request.method,
                "path": request.url.path, "status": response.status_code})
    return response

app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(public.router, prefix=settings.api_v1_prefix)
app.include_router(admin.router, prefix=settings.api_v1_prefix)
app.include_router(media.router, prefix=settings.api_v1_prefix)
app.include_router(agent.public_router, prefix=settings.api_v1_prefix)
app.include_router(agent.admin_router, prefix=settings.api_v1_prefix)
settings.upload_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(settings.upload_path)), name="uploads")


@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    sitemap_url = f"{settings.public_site_url.rstrip('/')}/sitemap.xml"
    return PlainTextResponse(
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /api/v1/public/\n"
        "Disallow: /admin\n"
        "Disallow: /api/v1/admin/\n"
        "Disallow: /api/v1/auth/\n"
        "Disallow: /api/\n"
        f"Sitemap: {sitemap_url}\n"
    )


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(db: Session = Depends(get_db)):
    base_url = settings.public_site_url.rstrip("/")
    general = db.query(WebsiteSetting).filter(WebsiteSetting.key == "general").first()
    allow_arabic = not (general and isinstance(general.value, dict) and general.value.get("allow_arabic") is False)
    languages = ("en", "ar") if allow_arabic else ("en",)
    entries: list[tuple[str, str, str, datetime | None, str]] = []
    for language in languages:
        for path, frequency, priority in (
            ("", "weekly", "1.0"), ("/about", "monthly", "0.7"),
            ("/projects", "weekly", "0.8"), ("/research", "weekly", "0.8"),
            ("/blog", "weekly", "0.8"), ("/skills", "monthly", "0.6"),
            ("/contact", "yearly", "0.5"),
        ):
            entries.append((f"/{language}{path}", frequency, priority, None, path or "/"))
    for model, prefix in ((Project, "/projects/"), (ResearchItem, "/research/"), (Article, "/blog/"), (CustomPage, "/pages/")):
        rows = published(db.query(model.slug, model.updated_at), model).all()
        for slug, updated_at in rows:
            shared_path = f"{prefix}{quote(slug, safe='')}"
            for language in languages:
                entries.append((f"/{language}{shared_path}", "monthly", "0.6", updated_at, shared_path))
    xml_items = []
    for path, frequency, priority, updated_at, shared_path in entries:
        loc = escape(f"{base_url}{path}")
        lastmod = f"<lastmod>{updated_at.date().isoformat()}</lastmod>" if updated_at else ""
        alternates = "".join(
            f'<xhtml:link rel="alternate" hreflang="{alt_lang}" href="{escape(base_url + "/" + alt_lang + (shared_path if shared_path != "/" else ""))}" />'
            for alt_lang in languages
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

@app.get("/feed.xml", include_in_schema=False)
def articles_feed(db: Session = Depends(get_db)):
    base_url = settings.public_site_url.rstrip("/")
    rows = published(db.query(Article), Article).order_by(Article.created_at.desc()).limit(50).all()
    items = "".join(
        "<item>"
        f"<title>{escape(row.title or '')}</title>"
        f"<link>{escape(base_url + '/en/blog/' + quote(row.slug, safe=''))}</link>"
        f"<guid>{escape(base_url + '/en/blog/' + quote(row.slug, safe=''))}</guid>"
        f"<description>{escape(row.excerpt or '')}</description>"
        + (f"<pubDate>{format_datetime(row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC), usegmt=True)}</pubDate>" if row.created_at else "")
        + "</item>" for row in rows)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<rss version="2.0"><channel><title>Articles</title>'
           f"<link>{escape(base_url)}</link><description>Technical writing</description>"
           f"{items}</channel></rss>")
    return Response(content=xml, media_type="application/rss+xml")


_HEALTH_SCHEMA_CACHE: dict[str, float] = {}
_HEALTH_SCHEMA_TTL_SECONDS = 60.0


@app.get("/health", tags=["System"], response_model=HealthResponse, response_model_exclude_unset=True)
def health():
    """Cheap liveness/readiness probe.

    SELECT 1 runs every call; the table inspection (several catalog
    queries) is cached for a minute once the schema is ready, so
    orchestrator polling does not hammer the database catalog. A
    not-ready schema is rechecked on every call.
    """
    import time

    required_tables = {"admin_users", "projects", "custom_pages", "rate_limit_hits"}
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
            checked_at = _HEALTH_SCHEMA_CACHE.get("ready_at", 0.0)
            if time.monotonic() - checked_at > _HEALTH_SCHEMA_TTL_SECONDS:
                existing_tables = set(inspect(connection).get_table_names())
                if required_tables - existing_tables:
                    return JSONResponse(status_code=503, content={"status": "not_ready"})
                _HEALTH_SCHEMA_CACHE["ready_at"] = time.monotonic()
        return {"status": "ok", "schema": "ready"}
    except SQLAlchemyError:
        logger.exception("Database health check failed")
        return JSONResponse(status_code=503, content={"status": "error"})


@app.get("/", tags=["System"], response_model=RootResponse, response_model_exclude_unset=True)
def root():
    return {"name": settings.app_name, "health": "/health"}
