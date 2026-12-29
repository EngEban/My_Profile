import hashlib
import hmac
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.db.session import get_db
from app.models import AdminUser, RateLimitHit
from app.schemas.responses import AdminMeResponse, LoginResponse, MessageResponse, MfaSetupResponse
from app.services.content import release_rate_limit_hits, reset_rate_limit, try_acquire_rate_limit

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginInput(BaseModel):
    email: EmailStr = Field(max_length=255)
    totp_code: str | None = Field(default=None, max_length=12)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeInput(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


def _recent_failures(db: Session, scope: str, key_hash: str, window_seconds: int = 900) -> int:
    from datetime import timedelta
    cutoff = datetime.now(UTC) - timedelta(seconds=window_seconds)
    return db.query(RateLimitHit.id).filter(
        RateLimitHit.scope == scope, RateLimitHit.key_hash == key_hash,
        RateLimitHit.created_at >= cutoff).count()


def _email_delay_seconds(failures: int) -> float:
    """Softer email-only throttle: delay, never a hard lockout by itself."""
    if failures < 5:
        return 0.0
    return min(1.0, 0.05 * (2 ** min(failures - 5, 5)))


@router.post("/login", response_model=LoginResponse, response_model_exclude_unset=True)
def login(payload: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    def _hash(value: str) -> str:
        return hmac.new(settings.secret_key.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()
    ip_hash = _hash(client_ip)
    email_hash = _hash(payload.email.lower())
    ip_email_hash = _hash(f"{client_ip}\0{payload.email.lower()}")
    # Hard lockout is IP+email (plus a much higher IP-only abuse ceiling);
    # email-only failures only add a short delay so an attacker cannot lock
    # the real owner out from elsewhere.
    delay = _email_delay_seconds(_recent_failures(db, "admin_login_email", email_hash))
    # Record the attempt atomically before the expensive password check
    # so a parallel burst cannot pass the check together; the hits are
    # released/reset on success, so only failures accumulate. The
    # email-only scope has no hard limit (delay only, computed above).
    attempt_hits = try_acquire_rate_limit(db, [
        ("admin_login", ip_hash, 50, 900),
        ("admin_login_email", email_hash, 100000, 900),
        ("admin_login_ip_email", ip_email_hash, 10, 900),
    ])
    if attempt_hits is None:
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Please try again in 15 minutes.")
    if delay:
        time.sleep(delay)

    admin = db.query(AdminUser).filter(AdminUser.email == payload.email.lower()).first()
    if not admin or not admin.is_active:
        verify_dummy_password(payload.password)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if not verify_password(payload.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if admin.mfa_enabled:
        from app.core.mfa import decrypt_secret, verify_totp_step
        try:
            secret = decrypt_secret(admin.mfa_secret_encrypted or "")
        except Exception:  # noqa: BLE001 - any decrypt failure means MFA is misconfigured
            raise HTTPException(status_code=401, detail="MFA is misconfigured; re-enroll MFA") from None
        step = (verify_totp_step(secret, payload.totp_code,
                                 last_used_step=admin.mfa_last_used_step)
                if payload.totp_code else None)
        if step is None:
            raise HTTPException(status_code=401, detail="A valid authenticator code is required")
        admin.mfa_last_used_step = step
    release_rate_limit_hits(db, attempt_hits[:1])  # IP scope: own hit only
    reset_rate_limit(db, "admin_login_ip_email", ip_email_hash)
    reset_rate_limit(db, "admin_login_email", email_hash)
    admin.last_login_at = datetime.now(UTC)
    db.commit()
    token = create_access_token(admin.email, admin.token_version)
    response.set_cookie(
        key="portfolio_admin", value=token, httponly=True,
        secure=settings.cookie_secure, samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60, path="/",
    )
    return {"message": "Signed in successfully", "admin": {"id": admin.id, "email": admin.email}}


@router.post("/logout", response_model=MessageResponse, response_model_exclude_unset=True)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    # Invalidate the presented token server-side so a copied cookie dies too.
    token = request.cookies.get("portfolio_admin")
    if token:
        if request.headers.get("x-csrf-protection") != "1":
            raise HTTPException(status_code=403, detail="Missing CSRF protection header")
        try:
            subject = decode_access_token(token).get("sub")
        except Exception:  # noqa: BLE001 - any token failure means not signed in
            subject = None
        if subject:
            admin = db.query(AdminUser).filter(AdminUser.email == subject).first()
            if admin:
                admin.token_version += 1
                db.commit()
    response.delete_cookie("portfolio_admin", path="/", secure=settings.cookie_secure, samesite=settings.cookie_samesite)
    return {"message": "Signed out"}


@router.get("/me", response_model=AdminMeResponse, response_model_exclude_unset=True)
def me(admin: AdminUser = Depends(get_current_admin)):
    return {"id": admin.id, "email": admin.email, "last_login_at": admin.last_login_at,
            "mfa_enabled": bool(admin.mfa_enabled)}


@router.post("/change-password", response_model=MessageResponse, response_model_exclude_unset=True)
def change_password(payload: PasswordChangeInput, request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    key = hmac.new(settings.secret_key.encode(), f"pw:{admin.id}".encode(), hashlib.sha256).hexdigest()
    attempt_hits = try_acquire_rate_limit(db, [("change_password", key, 5, 900)])
    if attempt_hits is None:
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again in 15 minutes.")
    if not verify_password(payload.current_password, admin.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    release_rate_limit_hits(db, attempt_hits)
    admin.password_hash = hash_password(payload.new_password)
    admin.token_version += 1
    db.commit()
    return {"message": "Password updated. Sign in again to continue."}


class MfaCodeInput(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class MfaDisableInput(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=6, max_length=12)



def _mfa_attempt_hits(db: Session, scope: str, admin: AdminUser) -> list[int]:
    """5 attempts / 15 min per admin, recorded before verification."""
    key = hmac.new(settings.secret_key.encode(), f"{scope}:{admin.id}".encode(),
                   hashlib.sha256).hexdigest()
    hits = try_acquire_rate_limit(db, [(scope, key, 5, 900)])
    if hits is None:
        raise HTTPException(status_code=429,
                            detail="Too many attempts. Please try again in 15 minutes.")
    return hits

@router.post("/mfa/setup", response_model=MfaSetupResponse, response_model_exclude_unset=True)
def mfa_setup(db: Session = Depends(get_db), admin: AdminUser = Depends(get_current_admin)):
    """Generate a pending TOTP secret; MFA activates only after /mfa/enable verifies a code."""
    from app.core.mfa import encrypt_secret, generate_secret, provisioning_uri
    if admin.mfa_enabled:
        raise HTTPException(status_code=409, detail="MFA is already enabled; disable it first")
    secret = generate_secret()
    admin.mfa_secret_encrypted = encrypt_secret(secret)
    admin.mfa_last_used_step = None
    db.commit()
    return {"secret": secret, "provisioning_uri": provisioning_uri(secret, admin.email),
            "message": "Add this secret to your authenticator app, then confirm with a code."}


@router.post("/mfa/enable", response_model=MessageResponse, response_model_exclude_unset=True)
def mfa_enable(payload: MfaCodeInput, db: Session = Depends(get_db),
               admin: AdminUser = Depends(get_current_admin)):
    from app.core.mfa import decrypt_secret, verify_totp_step
    if not admin.mfa_secret_encrypted:
        raise HTTPException(status_code=409, detail="Run MFA setup first")
    attempt_hits = _mfa_attempt_hits(db, "mfa_enable", admin)
    try:
        secret = decrypt_secret(admin.mfa_secret_encrypted)
    except Exception:  # noqa: BLE001 - any decrypt failure means re-run setup
        raise HTTPException(status_code=409, detail="Stored MFA secret is unreadable; run setup again") from None
    step = verify_totp_step(secret, payload.code, last_used_step=admin.mfa_last_used_step)
    if step is None:
        raise HTTPException(status_code=400, detail="Authenticator code is incorrect")
    release_rate_limit_hits(db, attempt_hits)
    admin.mfa_last_used_step = step
    admin.mfa_enabled = True
    admin.token_version += 1
    db.commit()
    return {"message": "MFA enabled. Sign in again with your authenticator code."}


@router.post("/mfa/disable", response_model=MessageResponse, response_model_exclude_unset=True)
def mfa_disable(payload: MfaDisableInput, db: Session = Depends(get_db),
                admin: AdminUser = Depends(get_current_admin)):
    from app.core.mfa import decrypt_secret, verify_totp_step
    if not admin.mfa_enabled:
        raise HTTPException(status_code=409, detail="MFA is not enabled")
    attempt_hits = _mfa_attempt_hits(db, "mfa_disable", admin)
    if not verify_password(payload.password, admin.password_hash):
        raise HTTPException(status_code=400, detail="Password is incorrect")
    try:
        secret = decrypt_secret(admin.mfa_secret_encrypted or "")
    except Exception:  # noqa: BLE001 - unreadable secret fails code verification below
        secret = ""
    step = verify_totp_step(secret, payload.code, last_used_step=admin.mfa_last_used_step)
    if step is None:
        raise HTTPException(status_code=400, detail="Authenticator code is incorrect")
    release_rate_limit_hits(db, attempt_hits)
    admin.mfa_enabled = False
    admin.mfa_secret_encrypted = None
    admin.mfa_last_used_step = None
    admin.token_version += 1
    db.commit()
    return {"message": "MFA disabled. Sign in again to continue."}
