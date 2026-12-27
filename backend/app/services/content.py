import re
import unicodedata
from sqlalchemy import or_
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.models import ActivityLog, MediaAsset, RateLimitHit, ContentRevision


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
        for key in ("cover_media_id", "avatar_media_id", "cv_media_id", "pdf_media_id", "social_image_media_id"):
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
            block_media_ids = {int(block.get("media_id")) for block in blocks if isinstance(block, dict) and str(block.get("media_id", "")).isdigit()}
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


def serialize_many(rows, db: Session, include_media: bool = True) -> list[dict]:
    rows = list(rows)
    if not include_media or not rows:
        return [serialize(row, db, include_media) for row in rows]
    media_ids: set[int] = set()
    for row in rows:
        for key in ("cover_media_id", "avatar_media_id", "cv_media_id", "pdf_media_id", "social_image_media_id"):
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
    media_map = {asset.id: asset for asset in assets}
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


def create_record(db: Session, model, payload: dict, entity_name: str):
    if hasattr(model, "status") and payload.get("status") not in (None, "draft", "published", "archived"):
        raise HTTPException(status_code=422, detail="Status must be draft, published, or archived")
    if hasattr(model, "slug"):
        payload["slug"] = unique_slug(db, model, payload.get("slug"), payload.get("title", entity_name))
    row = model(**payload)
    db.add(row)
    db.flush()
    record_revision(db, row, entity_name, "created")
    log_activity(db, "created", entity_name, row.id, f"Created {entity_name}: {getattr(row, 'title', getattr(row, 'name', row.id))}")
    db.commit()
    db.refresh(row)
    return row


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
    db.commit()
    db.refresh(row)
    return row


def delete_record(db: Session, model, record_id: int, entity_name: str):
    """Soft-delete when the model supports it; a revision snapshot is kept either way."""
    from datetime import datetime, timezone
    row = db.get(model, record_id)
    if not row or getattr(row, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    record_revision(db, row, entity_name, "before_delete")
    if hasattr(row, "deleted_at"):
        row.deleted_at = datetime.now(timezone.utc)
    else:
        db.delete(row)
    log_activity(db, "deleted", entity_name, record_id, f"Deleted {entity_name} #{record_id}")
    db.commit()


def restore_record(db: Session, model, record_id: int, entity_name: str):
    row = db.get(model, record_id)
    if not row or not hasattr(row, "deleted_at"):
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    if row.deleted_at is None:
        raise HTTPException(status_code=409, detail=f"{entity_name} is not deleted")
    record_revision(db, row, entity_name, "before_restore")
    row.deleted_at = None
    log_activity(db, "restored", entity_name, record_id, f"Restored {entity_name} #{record_id}")
    db.commit()
    db.refresh(row)
    return row


def restore_revision(db: Session, model, revision, entity_name: str):
    """Apply a stored snapshot back onto its row (creating it again if purged)."""
    from datetime import datetime
    row = db.get(model, revision.entity_id)
    if row is None:
        row = model()
        db.add(row)
    else:
        record_revision(db, row, entity_name, "before_revision_restore")
    allowed = {column.name for column in model.__table__.columns}
    for key, value in (revision.snapshot or {}).items():
        if key not in allowed:
            continue
        column = model.__table__.columns[key]
        if value is not None and str(column.type).startswith("DATETIME") and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                continue
        setattr(row, key, value)
    if hasattr(row, "deleted_at"):
        row.deleted_at = None
    log_activity(db, "restored", entity_name, revision.entity_id,
                 f"Restored {entity_name} #{revision.entity_id} from revision {revision.id}")
    db.commit()
    db.refresh(row)
    return row


def rate_limit_exceeded(db: Session, scope: str, key_hash: str, limit: int, window_seconds: int) -> bool:
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=window_seconds)
    count = db.query(RateLimitHit.id).filter(
        RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash, RateLimitHit.created_at >= cutoff
    ).count()
    return count >= limit


def record_rate_limit_hit(db: Session, scope: str, key_hash: str, window_seconds: int, *, commit: bool = True) -> None:
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(window_seconds * 2, 3600))
    db.query(RateLimitHit).filter(RateLimitHit.created_at < cutoff).delete(synchronize_session=False)
    db.add(RateLimitHit(scope=scope, key_hash=key_hash))
    if commit:
        db.commit()
    else:
        db.flush()


def reset_rate_limit(db: Session, scope: str, key_hash: str) -> None:
    db.query(RateLimitHit).filter(RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash).delete(synchronize_session=False)
    db.commit()


# --- Public DTO allowlists (H3): never expose every column publicly. ---
PUBLIC_FIELDS = {
    "profiles": {"id","display_name","display_name_ar","professional_title","professional_title_ar",
        "headline","headline_ar","bio","bio_ar","about","about_ar","professional_summary",
        "professional_summary_ar","location","location_ar","email","interests","interests_ar",
        "career_goals","career_goals_ar","social_links","homepage_sections","avatar_media_id","cv_media_id"},
    "projects": None, "research_items": None, "articles": None, "skills": None,
    "experiences": None, "education": None, "certifications": None, "custom_pages": None,
}
PUBLIC_HIDDEN = {"phone", "created_at", "updated_at", "deleted_at", "mfa_secret_encrypted", "mfa_enabled"}
PUBLIC_LIST_OMIT = {"description","description_ar","problem","problem_ar","solution","solution_ar",
    "contribution","contribution_ar","architecture","architecture_ar","engineering_decisions",
    "engineering_decisions_ar","challenges","challenges_ar","results","results_ar","abstract",
    "abstract_ar","methodology","methodology_ar","findings","findings_ar","content","content_ar",
    "blocks","references","related_project_ids","media_ids","gallery_media"}
PUBLIC_SETTINGS = {
    "general": {"website_title","website_description","default_language","allow_arabic","footer_text"},
    "seo": {"title","description","canonical_url"},
}

def serialize_public(row, db: Session, detail: bool = True) -> dict:
    data = serialize(row, db)
    allowed = PUBLIC_FIELDS.get(row.__tablename__)
    if allowed is not None:
        data = {k: v for k, v in data.items() if k in allowed or k.endswith("_media") or k in
                {"avatar","cv","cover_media","cover_media_alt","gallery_media"}}
    data = {k: v for k, v in data.items() if k not in PUBLIC_HIDDEN}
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
    if not detail:
        data = {k: v for k, v in data.items() if k not in PUBLIC_LIST_OMIT}
    return data

def serialize_public_many(rows, db: Session, detail: bool = False) -> list[dict]:
    return [serialize_public(row, db, detail=detail) for row in rows]

def public_settings(rows) -> dict:
    out = {}
    for item in rows:
        allowed = PUBLIC_SETTINGS.get(item.key)
        if allowed is None or not isinstance(item.value, dict):
            continue
        out[item.key] = {k: v for k, v in item.value.items() if k in allowed}
    return out
