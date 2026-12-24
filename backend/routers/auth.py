"""
AutoJustice Nexus - Authentication Router
JWT-based authentication for police officers.
Passwords hashed with bcrypt. Tokens expire after configured duration.
"""
import hmac
import logging
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import OfficerUser, AuditLog
from models.schemas import OfficerCreate, OfficerLoginRequest, OfficerResponse, PasswordChange, Token
from config import settings
from middleware.rate_limiter import client_ip
from services import mailer, site, totp
from services.followup_email_service import layout

logger = logging.getLogger(__name__)
router = APIRouter()
security = HTTPBearer(auto_error=False)

class SendOTPRequest(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None


class VerifyOTPRequest(SendOTPRequest):
    otp: str


# ─── JWT Setup ───────────────────────────────────────────────────────────────
try:
    from jose import JWTError, jwt
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False
    logger.error("python-jose not installed. Run: pip install python-jose[cryptography]")

# ─── Bcrypt Setup (direct — bypasses passlib/bcrypt version incompatibility) ─
try:
    import bcrypt as _bcrypt
    BCRYPT_AVAILABLE = True
except ImportError:
    BCRYPT_AVAILABLE = False
    logger.error("bcrypt not installed. Run: pip install bcrypt")


# ─── Helper Functions ─────────────────────────────────────────────────────────

def _hash_password(password: str) -> str:
    """Hash password using bcrypt directly. Truncates to 72 bytes (bcrypt limit)."""
    if not BCRYPT_AVAILABLE:
        raise RuntimeError("bcrypt is required. Run: pip install bcrypt")
    pwd_bytes = password.encode("utf-8")[:72]
    return _bcrypt.hashpw(pwd_bytes, _bcrypt.gensalt(12)).decode("utf-8")


def _verify_password(plain: str, hashed: str) -> bool:
    """Verify password against bcrypt hash."""
    if not BCRYPT_AVAILABLE:
        return False
    try:
        return _bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))
    except Exception:
        return False


def _create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    if not JWT_AVAILABLE:
        raise RuntimeError("python-jose is required for authentication")
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.jwt_algorithm)


def _decode_token(token: str) -> Optional[dict]:
    if not JWT_AVAILABLE:
        return None
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        return payload
    except JWTError:
        return None


def get_current_officer(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> Optional[OfficerUser]:
    """
    FastAPI dependency: extract and validate JWT from Authorization header.
    Returns the OfficerUser or None if token is missing/invalid.
    Use require_officer() to enforce authentication.
    """
    if not credentials:
        return None
    payload = _decode_token(credentials.credentials)
    if not payload:
        return None
    officer_id = payload.get("sub")
    if not officer_id:
        return None
    officer = db.query(OfficerUser).filter(
        OfficerUser.id == officer_id,
        OfficerUser.is_active == True,
    ).first()
    if officer and payload.get("v", 0) != (officer.token_version or 0):
        return None        # signed out everywhere, or the password changed
    return officer


def signed_in_officer(
    officer: Optional[OfficerUser] = Depends(get_current_officer),
) -> OfficerUser:
    """A signed-in officer who may still have to finish securing the account. For account pages only."""
    if not officer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return officer


def require_officer(officer: OfficerUser = Depends(signed_in_officer)) -> OfficerUser:
    """For everything that touches cases: the account must be secured first."""
    if officer.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose your own password before continuing.")
    if site.get("two_step_required") and not officer.totp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Turn on two-step sign-in before continuing.")
    return officer


def require_editor(officer: OfficerUser = Depends(require_officer)) -> OfficerUser:
    """For actions that change a case; read-only accounts are refused."""
    if officer.role == "read_only":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account has read-only access.")
    return officer


def case_token(report_id: str) -> str:
    """Lets the person who filed a complaint download their acknowledgement."""
    return _create_access_token({"case": report_id}, timedelta(hours=24))


def read_case_token(token: str) -> Optional[str]:
    return (_decode_token(token) or {}).get("case") if token else None


def require_admin(
    officer: OfficerUser = Depends(require_officer),
) -> OfficerUser:
    """Admin-only dependency — raises 403 for non-admin officers."""
    if officer.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return officer


def ensure_default_admin(db: Session) -> None:
    """
    Create default admin account if no officers exist.
    Called on application startup.
    """
    if not JWT_AVAILABLE or not BCRYPT_AVAILABLE:
        logger.warning("Auth dependencies not installed — skipping default admin creation")
        return

    if db.query(OfficerUser).count():
        return
    password = settings.default_admin_password
    generated = not password
    if generated:
        password = secrets.token_urlsafe(12)
    db.add(OfficerUser(
        id=str(uuid.uuid4()), username=settings.default_admin_username, full_name="System Administrator",
        hashed_password=_hash_password(password), role="admin", department=settings.station_name, is_active=True,
        must_change_password=True))
    db.commit()
    if generated:
        logger.warning("Created administrator '%s' with password: %s  (shown once; change it after signing in)", settings.default_admin_username, password)
    else:
        logger.info("Created administrator '%s' with the configured password", settings.default_admin_username)


_DUMMY_HASH = _hash_password(secrets.token_hex(8)) if BCRYPT_AVAILABLE else ""


# ─── Endpoints ────────────────────────────────────────────────────────────────

MAX_FAILED = 5
LOCK_MINUTES = 15
_REFUSED = f"The username, password or code is not correct. After {MAX_FAILED} failed attempts an account is locked for {LOCK_MINUTES} minutes."


def _officer_token(officer: OfficerUser) -> Token:
    token = _create_access_token({"sub": officer.id, "username": officer.username, "role": officer.role, "v": officer.token_version or 0})
    return Token(access_token=token, officer_id=officer.id, full_name=officer.full_name, role=officer.role, badge_number=officer.badge_number)


def _log(db: Session, action: str, officer: OfficerUser, **details) -> None:
    db.add(AuditLog(id=str(uuid.uuid4()), action=action, actor=officer.username, actor_id=officer.id, details=details or None))


def _check_code(officer: OfficerUser, code: str) -> bool:
    """An authenticator code, or a recovery code that is then used up."""
    step = totp.matching_step(officer.totp_secret, code, officer.totp_last_step)
    if step:
        officer.totp_last_step = step
        return True
    hashed = totp.hash_code(code)
    if hashed in (officer.recovery_codes or []):
        officer.recovery_codes = [c for c in officer.recovery_codes if c != hashed]
        return True
    return False


@router.post("/login", response_model=Token)
def login(payload: OfficerLoginRequest, request: Request, db: Session = Depends(get_db)):
    """Officer sign-in. Returns a token, or code_required when two-step sign-in is on."""
    officer = db.query(OfficerUser).filter(OfficerUser.username == payload.username.strip(), OfficerUser.is_active == True).first()
    # Check a password even for unknown users, so timing does not reveal valid usernames.
    valid = _verify_password(payload.password, officer.hashed_password if officer else _DUMMY_HASH)
    now = datetime.utcnow()
    locked = bool(officer and officer.locked_until and officer.locked_until > now)
    if officer and valid and not locked and officer.totp_enabled:
        if not (payload.code or "").strip():
            return Token(code_required=True)
        valid = _check_code(officer, payload.code)

    if not officer or not valid or locked:
        reason = "locked" if locked else None
        if officer and not locked:
            officer.failed_logins = (officer.failed_logins or 0) + 1
            if officer.failed_logins >= MAX_FAILED:
                officer.failed_logins, officer.locked_until, reason = 0, now + timedelta(minutes=LOCK_MINUTES), "now locked"
        db.add(AuditLog(id=str(uuid.uuid4()), action="LOGIN_FAILED", actor=payload.username[:50], ip_address=client_ip(request),
                        details={"account": reason} if reason else None))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, _REFUSED)

    officer.last_login, officer.failed_logins, officer.locked_until = now, 0, None
    db.add(AuditLog(id=str(uuid.uuid4()), action="OFFICER_LOGIN", actor=officer.username, actor_id=officer.id, ip_address=client_ip(request),
                    details={"role": officer.role, "two_step": bool(officer.totp_enabled)}))
    db.commit()
    return _officer_token(officer)


@router.get("/me", response_model=OfficerResponse)
def get_me(officer: OfficerUser = Depends(signed_in_officer)):
    """Get current officer's profile."""
    result = OfficerResponse.model_validate(officer)
    result.two_step_required = site.get("two_step_required")
    return result


@router.post("/change-password", response_model=Token)
def change_password(payload: PasswordChange, db: Session = Depends(get_db), officer: OfficerUser = Depends(signed_in_officer)):
    """Change your own password. Every other session is signed out."""
    if not _verify_password(payload.current_password, officer.hashed_password):
        raise HTTPException(400, "Your current password is incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(400, "Choose a password you have not used here before.")
    officer.hashed_password = _hash_password(payload.new_password)
    officer.must_change_password, officer.token_version = False, (officer.token_version or 0) + 1
    _log(db, "PASSWORD_CHANGED", officer)
    db.commit()
    return _officer_token(officer)


@router.post("/sign-out-everywhere", response_model=Token)
def sign_out_everywhere(db: Session = Depends(get_db), officer: OfficerUser = Depends(signed_in_officer)):
    """End every session except this one."""
    officer.token_version = (officer.token_version or 0) + 1
    _log(db, "SIGNED_OUT_EVERYWHERE", officer)
    db.commit()
    return _officer_token(officer)


# ─── Two-step sign-in ─────────────────────────────────────────────────────────

class CodeRequest(BaseModel):
    code: str = Field(..., max_length=20)


class PasswordRequest(BaseModel):
    password: str


@router.post("/two-step/start")
def start_two_step(body: PasswordRequest, db: Session = Depends(get_db), officer: OfficerUser = Depends(signed_in_officer)):
    """Create a secret for the authenticator app. It takes effect after the first correct code."""
    if not _verify_password(body.password, officer.hashed_password):
        raise HTTPException(400, "Your password is incorrect.")
    if officer.totp_enabled:
        raise HTTPException(409, "Two-step sign-in is already on.")
    officer.totp_secret, officer.totp_last_step = totp.new_secret(), None
    db.commit()
    return {"secret": officer.totp_secret, "qr": totp.qr_svg(totp.setup_uri(officer.totp_secret, officer.username, settings.app_name))}


@router.post("/two-step/confirm")
def confirm_two_step(body: CodeRequest, db: Session = Depends(get_db), officer: OfficerUser = Depends(signed_in_officer)):
    if officer.totp_enabled or not officer.totp_secret:
        raise HTTPException(409, "Start the setup again.")
    step = totp.matching_step(officer.totp_secret, body.code, None)
    if not step:
        raise HTTPException(400, "That code is not correct. Check that the time on your phone is set automatically.")
    codes = totp.recovery_codes()
    officer.totp_enabled, officer.totp_last_step, officer.recovery_codes = True, step, [totp.hash_code(c) for c in codes]
    _log(db, "TWO_STEP_ON", officer)
    db.commit()
    return {"recovery_codes": codes}


@router.post("/two-step/off")
def turn_off_two_step(body: PasswordRequest, db: Session = Depends(get_db), officer: OfficerUser = Depends(signed_in_officer)):
    if site.get("two_step_required"):
        raise HTTPException(409, "Two-step sign-in is required for every officer here.")
    if not _verify_password(body.password, officer.hashed_password):
        raise HTTPException(400, "Your password is incorrect.")
    officer.totp_enabled, officer.totp_secret, officer.recovery_codes = False, None, None
    _log(db, "TWO_STEP_OFF", officer)
    db.commit()
    return {"success": True}


@router.post("/test-email")
def send_test_email(admin: OfficerUser = Depends(require_admin)):
    """Administrator check of the mail setup; reports the provider's own explanation when it fails."""
    if not admin.email:
        raise HTTPException(400, "Add an email address to your account first.")
    sent, reason = mailer.send(admin.email, f"Test message from {settings.app_name}", layout("Email is working", "<p>Verification codes can be sent.</p>"))
    return {"sent": sent, "to": mailer.mask(admin.email), "reason": reason, "advice": mailer.advice(reason)}


@router.put("/me/email")
def set_my_email(body: SendOTPRequest, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Set your own contact address."""
    channel, address = _identify(body)
    if channel != "email":
        raise HTTPException(400, "Please enter a valid email address.")
    if db.query(OfficerUser).filter(OfficerUser.email == address, OfficerUser.id != officer.id).first():
        raise HTTPException(400, "Another officer already uses this address.")
    officer.email = address
    db.add(AuditLog(id=str(uuid.uuid4()), action="EMAIL_CHANGED", actor=officer.username, actor_id=officer.id))
    db.commit()
    return {"email": address}


@router.post("/officers", response_model=OfficerResponse)
def create_officer(
    payload: OfficerCreate,
    db: Session = Depends(get_db),
    admin: OfficerUser = Depends(require_admin),
):
    """Admin only: create a new officer account."""
    if not JWT_AVAILABLE or not BCRYPT_AVAILABLE:
        raise HTTPException(503, "Auth dependencies not installed.")

    existing = db.query(OfficerUser).filter(
        OfficerUser.username == payload.username.strip()
    ).first()
    if existing:
        raise HTTPException(400, f"Username '{payload.username}' already exists.")
    for column, value in (("badge_number", payload.badge_number), ("email", payload.email)):
        if value and db.query(OfficerUser).filter(getattr(OfficerUser, column) == value).first():
            raise HTTPException(400, f"Another officer already has this {column.replace('_', ' ')}.")

    officer = OfficerUser(
        id=str(uuid.uuid4()),
        username=payload.username.strip(),
        full_name=payload.full_name.strip(),
        hashed_password=_hash_password(payload.password),
        badge_number=payload.badge_number or None,
        email=payload.email or None,
        rank=payload.rank,
        department=payload.department,
        phone=payload.phone,
        role=payload.role,
        must_change_password=True,
    )
    db.add(officer)
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        action="OFFICER_CREATED",
        actor=admin.username,
        actor_id=admin.id,
        details={"new_officer": payload.username, "role": payload.role},
    ))
    db.commit()
    db.refresh(officer)
    return officer


@router.get("/officers", response_model=list[OfficerResponse])
def list_officers(
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """Active officers. Administrators also see deactivated accounts."""
    query = db.query(OfficerUser)
    if officer.role != "admin":
        query = query.filter(OfficerUser.is_active == True)
    return query.order_by(OfficerUser.is_active.desc(), OfficerUser.full_name).all()


@router.put("/officers/{officer_id}/deactivate")
def deactivate_officer(
    officer_id: str,
    db: Session = Depends(get_db),
    admin: OfficerUser = Depends(require_admin),
):
    """Admin only: deactivate an officer account."""
    target = db.query(OfficerUser).filter(OfficerUser.id == officer_id).first()
    if not target:
        raise HTTPException(404, "Officer not found.")
    if target.id == admin.id:
        raise HTTPException(400, "Cannot deactivate your own account.")
    target.is_active = False
    target.token_version = (target.token_version or 0) + 1
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        action="OFFICER_DEACTIVATED",
        actor=admin.username,
        actor_id=admin.id,
        details={"target_officer": target.username},
    ))
    db.commit()
    return {"success": True, "message": f"Officer {target.username} deactivated."}


def _other_officer(officer_id: str, admin: OfficerUser, db: Session) -> OfficerUser:
    target = db.get(OfficerUser, officer_id)
    if not target:
        raise HTTPException(404, "Officer not found.")
    if target.id == admin.id:
        raise HTTPException(400, "Use My account to change your own sign-in.")
    return target


@router.post("/officers/{officer_id}/reset")
def reset_officer_access(officer_id: str, db: Session = Depends(get_db), admin: OfficerUser = Depends(require_admin)):
    """For a lost phone or forgotten password: a one-time password, two-step off, all sessions ended."""
    target = _other_officer(officer_id, admin, db)
    password = secrets.token_urlsafe(12)
    target.hashed_password, target.must_change_password = _hash_password(password), True
    target.totp_enabled, target.totp_secret, target.recovery_codes = False, None, None
    target.failed_logins, target.locked_until, target.token_version = 0, None, (target.token_version or 0) + 1
    _log(db, "OFFICER_ACCESS_RESET", admin, target_officer=target.username)
    db.commit()
    return {"temporary_password": password}


@router.put("/officers/{officer_id}/reactivate")
def reactivate_officer(officer_id: str, db: Session = Depends(get_db), admin: OfficerUser = Depends(require_admin)):
    target = _other_officer(officer_id, admin, db)
    target.is_active = True
    _log(db, "OFFICER_REACTIVATED", admin, target_officer=target.username)
    db.commit()
    return {"success": True}


# ─── Contact verification (one-time passwords) ───────────────────────────────
# Kept in memory: codes live for minutes, and the app runs as a single process.
_otp_store: dict = {}

OTP_TTL = 300
OTP_RESEND_WAIT = 60
OTP_MAX_ATTEMPTS = 5
SESSION_TTL = 3600


def _identify(body: SendOTPRequest) -> tuple:
    """Return (channel, normalised identifier)."""
    if body.email and body.email.strip():
        email = body.email.strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}", email):
            raise HTTPException(400, "Please enter a valid email address.")
        return "email", email
    digits = re.sub(r"\D", "", body.phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise HTTPException(400, "Please enter a valid 10-digit Indian mobile number.")
    return "sms", digits


def _discard_expired() -> None:
    now = time.time()
    for key in [k for k, v in list(_otp_store.items()) if v["expires_at"] < now]:
        _otp_store.pop(key, None)


def verified_contact(token: Optional[str], channel: str) -> Optional[str]:
    """The email address or phone number a verification session belongs to."""
    record = _otp_store.get(f"sess_{token}") if token else None
    if not record or record["channel"] != channel or record["expires_at"] < time.time():
        return None
    return record["identifier"]


def _send_sms(phone: str, otp: str) -> bool:
    """Deliver by the configured providers in turn: Fast2SMS, 2Factor, Twilio."""
    import httpx
    masked = f"{phone[:2]}******{phone[-2:]}"
    attempts = []
    if settings.fast2sms_api_key:
        attempts.append(("Fast2SMS", lambda: httpx.post(
            "https://www.fast2sms.com/dev/bulkV2", headers={"authorization": settings.fast2sms_api_key}, timeout=12,
            data={"route": "otp", "variables_values": otp, "flash": "0", "numbers": phone}).json().get("return") is True))
    if settings.twofactor_api_key:
        attempts.append(("2Factor", lambda: httpx.get(
            f"https://2factor.in/API/V1/{settings.twofactor_api_key}/SMS/{phone}/{otp}/AUTOGEN", timeout=12).json().get("Status") == "Success"))
    if settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number:
        attempts.append(("Twilio", lambda: httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json", timeout=12,
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            data={"From": settings.twilio_from_number, "To": f"+91{phone}",
                  "Body": f"{otp} is your verification code for {settings.app_name}. Valid for 5 minutes. Do not share it."}).status_code == 201))
    for name, send in attempts:
        try:
            if send():
                logger.info("SMS sent to %s by %s", masked, name)
                return True
            logger.error("%s did not accept the message for %s", name, masked)
        except Exception as exc:
            logger.error("%s failed: %s", name, type(exc).__name__)
    return False


def _otp_email(otp: str) -> str:
    return layout("Verify your email address", f"""<p style="margin:0 0 14px;font-size:14px;line-height:1.6">Enter this code to continue. It is valid for 5 minutes.</p>
<p style="margin:0 0 18px;font-size:30px;font-weight:700;letter-spacing:6px;color:#16324f">{otp}</p>
<p style="margin:0;font-size:13px;line-height:1.6;color:#5b6675">Do not share this code with anyone, including anyone who says they are from the police. If you did not ask for it, ignore this message.</p>""")


@router.post("/send-otp")
def send_otp(body: SendOTPRequest):
    """Send a six-digit code by email, or by SMS if a phone number is given."""
    channel, identifier = _identify(body)
    _discard_expired()
    now = time.time()
    existing = _otp_store.get(identifier)
    if existing and now - existing["sent_at"] < OTP_RESEND_WAIT:
        raise HTTPException(429, f"A code was just sent. Please wait {int(OTP_RESEND_WAIT - (now - existing['sent_at'])) + 1} seconds.")

    otp = f"{secrets.randbelow(1_000_000):06d}"
    if channel == "email":
        if settings.mail_enabled:
            sent = mailer.send(identifier, f"Your verification code for {settings.app_name}", _otp_email(otp))[0]
        else:
            sent = settings.debug
        failure = f"Our email service is not working at the moment, so we cannot send your code. This is not a problem with your address. Please try again later, or report at cybercrime.gov.in or on {site.get('helpline_number')}."
    else:
        sent = _send_sms(identifier, otp) if settings.sms_enabled else settings.debug
        failure = "We could not send the SMS. Phone verification is optional; please continue with email."
    if not sent:
        raise HTTPException(503, failure)
    if settings.debug and not (settings.mail_enabled if channel == "email" else settings.sms_enabled):
        logger.warning("DEBUG MODE: no provider configured; verification code for %s is %s", identifier, otp)

    _otp_store[identifier] = {"otp": otp, "sent_at": now, "expires_at": now + OTP_TTL, "attempts": 0, "channel": channel}
    return {"sent": True, "channel": channel}


@router.post("/verify-otp")
def verify_otp(body: VerifyOTPRequest):
    """Check a code and return a session token used when submitting the complaint."""
    channel, identifier = _identify(body)
    record = _otp_store.get(identifier)
    if not record or record["expires_at"] < time.time():
        _otp_store.pop(identifier, None)
        raise HTTPException(400, "This code has expired. Please request a new one.")
    record["attempts"] += 1
    if not hmac.compare_digest(record["otp"].encode(), body.otp.strip().encode()):
        left = OTP_MAX_ATTEMPTS - record["attempts"]
        if left <= 0:
            _otp_store.pop(identifier, None)
            raise HTTPException(400, "Too many incorrect attempts. Please request a new code.")
        raise HTTPException(400, f"That code is not correct. {left} attempt{'s' if left != 1 else ''} left.")
    _otp_store.pop(identifier, None)
    token = secrets.token_urlsafe(32)
    _otp_store[f"sess_{token}"] = {"channel": channel, "identifier": identifier, "expires_at": time.time() + SESSION_TTL}
    return {"verified": True, "channel": channel, "session_token": token}
