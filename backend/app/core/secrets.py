"""Encryption for dashboard-stored secrets (provider keys, SMTP password).

Fernet (AES-128-CBC + HMAC) with a key derived from the dedicated
AGENT_SECRETS_KEY environment secret. The env secret itself is never
stored; rotating it makes previously stored secrets undecryptable, so
they must be re-entered from the dashboard. Decrypted values are only
ever used server-side at call time and never returned by the API.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class SecretsNotConfigured(RuntimeError):
    """AGENT_SECRETS_KEY is missing; storing secrets is not possible."""


class SecretDecryptError(RuntimeError):
    """Stored secret cannot be decrypted (rotated key or corrupt row)."""


def secrets_configured() -> bool:
    return bool(settings.agent_secrets_key and len(settings.agent_secrets_key) >= 32)


def _fernet() -> Fernet:
    if not secrets_configured():
        raise SecretsNotConfigured(
            "Set AGENT_SECRETS_KEY (at least 32 characters) in the server "
            "environment before storing provider or SMTP secrets.")
    assert settings.agent_secrets_key is not None
    digest = hashlib.sha256(
        ("agent-secrets-v1:" + settings.agent_secrets_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise SecretDecryptError(
            "Stored secret could not be decrypted; re-enter it from the "
            "dashboard (AGENT_SECRETS_KEY may have rotated).") from exc


def mask_secret(plaintext_hint: str | None) -> str:
    """Display mask; never reveals more than a stored-secret indicator."""
    return "••••••••" if plaintext_hint else ""
