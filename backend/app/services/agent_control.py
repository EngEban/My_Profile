"""Dashboard control state for the profile agent.

Singleton settings/notification rows are seeded lazily from
persona.json + environment on first use, so upgrading changes no
behavior until the owner edits them in the dashboard. Secrets are
encrypted at rest (app.core.secrets) and only ever serialized masked.
A process-local snapshot cache serves the hot conversation path;
admin saves invalidate it, and entry points refresh it from the DB.
"""
import copy
import threading
from datetime import UTC, datetime
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import secrets as secret_box
from app.core.config import settings
from app.models import (
    AgentControlRevision,
    AgentControlSettings,
    AgentProvider,
    AgentProviderUsage,
    NotificationSettings,
)
from app.services.agent_persona import load_persona

# Provider presets: OpenAI-compatible endpoints with known free tiers.
# Free-tier limits change at the provider; caps here are owner-set.
PROVIDER_PRESETS: dict[str, dict] = {
    "groq": {"label": "Groq", "base_url": "https://api.groq.com/openai/v1",
             "model_hint": "llama-3.3-70b-versatile"},
    "gemini": {"label": "Google Gemini",
               "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model_hint": "gemini-2.5-flash"},
    "openrouter": {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
                   "model_hint": "meta-llama/llama-3.3-70b-instruct:free"},
    "cerebras": {"label": "Cerebras", "base_url": "https://api.cerebras.ai/v1",
                 "model_hint": "llama-3.3-70b"},
    "mistral": {"label": "Mistral", "base_url": "https://api.mistral.ai/v1",
                "model_hint": "mistral-small-latest"},
    "custom": {"label": "Custom (OpenAI-compatible)", "base_url": "",
               "model_hint": ""},
}

_SNAPSHOT: dict | None = None
_SNAPSHOT_LOCK = threading.Lock()


def invalidate_snapshot() -> None:
    global _SNAPSHOT
    with _SNAPSHOT_LOCK:
        _SNAPSHOT = None


def validate_base_url(value: str) -> str:
    """https anywhere, http only to loopback (key travels in header)."""
    parsed = urlparse((value or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=422,
                            detail="base_url must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=422,
                            detail="base_url must not contain credentials")
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(
            status_code=422,
            detail="base_url must use https (http only for localhost providers)")
    if host in {"169.254.169.254", "metadata.google.internal"}:
        raise HTTPException(status_code=422, detail="base_url host is not allowed")
    # SSRF guard: literal private/reserved IPs are never a real provider
    # (loopback stays allowed for local models). Hostnames are not
    # resolved here; redirects are refused at call time so the key
    # cannot be forwarded cross-host.
    import ipaddress
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_loopback and (
            address.is_private or address.is_reserved or address.is_link_local
            or address.is_multicast or address.is_unspecified):
        raise HTTPException(status_code=422, detail="base_url host is not allowed")
    return value.strip().rstrip("/")


def _seed_settings() -> AgentControlSettings:
    return AgentControlSettings(
        enabled=settings.agent_enabled,
        knowledge=copy.deepcopy(load_persona()),
        forbidden_topics=settings.agent_forbidden_topics,
        max_messages_per_session=settings.agent_max_messages_per_session,
        retention_days=settings.agent_retention_days,
        retrieval_limit=settings.agent_retrieval_limit,
        message_ip_limit=settings.agent_message_ip_limit,
        message_ip_window_seconds=settings.agent_message_ip_window_seconds,
        message_session_limit=settings.agent_message_session_limit,
        message_session_window_seconds=settings.agent_message_session_window_seconds,
        new_visitor_email_limit=settings.agent_new_visitor_email_limit,
        new_visitor_email_window_seconds=settings.agent_new_visitor_email_window_seconds,
        llm_temperature=settings.agent_llm_temperature,
        llm_max_tokens=settings.agent_llm_max_tokens,
        llm_timeout_seconds=settings.agent_llm_timeout_seconds,
        llm_max_tool_rounds=settings.agent_llm_max_tool_rounds,
    )


def get_settings_row(db: Session) -> AgentControlSettings:
    row = db.query(AgentControlSettings).order_by(AgentControlSettings.id).first()
    if row is not None:
        return row
    row = _seed_settings()
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # concurrent first-create lost the race
        db.rollback()
        row = db.query(AgentControlSettings).order_by(AgentControlSettings.id).first()
        assert row is not None
    db.refresh(row)
    return row


def get_notification_row(db: Session) -> NotificationSettings:
    row = db.query(NotificationSettings).order_by(NotificationSettings.id).first()
    if row is not None:
        return row
    encrypted_password = None
    if settings.smtp_password and secret_box.secrets_configured():
        # Seed the env password encrypted so the DB row is complete;
        # without AGENT_SECRETS_KEY the env fallback supplies it instead.
        encrypted_password = secret_box.encrypt_secret(settings.smtp_password)
    row = NotificationSettings(
        smtp_password_encrypted=encrypted_password,
        enabled=bool(settings.smtp_host and settings.notify_email_to),
        smtp_host=settings.smtp_host or "",
        smtp_port=settings.smtp_port,
        smtp_username=settings.smtp_username or "",
        smtp_from=settings.smtp_from or "",
        notify_email_to=settings.notify_email_to or "",
        smtp_use_tls=settings.smtp_use_tls,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        row = db.query(NotificationSettings).order_by(NotificationSettings.id).first()
        assert row is not None
    db.refresh(row)
    return row


def _snapshot_from_rows(row: AgentControlSettings,
                        notif: NotificationSettings) -> dict:
    return {
        "enabled": row.enabled,
        "knowledge": copy.deepcopy(row.knowledge or {}),
        "extra_instructions_en": row.extra_instructions_en,
        "extra_instructions_ar": row.extra_instructions_ar,
        "forbidden_topics": row.forbidden_topics,
        "max_messages_per_session": row.max_messages_per_session,
        "retention_days": row.retention_days,
        "retrieval_limit": row.retrieval_limit,
        "message_ip_limit": row.message_ip_limit,
        "message_ip_window_seconds": row.message_ip_window_seconds,
        "message_session_limit": row.message_session_limit,
        "message_session_window_seconds": row.message_session_window_seconds,
        "new_visitor_email_limit": row.new_visitor_email_limit,
        "new_visitor_email_window_seconds": row.new_visitor_email_window_seconds,
        "llm_temperature": row.llm_temperature,
        "llm_max_tokens": row.llm_max_tokens,
        "llm_timeout_seconds": row.llm_timeout_seconds,
        "llm_max_tool_rounds": row.llm_max_tool_rounds,
        "notification": {
            "enabled": notif.enabled,
            "smtp_host": notif.smtp_host,
            "smtp_port": notif.smtp_port,
            "smtp_username": notif.smtp_username,
            "smtp_password_encrypted": notif.smtp_password_encrypted,
            "smtp_from": notif.smtp_from,
            "notify_email_to": notif.notify_email_to,
            "smtp_use_tls": notif.smtp_use_tls,
            "owner_configured": bool(notif.owner_configured),
        },
    }


def refresh_snapshot(db: Session) -> dict:
    """Load (seeding if needed) and cache the control snapshot."""
    global _SNAPSHOT
    snap = _snapshot_from_rows(get_settings_row(db), get_notification_row(db))
    # Env remains an operator floor: AGENT_ENABLED=false kills the agent
    # regardless of the dashboard, and protective rate limits can be
    # lowered from the dashboard but not raised above env values.
    snap["enabled"] = bool(snap["enabled"] and settings.agent_enabled)
    snap["max_messages_per_session"] = min(
        snap["max_messages_per_session"], settings.agent_max_messages_per_session)
    snap["message_ip_limit"] = min(
        snap["message_ip_limit"], settings.agent_message_ip_limit)
    snap["message_session_limit"] = min(
        snap["message_session_limit"], settings.agent_message_session_limit)
    snap["new_visitor_email_limit"] = min(
        snap["new_visitor_email_limit"], settings.agent_new_visitor_email_limit)
    with _SNAPSHOT_LOCK:
        _SNAPSHOT = snap
    return snap


def snapshot(db: Session | None = None) -> dict | None:
    """Cached snapshot; refreshes from DB when a session is given."""
    if db is not None:
        return refresh_snapshot(db)
    with _SNAPSHOT_LOCK:
        return _SNAPSHOT


def settings_response(row: AgentControlSettings) -> dict:
    snap = _snapshot_from_rows(row, NotificationSettings())
    snap.pop("notification")
    snap["secrets_configured"] = secret_box.secrets_configured()
    snap["updated_at"] = row.updated_at.isoformat() if row.updated_at else None
    return snap


def update_settings(db: Session, payload) -> dict:
    import json
    if len(json.dumps(payload.knowledge)) > 200_000:
        raise HTTPException(status_code=422,
                            detail="Knowledge payload is too large (200 KB max)")
    row = get_settings_row(db)
    db.add(AgentControlRevision(
        section="settings",
        snapshot={k: v for k, v in settings_response(row).items()
                  if k not in {"secrets_configured", "updated_at"}}))
    for field, value in payload.model_dump().items():
        setattr(row, field, copy.deepcopy(value))
    db.commit()
    db.refresh(row)
    invalidate_snapshot()
    refresh_snapshot(db)
    return settings_response(row)


def provider_response(db: Session, provider: AgentProvider) -> dict:
    day = datetime.now(UTC).date().isoformat()
    usage = db.get(AgentProviderUsage, (provider.id, day))
    return {
        "id": provider.id, "name": provider.name, "preset": provider.preset,
        "base_url": provider.base_url, "model": provider.model,
        "api_key_masked": secret_box.mask_secret(provider.api_key_encrypted),
        "has_api_key": bool(provider.api_key_encrypted),
        "priority": provider.priority, "enabled": provider.enabled,
        "daily_cap": provider.daily_cap,
        "calls_today": usage.calls if usage else 0,
        "tokens_today": usage.total_tokens if usage else 0,
    }


def list_providers(db: Session) -> dict:
    rows = (db.query(AgentProvider)
            .order_by(AgentProvider.priority.asc(), AgentProvider.id.asc()).all())
    return {"items": [provider_response(db, r) for r in rows],
            "presets": [{"key": k, **v} for k, v in PROVIDER_PRESETS.items()],
            "secrets_configured": secret_box.secrets_configured()}


def _apply_provider(provider: AgentProvider, payload) -> None:
    if payload.preset not in PROVIDER_PRESETS:
        raise HTTPException(status_code=422, detail="Unknown provider preset")
    provider.name = payload.name.strip()
    provider.preset = payload.preset
    provider.base_url = validate_base_url(payload.base_url)
    provider.model = payload.model.strip()
    provider.priority = payload.priority
    provider.enabled = payload.enabled
    provider.daily_cap = payload.daily_cap
    if payload.api_key:
        try:
            provider.api_key_encrypted = secret_box.encrypt_secret(payload.api_key.strip())
        except secret_box.SecretsNotConfigured as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


def _provider_snapshot(provider: AgentProvider) -> dict:
    return {"id": provider.id, "name": provider.name,
            "preset": provider.preset, "base_url": provider.base_url,
            "model": provider.model, "priority": provider.priority,
            "enabled": provider.enabled, "daily_cap": provider.daily_cap,
            "has_api_key": bool(provider.api_key_encrypted)}


def create_provider(db: Session, payload) -> dict:
    provider = AgentProvider(name="", base_url="", model="")
    _apply_provider(provider, payload)
    db.add(provider)
    db.flush()
    db.add(AgentControlRevision(
        section="provider_created", snapshot=_provider_snapshot(provider)))
    db.commit()
    db.refresh(provider)
    return provider_response(db, provider)


def update_provider(db: Session, provider_id: int, payload) -> dict:
    provider = db.get(AgentProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    db.add(AgentControlRevision(
        section="provider_updated", snapshot=_provider_snapshot(provider)))
    _apply_provider(provider, payload)
    db.commit()
    db.refresh(provider)
    return provider_response(db, provider)


def delete_provider(db: Session, provider_id: int) -> dict:
    provider = db.get(AgentProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    db.add(AgentControlRevision(
        section="provider_deleted", snapshot=_provider_snapshot(provider)))
    db.delete(provider)
    db.commit()
    return {"ok": True, "detail": "Provider deleted"}


def notification_response(row: NotificationSettings) -> dict:
    return {
        "enabled": row.enabled, "smtp_host": row.smtp_host,
        "smtp_port": row.smtp_port, "smtp_username": row.smtp_username,
        "smtp_password_masked": secret_box.mask_secret(row.smtp_password_encrypted),
        "has_smtp_password": bool(row.smtp_password_encrypted),
        "smtp_from": row.smtp_from, "notify_email_to": row.notify_email_to,
        "smtp_use_tls": row.smtp_use_tls,
        "secrets_configured": secret_box.secrets_configured(),
        "env_fallback_active": bool(
            not row.owner_configured and settings.smtp_host
            and settings.notify_email_to),
    }


SMTP_ALLOWED_PORTS = {25, 465, 587, 1025, 2525}


def _validate_smtp_host(host: str, port: int) -> None:
    if port not in SMTP_ALLOWED_PORTS:
        raise HTTPException(
            status_code=422,
            detail=f"smtp_port must be one of {sorted(SMTP_ALLOWED_PORTS)}")
    if not host:
        return
    if any(c in host for c in " /\\:@") or ".." in host:
        raise HTTPException(status_code=422, detail="smtp_host is not a valid hostname")
    if host.lower() in {"169.254.169.254", "metadata.google.internal"}:
        raise HTTPException(status_code=422, detail="smtp_host is not allowed")
    from app.core.netguard import BlockedHostError, assert_public_host
    try:
        # Literal IPs checked now; hostnames resolved at connect time.
        import ipaddress
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        try:
            assert_public_host(
                host, allow_internal=settings.smtp_allow_internal_host)
        except BlockedHostError as exc:
            raise HTTPException(status_code=422,
                                detail="smtp_host is not a public address") from exc


def update_notifications(db: Session, payload) -> dict:
    _validate_smtp_host(payload.smtp_host.strip(), payload.smtp_port)
    if (payload.smtp_username.strip() and not payload.smtp_use_tls
            and payload.smtp_port != 465):
        raise HTTPException(status_code=422, detail=(
            "SMTP credentials require TLS (enable STARTTLS or use "
            "implicit-TLS port 465)"))
    row = get_notification_row(db)
    db.add(AgentControlRevision(
        section="notifications",
        snapshot={k: v for k, v in notification_response(row).items()
                  if k not in {"secrets_configured", "env_fallback_active",
                               "smtp_password_masked", "has_smtp_password"}}))
    row.enabled = payload.enabled
    row.smtp_host = payload.smtp_host.strip()
    row.smtp_port = payload.smtp_port
    row.smtp_username = payload.smtp_username.strip()
    row.smtp_from = payload.smtp_from.strip()
    row.notify_email_to = payload.notify_email_to.strip()
    row.smtp_use_tls = payload.smtp_use_tls
    row.owner_configured = True
    if payload.smtp_password:
        try:
            row.smtp_password_encrypted = secret_box.encrypt_secret(payload.smtp_password)
        except secret_box.SecretsNotConfigured as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    db.commit()
    db.refresh(row)
    invalidate_snapshot()
    refresh_snapshot(db)
    return notification_response(row)


def test_provider(db: Session, provider_id: int) -> dict:
    """Test a stored provider connection (admin-only, rate-limited)."""
    from app.services.agent_providers import ProviderConfig, test_connection
    from app.services.content import try_acquire_rate_limit
    if try_acquire_rate_limit(
            db, [("admin_provider_test", "admin", 20, 3600)]) is None:
        raise HTTPException(status_code=429,
                            detail="Too many connection tests; try later.")
    provider = db.get(AgentProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    if not provider.api_key_encrypted:
        return {"ok": False, "detail": "No API key stored for this provider."}
    try:
        api_key = secret_box.decrypt_secret(provider.api_key_encrypted)
    except (secret_box.SecretDecryptError, secret_box.SecretsNotConfigured) as exc:
        return {"ok": False, "detail": str(exc)}
    config = ProviderConfig(
        id=provider.id, name=provider.name, base_url=provider.base_url,
        model=provider.model, api_key=api_key, daily_cap=provider.daily_cap)
    return test_connection(config)


def test_notifications(db: Session) -> dict:
    """Send a real test email to the configured owner address."""
    from app.services.content import try_acquire_rate_limit
    from app.services.notifications import _send_email, _smtp_config
    if try_acquire_rate_limit(
            db, [("admin_email_test", "admin", 10, 3600)]) is None:
        raise HTTPException(status_code=429,
                            detail="Too many test emails; try later.")
    config = _smtp_config(db)
    if config is None:
        return {"ok": False,
                "detail": "SMTP is not configured or not enabled."}
    try:
        _send_email(config["to"], "Profile agent test email",
                    "This is a test from your portfolio dashboard. "
                    "Agent notifications will arrive at this address.",
                    config=config)
    except Exception as exc:  # noqa: BLE001 - report type only, no secrets
        return {"ok": False,
                "detail": f"Send failed ({type(exc).__name__}). "
                          "Check host, port, username and app password."}
    return {"ok": True, "detail": f"Test email sent to {config['to']}."}


def list_revisions(db: Session, page: int = 1, page_size: int = 20) -> dict:
    """Paginated control-change history (snapshots never contain secrets)."""
    page = max(1, page)
    page_size = min(100, max(1, page_size))
    total = db.query(AgentControlRevision).count()
    rows = (db.query(AgentControlRevision)
            .order_by(AgentControlRevision.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all())
    return {"items": [{
        "id": r.id, "section": r.section, "snapshot": r.snapshot,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "restorable": r.section in {"settings", "notifications"},
    } for r in rows], "total": total, "page": page, "page_size": page_size}


def restore_revision(db: Session, revision_id: int) -> dict:
    """Restore a settings/notifications snapshot (secrets untouched)."""
    revision = db.get(AgentControlRevision, revision_id)
    if revision is None:
        raise HTTPException(status_code=404, detail="Revision not found")
    snap = revision.snapshot or {}
    if revision.section == "settings":
        from app.schemas.agent_control import AgentSettingsInput
        payload = AgentSettingsInput(**{
            k: v for k, v in snap.items()
            if k in AgentSettingsInput.model_fields})
        return {"ok": True, "section": "settings",
                "settings": update_settings(db, payload)}
    if revision.section == "notifications":
        from app.schemas.agent_control import NotificationSettingsInput
        notif_payload = NotificationSettingsInput(**{
            k: v for k, v in snap.items()
            if k in NotificationSettingsInput.model_fields
            and k != "smtp_password"})
        return {"ok": True, "section": "notifications",
                "notifications": update_notifications(db, notif_payload)}
    raise HTTPException(
        status_code=422,
        detail="Only settings/notifications revisions can be restored")
