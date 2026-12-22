"""Outgoing email: Brevo or Resend HTTP API when configured, otherwise SMTP."""
import logging
import re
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
_sender_cache = ""


def mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[:2]}***@{domain}" if domain else "***"


def working() -> bool:
    """False when mail is switched off or the provider refused the latest message for a reason that affects everyone."""
    return settings.mail_enabled and last_attempt["ok"] is not False or settings.debug


def _provider_reason(name: str, response) -> str:
    """The provider's own explanation, shortened. It never contains the API key."""
    try:
        message = str(response.json().get("message") or "")
    except Exception:
        message = ""
    return f"{name} refused the message ({response.status_code}){': ' + message[:300] if message else ''}"


# What an administrator should do about the failures people actually meet.
_ADVICE = (
    (r"only send testing emails|resend\.dev", "Resend's shared address reaches only the owner of the Resend account. Set BREVO_API_KEY, or verify a domain at resend.com/domains and set SMTP_FROM_EMAIL to an address on it."),
    (r"unrecogni[sz]ed IP|authori[sz]ed.?ips", "Brevo is blocking this server's address. In Brevo open Settings, Security, Authorized IPs, and turn off blocking for the API: this server's address changes."),
    (r"Brevo.*\(401\)|key not found", "Brevo did not accept the key. Create an API key (it starts with xkeysib-) under SMTP & API, API keys. The SMTP key (xsmtpsib-) does not work here."),
    (r"sender.*(?:not valid|invalid|inactive)|no confirmed sender", "Add your address in Brevo under Senders, and open the confirmation link it emails you."),
    (r"Resend.*\(401\)", "Resend did not accept the API key."),
    (r"not enough credits|daily|quota|\(429\)", "The mail account has reached its sending limit."),
    (r"Could not reach", "This host may block mail ports. Use BREVO_API_KEY, which sends over HTTPS."),
)


def owner_only() -> bool:
    """True when the setup can only reach the owner of the mail account, even if a test succeeds."""
    host, sender = (settings.smtp_host or "").lower(), (settings.smtp_from_email or "").lower()
    return not settings.brevo_api_key and "resend" in host and (not sender or sender.endswith(("@resend.dev", "@gmail.com", "@outlook.com", "@yahoo.com", "@hotmail.com")))


def advice(reason: str) -> str:
    return next((text for pattern, text in _ADVICE if re.search(pattern, reason, re.I)), "")


def _brevo_sender(key: str) -> str:
    """The configured sender if Brevo has confirmed it, otherwise the account's first confirmed sender."""
    configured = (settings.smtp_from_email or "").strip().lower()
    response = httpx.get("https://api.brevo.com/v3/senders", headers={"api-key": key}, timeout=15)
    if response.status_code != 200:
        raise PermissionError(_provider_reason("Brevo", response))
    confirmed = [s["email"].lower() for s in response.json().get("senders", []) if s.get("active")]
    if not confirmed:
        raise PermissionError("Brevo has no confirmed sender")
    return configured if configured in confirmed else confirmed[0]


def _send_brevo(key: str, to: str, subject: str, html: str) -> Tuple[bool, str]:
    global _sender_cache
    if not _sender_cache:
        _sender_cache = _brevo_sender(key)
    response = httpx.post(
        "https://api.brevo.com/v3/smtp/email", timeout=15, headers={"api-key": key},
        json={"sender": {"name": settings.app_name, "email": _sender_cache}, "to": [{"email": to}], "subject": subject, "htmlContent": html})
    if response.status_code in (200, 201, 202):
        return True, ""
    _sender_cache = ""          # look it up again next time, in case it was changed in Brevo
    return False, _provider_reason("Brevo", response)


def send(to: str, subject: str, html: str) -> Tuple[bool, str]:
    """Send one message and remember the outcome. Returns (sent, reason). Never raises."""
    ok, reason = _deliver(to, subject, html)
    last_attempt.update(ok=ok, reason=reason)
    return ok, reason


def _deliver(to: str, subject: str, html: str) -> Tuple[bool, str]:
    if not settings.mail_enabled:
        return False, "Email is switched off (set BREVO_API_KEY)"
    if not to or "@" not in to:
        return False, "invalid address"
    host = (settings.smtp_host or "").lower()
    sender = settings.smtp_from_email or settings.smtp_username
    try:
        if settings.brevo_api_key or "brevo" in host:
            ok, reason = _send_brevo((settings.brevo_api_key or settings.smtp_password).strip(), to, subject, html)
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
    except PermissionError as exc:
        ok, reason = False, str(exc)
    except Exception as exc:
        ok, reason = False, f"Could not reach the mail server ({type(exc).__name__})"
    if ok:
        logger.info("Email sent to %s", mask(to))
        return True, ""
    logger.error("Email to %s failed: %s", mask(to), reason)
    return False, reason
