"""TOTP MFA (RFC 6238) using only the standard library.

The shared secret is stored encrypted with a key derived from SECRET_KEY:
an HMAC-SHA256 keystream (counter mode) plus an HMAC integrity tag.
Rotating SECRET_KEY therefore requires re-enrolling MFA, which is documented.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from app.core.config import settings


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = b""
    counter = 0
    while len(out) < length:
        out += hmac.new(key, nonce + struct.pack(">I", counter), hashlib.sha256).digest()
        counter += 1
    return out[:length]


def _key() -> bytes:
    return hashlib.sha256(("mfa:" + settings.secret_key).encode()).digest()


def encrypt_secret(secret: str) -> str:
    nonce = secrets.token_bytes(16)
    plain = secret.encode()
    cipher = bytes(a ^ b for a, b in zip(plain, _keystream(_key(), nonce, len(plain)), strict=True))
    tag = hmac.new(_key(), b"tag" + nonce + cipher, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(nonce + tag + cipher).decode()


def decrypt_secret(value: str) -> str:
    raw = base64.urlsafe_b64decode(value.encode())
    nonce, tag, cipher = raw[:16], raw[16:32], raw[32:]
    expected = hmac.new(_key(), b"tag" + nonce + cipher, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Stored MFA secret failed integrity check")
    plain = bytes(a ^ b for a, b in zip(cipher, _keystream(_key(), nonce, len(cipher)), strict=True))
    return plain.decode()


def totp_code(secret: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded)
    counter = int((at if at is not None else time.time()) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def verify_totp_step(secret: str, code: str, window: int = 1,
                     last_used_step: int | None = None) -> int | None:
    """Return the matched TOTP step, rejecting replay of a used step."""
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return None
    now = time.time()
    for offset in range(-window, window + 1):
        at = now + offset * 30
        step = int(at // 30)
        if last_used_step is not None and step <= last_used_step:
            continue
        if hmac.compare_digest(totp_code(secret, at), code):
            return step
    return None


def verify_totp(secret: str, code: str, window: int = 1) -> bool:
    return verify_totp_step(secret, code, window=window) is not None


def provisioning_uri(secret: str, account: str, issuer: str = "Portfolio CMS") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}"
            f"?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30")
