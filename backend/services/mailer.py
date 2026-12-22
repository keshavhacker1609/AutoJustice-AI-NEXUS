"""Outgoing email: Brevo or Resend HTTP API when configured, otherwise SMTP."""
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Tuple

import httpx

from config import settings

logger = logging.getLogger(__name__)

RESEND_SHARED_SENDER = "onboarding@resend.dev"


def mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[:2]}***@{domain}" if domain else "***"


def send(to: str, subject: str, html: str) -> Tuple[bool, str]:
    """Send one message. Returns (sent, reason). Never raises."""
    if not settings.smtp_enabled:
        return False, "disabled"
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
            ok, reason = response.status_code in (200, 201, 202), f"Brevo returned {response.status_code}"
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
            ok, reason = response.status_code in (200, 201), f"Resend returned {response.status_code}"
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
        ok, reason = False, type(exc).__name__
    if ok:
        logger.info("Email sent to %s", mask(to))
        return True, ""
    logger.error("Email to %s failed: %s", mask(to), reason)
    return False, reason
