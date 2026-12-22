"""Outgoing email: Brevo or Resend HTTP API when configured, otherwise SMTP."""
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Tuple

import httpx

from config import settings

logger = logging.getLogger(__name__)

# Outcome of the latest attempt, for administrators and for the notice on the complaint form.
last_attempt: dict = {"ok": None, "reason": ""}

RESEND_SHARED_SENDER = "onboarding@resend.dev"


def mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[:2]}***@{domain}" if domain else "***"


def working() -> bool:
    """False when mail is switched off or the provider refused the latest message for a reason that affects everyone."""
    return settings.smtp_enabled and last_attempt["ok"] is not False or settings.debug


def _provider_reason(name: str, response) -> str:
    """The provider's own explanation, shortened. It never contains the API key."""
    try:
        message = str(response.json().get("message") or "")
    except Exception:
        message = ""
    return f"{name} refused the message ({response.status_code}){': ' + message[:300] if message else ''}"


def send(to: str, subject: str, html: str) -> Tuple[bool, str]:
    """Send one message and remember the outcome. Returns (sent, reason). Never raises."""
    ok, reason = _deliver(to, subject, html)
    last_attempt.update(ok=ok, reason=reason)
    return ok, reason


def _deliver(to: str, subject: str, html: str) -> Tuple[bool, str]:
    if not settings.smtp_enabled:
        return False, "Email is switched off (SMTP_ENABLED is not true)"
    if not to or "@" not in to:
        return False, "invalid address"
    host = (settings.smtp_host or "").lower()
    sender = settings.smtp_from_email or settings.smtp_username
    try:
        if "brevo" in host:
            response = httpx.post(
                "https://api.brevo.com/v3/smtp/email", timeout=15,
                headers={"api-key": settings.smtp_password},
                json={"sender": {"name": settings.app_name, "email": sender}, "to": [{"email": to}], "subject": subject, "htmlContent": html})
            ok, reason = response.status_code in (200, 201, 202), _provider_reason("Brevo", response)
        elif "resend" in host:
            # Resend accepts only senders on a verified domain; its shared address always
            # works, but on an unverified account it reaches only the account owner.
            for address in dict.fromkeys((sender, RESEND_SHARED_SENDER)):
                response = httpx.post(
                    "https://api.resend.com/emails", timeout=15,
                    headers={"Authorization": f"Bearer {settings.smtp_password}"},
                    json={"from": f"{settings.app_name} <{address}>", "to": [to], "subject": subject, "html": html})
                if response.status_code not in (403, 422):
                    break
            ok, reason = response.status_code in (200, 201), _provider_reason("Resend", response)
        else:
            message = MIMEMultipart("alternative")
            message["Subject"], message["From"], message["To"] = subject, sender, to
            message.attach(MIMEText(html, "html", "utf-8"))
            port = int(settings.smtp_port)
            connect = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
            with connect(settings.smtp_host, port, timeout=15) as server:
                if port != 465:
                    server.starttls()
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.sendmail(sender, to, message.as_string())
            ok, reason = True, ""
    except Exception as exc:
        ok, reason = False, f"Could not reach the mail server ({type(exc).__name__})"
    if ok:
        logger.info("Email sent to %s", mask(to))
        return True, ""
    logger.error("Email to %s failed: %s", mask(to), reason)
    return False, reason
