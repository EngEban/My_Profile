import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import AdminUser

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

def get_current_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    cookie_token = request.cookies.get("portfolio_admin")
    token = cookie_token
    bearer = False
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            bearer = True
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    # CSRF defence for cookie-authenticated writes: a cross-site form cannot
    # set this custom header, and CORS preflight blocks cross-origin fetch.
    if not bearer and request.method in MUTATING and request.headers.get("x-csrf-protection") != "1":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing CSRF protection header")
    try:
        payload = decode_access_token(token)
        subject = payload.get("sub")
    except (jwt.InvalidTokenError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from None
    user = db.query(AdminUser).filter(AdminUser.email == subject, AdminUser.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin account unavailable")
    if payload.get("ver", 0) != user.token_version:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This session is no longer valid. Please sign in again.")
    return user
