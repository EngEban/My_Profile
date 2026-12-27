"""Optional SMTP notification for new contact messages.

Disabled unless the operator sets SMTP_HOST and NOTIFY_EMAIL_TO.
Failures are logged and never break the public contact endpoint.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def notify_new_contact_message(name: str, email: str, subject: str, message: str) -> bool:
    if not settings.smtp_host or not settings.notify_email_to:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"New portfolio contact message: {subject or '(no subject)'}"
    msg["From"] = settings.smtp_from or settings.smtp_username or "portfolio@localhost"
    msg["To"] = settings.notify_email_to
    msg["Reply-To"] = email
    msg.set_content(f"From: {name} <{email}>\nSubject: {subject}\n\n{message}\n")
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception:  # notification must never break message intake
        logger.exception("Contact notification email failed")
        return False


def notify_owner(subject: str, body: str) -> bool:
    """Email the owner via the same optional SMTP settings; never raises."""
    if not settings.smtp_host or not settings.notify_email_to:
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from or settings.smtp_username or "portfolio@localhost"
    msg["To"] = settings.notify_email_to
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception:
        logger.exception("Owner notification email failed")
        return False
