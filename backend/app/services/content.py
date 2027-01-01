import re
import threading
import unicodedata
from datetime import UTC

from fastapi import HTTPException
from sqlalchemy import DateTime, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ActivityLog, ContentRevision, MediaAsset, Profile, RateLimitHit


def slugify(value: str) -> str:
    # Preserve Unicode letters (including Arabic) so non-Latin titles still get
    # meaningful, shareable slugs instead of every title becoming "content".
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    value = re.sub(r"[^\w]+", "-", value, flags=re.UNICODE)
    value = re.sub(r"[-_]+", "-", value).strip("-")
    return value or "content"


def unique_slug(db: Session, model, desired: str | None, title: str, current_id: int | None = None) -> str:
    base = slugify(desired or title)[:200].strip("-") or "content"
    candidate = base
    n = 2
    while True:
        query = db.query(model).filter(model.slug == candidate)
        if current_id is not None:
            query = query.filter(model.id != current_id)
        if not query.first():
            return candidate
        candidate = f"{base[:200 - len(str(n)) - 1]}-{n}"
        n += 1


def log_activity(db: Session, action: str, entity_type: str, entity_id: int | None, description: str):
    db.add(ActivityLog(action=action, entity_type=entity_type, entity_id=entity_id, description=description))


def media_srcset(media) -> str:
    """Responsive srcset string from generated variants, original as fallback."""
    if media is None:
        return ""
    parts = []
    for variant in (getattr(media, "variants", None) or []):
        if isinstance(variant, dict) and variant.get("url") and variant.get("width"):
            parts.append(f"{variant['url']} {int(variant['width'])}w")
    if getattr(media, "width", None):
        parts.append(f"{media.url} {int(media.width)}w")
    return ", ".join(parts)


def snapshot_row(row) -> dict:
    data = {}
    for column in row.__table__.columns:
        value = getattr(row, column.name)
        data[column.name] = value.isoformat() if hasattr(value, "isoformat") else value
    return data


# Contact messages carry visitor PII; never snapshot them into revisions.
NO_REVISION_ENTITIES = {"message"}


def not_deleted(query, model):
    """Shared 'not soft-deleted' filter for public and dashboard queries."""
    if hasattr(model, "deleted_at"):
        query = query.filter(model.deleted_at.is_(None))
    return query


def published(query, model):
    """Shared 'published and not soft-deleted' filter."""
    query = not_deleted(query, model)
    if hasattr(model, "status"):
        query = query.filter(model.status == "published")
    return query


def record_revision(db: Session, row, entity_name: str, action: str) -> None:
    if entity_name in NO_REVISION_ENTITIES:
        return
    db.add(ContentRevision(entity_type=entity_name, entity_id=row.id, action=action,
                           snapshot=snapshot_row(row)))


def serialize(row, db: Session, include_media: bool = True, media_map: dict[int, MediaAsset] | None = None) -> dict:
    data = {column.name: getattr(row, column.name) for column in row.__table__.columns}
    for key, value in list(data.items()):
        if hasattr(value, "isoformat"):
            data[key] = value.isoformat()
    if include_media:
        for key in ("cover_media_id", "avatar_media_id", "cv_media_id", "pdf_media_id", "social_image_media_id", "video_media_id"):
            media_id = data.get(key)
            if media_id:
                media = media_map.get(media_id) if media_map is not None else db.get(MediaAsset, media_id)
                data[key.replace("_id", "")] = media.url if media else None
                if key == "cover_media_id":
                    data["cover_media_alt"] = (media.alt_text or media.filename) if media else ""
                    data["cover_media_srcset"] = media_srcset(media) if media else ""
                    data["cover_media_width"] = media.width if media else None
                    data["cover_media_height"] = media.height if media else None
                if key == "avatar_media_id":
                    data["avatar_srcset"] = media_srcset(media) if media else ""
        media_ids = data.get("media_ids")
        if isinstance(media_ids, list) and media_ids:
            if media_map is not None:
                by_id = media_map
            else:
                assets = db.query(MediaAsset).filter(MediaAsset.id.in_(media_ids)).all()
                by_id = {asset.id: asset for asset in assets}
            data["gallery_media"] = [
                {"id": media_id, "url": by_id[media_id].url, "filename": by_id[media_id].filename,
                 "alt_text": by_id[media_id].alt_text or by_id[media_id].filename,
                 "srcset": media_srcset(by_id[media_id]), "width": by_id[media_id].width,
                 "height": by_id[media_id].height}
                for media_id in media_ids if media_id in by_id
            ]
        else:
            data["gallery_media"] = []
        if row.__tablename__ == "custom_pages":
            blocks = data.get("blocks") or []
            block_media_ids = {int(str(block.get("media_id"))) for block in blocks if isinstance(block, dict) and str(block.get("media_id", "")).isdigit()}
            block_media_map = media_map or {}
            missing_ids = block_media_ids - set(block_media_map)
            if missing_ids:
                block_media = db.query(MediaAsset).filter(MediaAsset.id.in_(missing_ids)).all()
                block_media_map = {**block_media_map, **{asset.id: asset for asset in block_media}}
            enriched_blocks = []
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                item = dict(block)
                media = block_media_map.get(int(item["media_id"])) if str(item.get("media_id", "")).isdigit() else None
                if media:
                    item["media_url"] = media.url
                    item["media_alt"] = media.alt_text or media.filename
                enriched_blocks.append(item)
            data["blocks"] = enriched_blocks
    return data


def media_map_for(rows, db: Session) -> dict[int, MediaAsset]:
    """One batched media lookup shared by every row in a list (no N+1)."""
    media_ids: set[int] = set()
    for row in rows:
        for key in ("cover_media_id", "avatar_media_id", "cv_media_id", "pdf_media_id", "social_image_media_id", "video_media_id"):
            media_id = getattr(row, key, None)
            if media_id:
                media_ids.add(int(media_id))
        values = getattr(row, "media_ids", None)
        if isinstance(values, list):
            media_ids.update(int(value) for value in values if str(value).isdigit())
        if getattr(row, "__tablename__", "") == "custom_pages":
            blocks = getattr(row, "blocks", None) or []
            media_ids.update(
                int(block["media_id"])
                for block in blocks
                if isinstance(block, dict) and str(block.get("media_id", "")).isdigit()
            )
    assets = db.query(MediaAsset).filter(MediaAsset.id.in_(media_ids)).all() if media_ids else []
    return {asset.id: asset for asset in assets}


def serialize_many(rows, db: Session, include_media: bool = True) -> list[dict]:
    rows = list(rows)
    if not include_media or not rows:
        return [serialize(row, db, include_media) for row in rows]
    media_map = media_map_for(rows, db)
    return [serialize(row, db, True, media_map) for row in rows]


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_query(db: Session, model, search: str | None = None, status: str | None = None, category: str | None = None, include_deleted: bool = False, deleted_only: bool = False):
    query = db.query(model)
    if deleted_only and hasattr(model, "deleted_at"):
        query = query.filter(model.deleted_at.is_not(None))
    elif not include_deleted:
        query = not_deleted(query, model)
    if status and hasattr(model, "status"):
        query = query.filter(model.status == status)
    if category and hasattr(model, "category"):
        query = query.filter(model.category == category)
    if search:
        columns = [getattr(model, field) for field in (
            "title", "title_ar", "excerpt", "excerpt_ar", "abstract", "abstract_ar",
            "content", "content_ar", "description", "description_ar", "methodology", "methodology_ar",
            "findings", "findings_ar", "name", "name_ar", "role", "role_ar",
            "organization", "organization_ar", "institution", "institution_ar", "degree", "degree_ar",
            "field_of_study", "field_of_study_ar", "category", "email", "subject"
        ) if hasattr(model, field)]
        if columns:
            query = query.filter(or_(*[column.ilike(f"%{escape_like(search.strip())}%", escape="\\") for column in columns]))
    return query


def _conflict(entity_name: str) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail=f"{entity_name} conflicts with an existing record; reload and retry")


def create_record(db: Session, model, payload: dict, entity_name: str):
    if hasattr(model, "status") and payload.get("status") not in (None, "draft", "published", "archived"):
        raise HTTPException(status_code=422, detail="Status must be draft, published, or archived")
    # unique_slug is check-then-insert: a parallel create can claim the
    # same slug first. Retry with a freshly uniquified slug (the same
    # suffixing a visible conflict already gets) instead of a 500.
    for _attempt in range(3):
        data = dict(payload)
        if hasattr(model, "slug"):
            data["slug"] = unique_slug(db, model, data.get("slug"), data.get("title", entity_name))
        row = model(**data)
        db.add(row)
        try:
            db.flush()
            record_revision(db, row, entity_name, "created")
            log_activity(db, "created", entity_name, row.id, f"Created {entity_name}: {getattr(row, 'title', getattr(row, 'name', row.id))}")
            db.commit()
        except IntegrityError:
            db.rollback()
            if not hasattr(model, "slug"):
                raise _conflict(entity_name) from None
            continue
        db.refresh(row)
        return row
    raise _conflict(entity_name)


def update_record(db: Session, model, record_id: int, payload: dict, entity_name: str):
    row = db.get(model, record_id)
    if not row or getattr(row, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    record_revision(db, row, entity_name, "before_update")
    if hasattr(model, "status") and payload.get("status") not in (None, "draft", "published", "archived"):
        raise HTTPException(status_code=422, detail="Status must be draft, published, or archived")
    if hasattr(model, "slug") and ("slug" in payload or "title" in payload):
        payload["slug"] = unique_slug(db, model, payload.get("slug", row.slug), payload.get("title", row.title), row.id)
    allowed = {column.name for column in model.__table__.columns} - {"id", "created_at", "updated_at", "deleted_at"}
    for key, value in payload.items():
        if key in allowed:
            setattr(row, key, value)
    log_activity(db, "updated", entity_name, row.id, f"Updated {entity_name} #{row.id}")
    try:
        db.commit()
    except IntegrityError:
        # Slug (or FK) claimed by a parallel write between check and commit.
        db.rollback()
        raise _conflict(entity_name) from None
    db.refresh(row)
    return row


def delete_record(db: Session, model, record_id: int, entity_name: str):
    """Soft-delete when the model supports it; a revision snapshot is kept either way."""
    from datetime import datetime
    row = db.get(model, record_id)
    if not row or getattr(row, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    record_revision(db, row, entity_name, "before_delete")
    if hasattr(row, "deleted_at"):
        row.deleted_at = datetime.now(UTC)
    else:
        db.delete(row)
    log_activity(db, "deleted", entity_name, record_id, f"Deleted {entity_name} #{record_id}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflict(entity_name) from None


def restore_record(db: Session, model, record_id: int, entity_name: str):
    row = db.get(model, record_id)
    if not row or not hasattr(row, "deleted_at"):
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    if row.deleted_at is None:
        raise HTTPException(status_code=409, detail=f"{entity_name} is not deleted")
    record_revision(db, row, entity_name, "before_restore")
    row.deleted_at = None
    log_activity(db, "restored", entity_name, record_id, f"Restored {entity_name} #{record_id}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflict(entity_name) from None
    db.refresh(row)
    return row


def restore_revision(db: Session, model, revision, entity_name: str):
    """Apply a stored snapshot back onto its row (creating it again if purged).

    Conflicts are clean errors, never 500s: a slug now owned by another
    row is a 409, and media references whose asset was deleted since the
    snapshot are cleared (the file is gone either way) instead of
    violating the foreign key.
    """
    from datetime import datetime
    snapshot = dict(revision.snapshot or {})
    if hasattr(model, "slug") and snapshot.get("slug"):
        clash = (db.query(model.id)
                 .filter(model.slug == snapshot["slug"], model.id != revision.entity_id)
                 .first())
        if clash:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot restore: slug '{snapshot['slug']}' is now used by another {entity_name}")
    media_fk_keys = [key for key in ("cover_media_id", "avatar_media_id", "cv_media_id",
                                     "pdf_media_id", "social_image_media_id", "video_media_id")
                     if snapshot.get(key)]
    if media_fk_keys:
        wanted = {int(snapshot[key]) for key in media_fk_keys}
        existing = {row[0] for row in db.query(MediaAsset.id)
                    .filter(MediaAsset.id.in_(wanted)).all()}
        for key in media_fk_keys:
            if int(snapshot[key]) not in existing:
                snapshot[key] = None
    if isinstance(snapshot.get("media_ids"), list) and snapshot["media_ids"]:
        wanted = {int(v) for v in snapshot["media_ids"] if str(v).isdigit()}
        existing = {row[0] for row in db.query(MediaAsset.id)
                    .filter(MediaAsset.id.in_(wanted)).all()} if wanted else set()
        snapshot["media_ids"] = [v for v in snapshot["media_ids"]
                                  if str(v).isdigit() and int(v) in existing]
    row = db.get(model, revision.entity_id)
    if row is None:
        row = model()
        db.add(row)
    else:
        record_revision(db, row, entity_name, "before_revision_restore")
    allowed = {column.name for column in model.__table__.columns}
    for key, value in snapshot.items():
        if key not in allowed:
            continue
        column = model.__table__.columns[key]
        # isinstance, not a type-name prefix: PostgreSQL renders the type
        # as TIMESTAMP WITH TIME ZONE, SQLite as DATETIME.
        if value is not None and isinstance(column.type, DateTime) and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                continue
        setattr(row, key, value)
    if hasattr(row, "deleted_at"):
        row.deleted_at = None
    log_activity(db, "restored", entity_name, revision.entity_id,
                 f"Restored {entity_name} #{revision.entity_id} from revision {revision.id}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflict(entity_name) from None
    db.refresh(row)
    return row


def get_profile(db: Session) -> Profile | None:
    """The singleton profile, deterministically the oldest row."""
    return db.query(Profile).order_by(Profile.id.asc()).first()


PROFILE_DEFAULTS = {
    "display_name": "Eban Tbail",
    "display_name_ar": "إيبان طبيل",
    "professional_title": "Software & AI Engineer",
    "professional_title_ar": "مهندس برمجيات وذكاء اصطناعي",
    "headline": "Intelligent systems, carefully crafted.",
    "headline_ar": "أنظمة ذكية، مصنوعة بإتقان",
}


def get_or_create_profile(db: Session) -> Profile:
    """Fetch the singleton profile, creating it race-safely.

    The unique singleton_key constraint (migration 0011) makes a parallel
    first-create lose with IntegrityError; the loser then reads the
    winner's row instead of creating a duplicate profile.
    """
    profile = get_profile(db)
    if profile is not None:
        # Backfill identity blanks so admin, readiness and the public
        # fallback tell one story instead of "empty CMS, full site".
        changed = False
        for field, value in PROFILE_DEFAULTS.items():
            if not str(getattr(profile, field) or "").strip():
                setattr(profile, field, value)
                changed = True
        if changed:
            db.commit()
            db.refresh(profile)
        return profile
    profile = Profile(**PROFILE_DEFAULTS)
    db.add(profile)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = get_profile(db)
        if existing is None:  # pragma: no cover - winner vanished again
            raise _conflict("profile") from None
        return existing
    db.refresh(profile)
    return profile


def rate_limit_exceeded(db: Session, scope: str, key_hash: str, limit: int, window_seconds: int) -> bool:
    from datetime import datetime, timedelta
    cutoff = datetime.now(UTC) - timedelta(seconds=window_seconds)
    count = db.query(RateLimitHit.id).filter(
        RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash, RateLimitHit.created_at >= cutoff
    ).count()
    return count >= limit


def record_rate_limit_hit(db: Session, scope: str, key_hash: str, window_seconds: int, *, commit: bool = True) -> None:
    from datetime import datetime, timedelta
    cutoff = datetime.now(UTC) - timedelta(seconds=max(window_seconds * 2, 3600))
    db.query(RateLimitHit).filter(RateLimitHit.created_at < cutoff).delete(synchronize_session=False)
    db.add(RateLimitHit(scope=scope, key_hash=key_hash))
    if commit:
        db.commit()
    else:
        db.flush()


def reset_rate_limit(db: Session, scope: str, key_hash: str) -> None:
    db.query(RateLimitHit).filter(RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash).delete(synchronize_session=False)
    db.commit()


# Serializes check-and-record within one process (SQLite deployments).
# Postgres additionally takes a per-scope advisory transaction lock, so
# the check is atomic across workers there too.
_RATE_LIMIT_LOCK = threading.Lock()


def try_acquire_rate_limit(db: Session, scopes, *, commit: bool = True) -> list[int] | None:
    """Atomically check every (scope, key_hash, limit, window) and record
    one hit per scope, or record nothing and return None when any scope
    is at its limit.

    Callers record the attempt *before* the expensive verification and
    release their own hit(s) on success (release_rate_limit_hits), so a
    parallel burst cannot slip past the limit between check and record.
    With commit=False the hits join the caller's transaction; the
    Postgres advisory lock is transaction-scoped and still serializes
    concurrent acquirers until that transaction ends.
    """
    from datetime import datetime, timedelta
    scopes = list(scopes)
    with _RATE_LIMIT_LOCK:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            for scope, key_hash, _limit, _window in sorted(scopes):
                db.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                    {"k": f"rate-limit:{scope}:{key_hash}"})
        now = datetime.now(UTC)
        for scope, key_hash, limit, window_seconds in scopes:
            count = db.query(RateLimitHit.id).filter(
                RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash,
                RateLimitHit.created_at >= now - timedelta(seconds=window_seconds),
            ).count()
            if count >= limit:
                if commit:
                    # Release the advisory lock / read transaction now.
                    # With commit=False the caller's pending work must
                    # survive, so leave its transaction untouched.
                    db.rollback()
                return None
        hits = [RateLimitHit(scope=scope, key_hash=key_hash)
                for scope, key_hash, _limit, _window in scopes]
        db.add_all(hits)
        db.flush()
        ids = [hit.id for hit in hits]
        if commit:
            db.commit()
        return ids


def release_rate_limit_hits(db: Session, hit_ids) -> None:
    """Delete hits recorded by try_acquire_rate_limit (success path).

    No commit: the caller's success transaction commits the release.
    """
    ids = [hit_id for hit_id in (hit_ids or []) if hit_id]
    if ids:
        db.query(RateLimitHit).filter(RateLimitHit.id.in_(ids)).delete(
            synchronize_session=False)


# --- Public DTO allowlists (H3): never expose every column publicly. ---
PUBLIC_FIELDS = {
    "profiles": {"id","display_name","display_name_ar","professional_title","professional_title_ar",
        "headline","headline_ar","bio","bio_ar","about","about_ar","professional_summary",
        "professional_summary_ar","location","location_ar","email","interests","interests_ar",
        "career_goals","career_goals_ar","social_links","homepage_sections"},
    "projects": None, "research_items": None, "articles": None, "skills": None,
    "experiences": None, "education": None, "certifications": None, "custom_pages": None,
}
# Internal bookkeeping the public frontend never reads (verified against
# frontend/src/pages/public, layouts/PublicLayout and site/): publication
# status (only published rows are served), ordering/visibility flags,
# gallery media id lists (resolved gallery_media URLs are served on
# detail), and the profile singleton guard.
PUBLIC_HIDDEN = {"phone", "created_at", "updated_at", "deleted_at", "mfa_secret_encrypted",
                 "mfa_enabled", "status", "sort_order", "is_visible", "show_in_navigation",
                 "navigation_order", "media_ids", "singleton_key"}
PUBLIC_LIST_OMIT = {"description","description_ar","problem","problem_ar","solution","solution_ar",
    "contribution","contribution_ar","architecture","architecture_ar","engineering_decisions",
    "engineering_decisions_ar","challenges","challenges_ar","results","results_ar","abstract",
    "abstract_ar","methodology","methodology_ar","findings","findings_ar","content","content_ar",
    "blocks","references","related_project_ids","media_ids","gallery_media",
    # SEO fields are only consumed by detail pages (useSeo), not lists.
    "seo_title","seo_description"}
PUBLIC_SETTINGS = {
    "general": {"website_title","website_description","default_language","allow_arabic","footer_text"},
    "seo": {"title","description","canonical_url"},
}

def serialize_public(row, db: Session, detail: bool = True,
                     media_map: dict[int, MediaAsset] | None = None) -> dict:
    data = serialize(row, db, media_map=media_map)
    allowed = PUBLIC_FIELDS.get(row.__tablename__)
    if allowed is not None:
        data = {k: v for k, v in data.items() if k in allowed or k.endswith("_media") or k in
                {"avatar","cv","cover_media","cover_media_alt","gallery_media"}}
    data = {k: v for k, v in data.items() if k not in PUBLIC_HIDDEN}
    # Raw media foreign keys are admin bookkeeping; the public payload
    # carries the resolved URLs (cover_media/avatar/cv/...) instead.
    data = {k: v for k, v in data.items() if not k.endswith("_media_id")}
    # Sanitize any legacy unsafe links on the way out as defence in depth.
    from app.schemas.content import validate_safe_url
    for key in ("documentation_url","github_url","live_url","paper_url","credential_url"):
        if data.get(key):
            try:
                data[key] = validate_safe_url(str(data[key]))
            except ValueError:
                data[key] = ""
    for key in ("social_links", "references"):
        if isinstance(data.get(key), list):
            cleaned = []
            for item in data[key]:
                if isinstance(item, dict) and item.get("url"):
                    try:
                        item = {**item, "url": validate_safe_url(str(item["url"]))}
                    except ValueError:
                        item = {**item, "url": ""}
                cleaned.append(item)
            data[key] = cleaned
    if row.__tablename__ == "profiles":
        for field, value in PROFILE_DEFAULTS.items():
            if not str(data.get(field) or "").strip():
                data[field] = value
    if not detail:
        data = {k: v for k, v in data.items() if k not in PUBLIC_LIST_OMIT}
    return data

def serialize_public_many(rows, db: Session, detail: bool = False) -> list[dict]:
    rows = list(rows)
    if not rows:
        return []
    # One shared media_map for the whole list: previously every row
    # re-queried its cover/gallery media (N+1 on public lists).
    media_map = media_map_for(rows, db)
    return [serialize_public(row, db, detail=detail, media_map=media_map) for row in rows]

def public_settings(rows) -> dict:
    out = {}
    for item in rows:
        allowed = PUBLIC_SETTINGS.get(item.key)
        if allowed is None or not isinstance(item.value, dict):
            continue
        out[item.key] = {k: v for k, v in item.value.items() if k in allowed}
    return out
