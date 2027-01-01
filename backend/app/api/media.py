from contextlib import suppress
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.models import AdminUser, Article, CustomPage, MediaAsset, Profile, Project, ResearchItem
from app.schemas.content import MediaAltTextInput
from app.schemas.responses import MediaRecordResponse, MessageResponse
from app.services.content import log_activity, serialize

router = APIRouter(prefix="/admin/media", tags=["Media Library"], dependencies=[Depends(get_current_admin)])

MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 8000

VARIANT_WIDTHS = (480, 960, 1440)


def _sanitize_image(content: bytes, ext: str):
    """Decode, bound dimensions, strip EXIF/metadata, re-encode, and build
    responsive WebP variants. Returns (bytes, width, height, [(width, bytes)])."""
    try:
        from PIL import Image, ImageOps, ImageSequence
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail="Image processing is unavailable") from exc
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
        with Image.open(BytesIO(content)) as image:
            total_pixels = 0
            frames = []
            durations = []
            for frame in ImageSequence.Iterator(image):
                if frame.width > MAX_IMAGE_DIMENSION or frame.height > MAX_IMAGE_DIMENSION:
                    raise HTTPException(status_code=413, detail="Image dimensions are too large")
                total_pixels += frame.width * frame.height
                if total_pixels > MAX_IMAGE_PIXELS:
                    raise HTTPException(status_code=413, detail="Image dimensions are too large")
                durations.append(frame.info.get("duration", image.info.get("duration", 100)))
                frames.append(frame.copy())
            loop = image.info.get("loop", 0)
            first = ImageOps.exif_transpose(frames[0]) if len(frames) == 1 else frames[0]
            width, height = first.width, first.height
            variants = []
            if ext != ".gif":
                for target in VARIANT_WIDTHS:
                    if target < width:
                        resized_frames = []
                        for frame in frames:
                            resized = frame.copy()
                            resized.thumbnail((target, target * 4), Image.Resampling.LANCZOS)
                            if resized.mode in {"RGBA", "LA"} or (resized.mode == "P" and "transparency" in resized.info):
                                resized = resized.convert("RGBA")
                            elif resized.mode != "RGB":
                                resized = resized.convert("RGB")
                            resized_frames.append(resized)
                        vout = BytesIO()
                        if len(resized_frames) > 1:
                            resized_frames[0].save(vout, format="WEBP", quality=82, save_all=True,
                                                   append_images=resized_frames[1:], duration=durations, loop=loop)
                        else:
                            resized_frames[0].save(vout, format="WEBP", quality=82)
                        variants.append((resized_frames[0].width, vout.getvalue()))
            out = BytesIO()
            if ext in {".jpg", ".jpeg"}:
                first.convert("RGB").save(out, format="JPEG", quality=88, optimize=True)
            elif ext == ".png":
                first.save(out, format="PNG", optimize=True)
            elif ext == ".webp":
                if len(frames) > 1:
                    frames[0].save(out, format="WEBP", quality=88, save_all=True,
                                   append_images=frames[1:], duration=durations, loop=loop)
                else:
                    first.save(out, format="WEBP", quality=88)
            elif ext == ".gif":
                if len(frames) > 1:
                    frames[0].save(out, format="GIF", save_all=True,
                                   append_images=frames[1:], duration=durations, loop=loop)
                else:
                    first.save(out, format="GIF")
            else:  # pragma: no cover
                raise HTTPException(status_code=415, detail="Unsupported image type")
            return out.getvalue(), width, height, variants
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=415, detail="The uploaded image could not be decoded") from exc


ALLOWED = {
    ".jpg": {"image/jpeg"}, ".jpeg": {"image/jpeg"}, ".png": {"image/png"},
    ".webp": {"image/webp"}, ".gif": {"image/gif"}, ".pdf": {"application/pdf"},
    ".mp4": {"video/mp4"}, ".webm": {"video/webm"},
}
VIDEO_EXTENSIONS = {".mp4", ".webm"}


def _video_signature_ok(ext: str, head: bytes) -> bool:
    if ext == ".mp4":
        return len(head) >= 12 and head[4:8] == b"ftyp"
    if ext == ".webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")  # EBML header
    return False



def _store_video(file, db, original, ext, mime, stored):
    """Stream a video to disk in chunks (never whole-file in memory),
    validating magic bytes from the first chunk and the size cap."""
    limit = settings.max_video_upload_size_mb * 1024 * 1024
    target = settings.upload_path / stored
    total = 0
    try:
        with target.open("wb") as out:
            first = True
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                if first:
                    if not _video_signature_ok(ext, chunk):
                        raise HTTPException(status_code=415, detail="The file contents do not match the selected file type")
                    first = False
                total += len(chunk)
                if total > limit:
                    raise HTTPException(status_code=413, detail=f"Video size exceeds {settings.max_video_upload_size_mb} MB")
                out.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except OSError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Could not store the uploaded file") from exc
    if total == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The uploaded file is empty")
    media = MediaAsset(filename=original[:255], stored_name=stored, url=f"/uploads/{stored}", mime_type=mime,
                       size_bytes=total, width=None, height=None, variants=[])
    db.add(media)
    log_activity(db, "uploaded", "media", None, f"Uploaded media: {original}")
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Could not store the uploaded file") from exc
    db.refresh(media)
    return serialize(media, db, False)

@router.post("/upload", response_model=MediaRecordResponse, response_model_exclude_unset=True)
def upload_media(file: UploadFile = File(...), db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    original = Path(file.filename or "upload").name
    ext = Path(original).suffix.lower()
    mime = (file.content_type or "").lower()
    if ext not in ALLOWED or mime not in ALLOWED[ext]:
        raise HTTPException(status_code=415, detail="Only JPG, PNG, WEBP, GIF, PDF, MP4 and WebM files are allowed")
    stored = f"{uuid4().hex}{ext}"
    if ext in VIDEO_EXTENSIONS:
        return _store_video(file, db, original, ext, mime, stored)
    content = file.file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")
    if len(content) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File size exceeds {settings.max_upload_size_mb} MB")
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
    width = height = None
    variant_files = []
    if ext != ".pdf":
        content, width, height, variants = _sanitize_image(content, ext)
        stem = stored.rsplit(".", 1)[0]
        for variant_width, variant_bytes in variants:
            variant_name = f"{stem}-{variant_width}.webp"
            variant_files.append({"url": f"/uploads/{variant_name}", "width": variant_width,
                                  "_bytes": variant_bytes, "_name": variant_name})
    target = settings.upload_path / stored
    try:
        target.write_bytes(content)
        for variant in variant_files:
            (settings.upload_path / variant["_name"]).write_bytes(variant["_bytes"])
    except OSError as exc:
        for candidate in [target, *[settings.upload_path / v["_name"] for v in variant_files]]:
            candidate.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Could not store the uploaded file") from exc
    media = MediaAsset(filename=original[:255], stored_name=stored, url=f"/uploads/{stored}", mime_type=mime,
                       size_bytes=len(content), width=width, height=height,
                       variants=[{"url": v["url"], "width": v["width"]} for v in variant_files])
    db.add(media)
    log_activity(db, "uploaded", "media", None, f"Uploaded media: {original}")
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        for candidate in [target, *[settings.upload_path / v["_name"] for v in variant_files]]:
            candidate.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Could not store the uploaded file") from exc
    db.refresh(media)
    return serialize(media, db, False)


@router.patch("/{media_id}", response_model=MediaRecordResponse, response_model_exclude_unset=True)
def update_media_alt_text(media_id: int, payload: MediaAltTextInput, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    media = db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media file not found")
    media.alt_text = payload.alt_text.strip() or None
    log_activity(db, "updated", "media", media.id, f"Updated alternative text for media #{media.id}")
    db.commit()
    db.refresh(media)
    return serialize(media, db, False)


@router.delete("/{media_id}", response_model=MessageResponse, response_model_exclude_unset=True)
def delete_media(media_id: int, db: Session = Depends(get_db)):
    media = db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media file not found")
    gallery_references = any(media_id in (project.media_ids or []) for project in db.query(Project).all())
    references = [
        int(gallery_references),
        db.query(Profile).filter((Profile.avatar_media_id == media_id) | (Profile.cv_media_id == media_id)).count(),
        db.query(Project).filter((Project.cover_media_id == media_id) | (Project.video_media_id == media_id)).count(),
        db.query(ResearchItem).filter((ResearchItem.cover_media_id == media_id) | (ResearchItem.pdf_media_id == media_id)).count(),
        db.query(Article).filter((Article.cover_media_id == media_id) | (Article.social_image_media_id == media_id) | (Article.pdf_media_id == media_id)).count(),
        db.query(CustomPage).filter(CustomPage.social_image_media_id == media_id).count(),
        sum(1 for page in db.query(CustomPage.blocks).all() for block in (page[0] or []) if isinstance(block, dict) and str(block.get("media_id")) == str(media_id)),
    ]
    if any(references):
        raise HTTPException(status_code=409, detail="This file is being used by published or saved content. Remove its references first.")
    path = settings.upload_path / media.stored_name
    variant_paths = [settings.upload_path / Path(v["url"]).name
                     for v in (media.variants or []) if isinstance(v, dict) and v.get("url")]
    db.delete(media)
    db.commit()
    for candidate in [path, *variant_paths]:
        # Orphan file is safer than a dangling DB reference.
        with suppress(OSError):
            candidate.unlink(missing_ok=True)
    return {"message": "Media file deleted"}
