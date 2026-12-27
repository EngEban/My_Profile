from datetime import datetime, timezone
import hmac
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import AdminUser
from app.api.deps import get_current_admin
from app.core.config import settings
from app.core.security import verify_password, verify_dummy_password, hash_password, create_access_token, decode_access_token
from app.services.content import rate_limit_exceeded, record_rate_limit_hit, reset_rate_limit

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeInput(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


@router.post("/login")
def login(payload: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    def _hash(value: str) -> str:
        return hmac.new(settings.secret_key.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()
    ip_hash = _hash(client_ip)
    email_hash = _hash(payload.email.lower())
    if (rate_limit_exceeded(db, "admin_login", ip_hash, limit=10, window_seconds=900)
            or rate_limit_exceeded(db, "admin_login_email", email_hash, limit=10, window_seconds=900)):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Please try again in 15 minutes.")
    admin = db.query(AdminUser).filter(AdminUser.email == payload.email.lower()).first()
    if not admin or not admin.is_active:
        verify_dummy_password(payload.password)
        record_rate_limit_hit(db, "admin_login", ip_hash, window_seconds=900)
        record_rate_limit_hit(db, "admin_login_email", email_hash, window_seconds=900)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if not verify_password(payload.password, admin.password_hash):
        record_rate_limit_hit(db, "admin_login", ip_hash, window_seconds=900)
        record_rate_limit_hit(db, "admin_login_email", email_hash, window_seconds=900)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    reset_rate_limit(db, "admin_login", ip_hash)
    reset_rate_limit(db, "admin_login_email", email_hash)
    admin.last_login_at = datetime.now(timezone.utc)
    db.commit()
    token = create_access_token(admin.email, admin.token_version)
    response.set_cookie(
        key="portfolio_admin", value=token, httponly=True,
        secure=settings.cookie_secure, samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60, path="/",
    )
    return {"message": "Signed in successfully", "admin": {"id": admin.id, "email": admin.email}}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    # Invalidate the presented token server-side so a copied cookie dies too.
    token = request.cookies.get("portfolio_admin")
    if token:
        if request.headers.get("x-csrf-protection") != "1":
            raise HTTPException(status_code=403, detail="Missing CSRF protection header")
        try:
            subject = decode_access_token(token).get("sub")
        except Exception:
            subject = None
        if subject:
            admin = db.query(AdminUser).filter(AdminUser.email == subject).first()
            if admin:
                admin.token_version += 1
                db.commit()
    response.delete_cookie("portfolio_admin", path="/", secure=settings.cookie_secure, samesite=settings.cookie_samesite)
    return {"message": "Signed out"}


@router.get("/me")
def me(admin: AdminUser = Depends(get_current_admin)):
    return {"id": admin.id, "email": admin.email, "last_login_at": admin.last_login_at}


@router.post("/change-password")
def change_password(payload: PasswordChangeInput, request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    key = hmac.new(settings.secret_key.encode(), f"pw:{admin.id}".encode(), hashlib.sha256).hexdigest()
    if rate_limit_exceeded(db, "change_password", key, limit=5, window_seconds=900):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again in 15 minutes.")
    if not verify_password(payload.current_password, admin.password_hash):
        record_rate_limit_hit(db, "change_password", key, window_seconds=900)
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    admin.password_hash = hash_password(payload.new_password)
    admin.token_version += 1
    db.commit()
    return {"message": "Password updated. Sign in again to continue."}
