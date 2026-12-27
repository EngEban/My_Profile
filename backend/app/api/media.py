from io import BytesIO
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session
from app.api.deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.models import AdminUser, MediaAsset, Profile, Project, ResearchItem, Article, CustomPage
from app.schemas.content import MediaAltTextInput
from app.services.content import serialize, log_activity

router = APIRouter(prefix="/admin/media", tags=["Media Library"], dependencies=[Depends(get_current_admin)])

MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 8000

def _sanitize_image(content: bytes, ext: str) -> bytes:
    """Decode, bound dimensions, strip EXIF/metadata and re-encode images."""
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail="Image processing is unavailable") from exc
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
        with Image.open(BytesIO(content)) as image:
            if image.width > MAX_IMAGE_DIMENSION or image.height > MAX_IMAGE_DIMENSION or image.width * image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Image dimensions are too large")
            frames = getattr(image, "n_frames", 1)
            image = ImageOps.exif_transpose(image)
            out = BytesIO()
            if ext in {".jpg", ".jpeg"}:
                image.convert("RGB").save(out, format="JPEG", quality=88, optimize=True)
            elif ext == ".png":
                image.save(out, format="PNG", optimize=True)
            elif ext == ".webp":
                image.save(out, format="WEBP", quality=88)
            elif ext == ".gif":
                image.save(out, format="GIF", save_all=frames > 1)
            else:  # pragma: no cover
                raise HTTPException(status_code=415, detail="Unsupported image type")
            return out.getvalue()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=415, detail="The uploaded image could not be decoded") from exc
ALLOWED = {
    ".jpg": {"image/jpeg"}, ".jpeg": {"image/jpeg"}, ".png": {"image/png"},
    ".webp": {"image/webp"}, ".gif": {"image/gif"}, ".pdf": {"application/pdf"},
}


@router.post("/upload")
async def upload_media(file: UploadFile = File(...), db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    original = Path(file.filename or "upload").name
    ext = Path(original).suffix.lower()
    mime = (file.content_type or "").lower()
    if ext not in ALLOWED or mime not in ALLOWED[ext]:
        raise HTTPException(status_code=415, detail="Only JPG, PNG, WEBP, GIF and PDF files are allowed")
    content = await file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")
    if len(content) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File size exceeds {settings.max_upload_size_mb} MB")
    stored = f"{uuid4().hex}{ext}"
    signatures = {
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".jpeg": content.startswith(b"\xff\xd8\xff"),
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        ".webp": len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP",
        ".gif": content.startswith((b"GIF87a", b"GIF89a")),
        ".pdf": content.startswith(b"%PDF-"),
    }
    if not signatures.get(ext, False):
        raise HTTPException(status_code=415, detail="The file contents do not match the selected file type")
    if ext != ".pdf":
        content = _sanitize_image(content, ext)
    target = settings.upload_path / stored
    try:
        target.write_bytes(content)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Could not store the uploaded file") from exc
    media = MediaAsset(filename=original[:255], stored_name=stored, url=f"/uploads/{stored}", mime_type=mime, size_bytes=len(content))
    db.add(media)
    log_activity(db, "uploaded", "media", None, f"Uploaded media: {original}")
    db.commit()
    db.refresh(media)
    return serialize(media, db, False)


@router.patch("/{media_id}")
def update_media_alt_text(media_id: int, payload: MediaAltTextInput, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    media = db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media file not found")
    media.alt_text = payload.alt_text.strip() or None
    log_activity(db, "updated", "media", media.id, f"Updated alternative text for media #{media.id}")
    db.commit()
    db.refresh(media)
    return serialize(media, db, False)


@router.delete("/{media_id}")
def delete_media(media_id: int, db: Session = Depends(get_db)):
    media = db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media file not found")
    gallery_references = any(media_id in (project.media_ids or []) for project in db.query(Project).all())
    references = [
        int(gallery_references),
        db.query(Profile).filter((Profile.avatar_media_id == media_id) | (Profile.cv_media_id == media_id)).count(),
        db.query(Project).filter(Project.cover_media_id == media_id).count(),
        db.query(ResearchItem).filter((ResearchItem.cover_media_id == media_id) | (ResearchItem.pdf_media_id == media_id)).count(),
        db.query(Article).filter((Article.cover_media_id == media_id) | (Article.social_image_media_id == media_id)).count(),
        db.query(CustomPage).filter(CustomPage.social_image_media_id == media_id).count(),
        sum(1 for page in db.query(CustomPage.blocks).all() for block in (page[0] or []) if isinstance(block, dict) and str(block.get("media_id")) == str(media_id)),
    ]
    if any(references):
        raise HTTPException(status_code=409, detail="This file is being used by published or saved content. Remove its references first.")
    path = settings.upload_path / media.stored_name
    db.delete(media)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # Orphan file is safer than a dangling DB reference.
    return {"message": "Media file deleted"}
