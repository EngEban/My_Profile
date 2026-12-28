from contextlib import suppress
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

password_hash = PasswordHasher()
_DUMMY_HASH = password_hash.hash('dummy-password-for-timing-equalisation')
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_dummy_password(password: str) -> None:
    """Spend comparable Argon2 time when an account does not exist."""
    # Timing equalisation only; the result is intentionally discarded.
    with suppress(Exception):
        password_hash.verify(_DUMMY_HASH, password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hash.verify(hashed, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(subject: str, token_version: int = 0) -> str:
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode({"sub": subject, "ver": token_version, "exp": expires, "iat": datetime.now(UTC)}, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
