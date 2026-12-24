"""
AutoJustice Nexus - Centralized Configuration
All settings are loaded from environment variables with secure defaults.
Never hardcode secrets — use .env for local dev and vault/secrets-manager in production.
"""
import secrets
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    # ─── Core App ─────────────────────────────────────────────────────
    app_name: str = Field(default="AutoJustice Nexus")
    app_version: str = Field(default="2.0.0")
    debug: bool = Field(default=False)
    # Expose interactive API docs (Swagger/ReDoc) and the OpenAPI schema.
    # Off by default so the full API surface is not disclosed publicly in production.
    # Enable for local dev via EXPOSE_DOCS=true (or it follows DEBUG when set).
    expose_docs: bool = Field(default=False)
    secret_key: str = Field(default="")

    # Encrypts stored files and seals the audit log. Any long random text. If it is lost, encrypted files cannot be read.
    data_key: str = Field(default="")
    evidence_store: str = Field(default="auto")            # auto | disk | database
    require_phone: str = Field(default="auto")             # auto (when SMS works) | yes | no
    service_notice: str = Field(default="This is not a Government of India website.")

    # ─── JWT Authentication ────────────────────────────────────────────
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expire_minutes: int = Field(default=480)   # 8 hours for officers
    default_admin_username: str = Field(default="admin")
    default_admin_password: str = Field(default="")   # empty: a random one is generated and logged once

    # ─── AI Services ──────────────────────────────────────────────────
    gemini_api_key: str = Field(default="")
    # Optional. When true, uncertain complaints and evidence images are sent to Google.
    gemini_enabled: bool = Field(default=False)
    gemini_model: str = Field(default="gemini-flash-latest")   # alias; dated models are retired regularly
    gemini_timeout_seconds: int = Field(default=20)
    tesseract_path: str = Field(default="tesseract")

    # ─── Database ─────────────────────────────────────────────────────
    database_url: str = Field(default="sqlite:///./autojustice.db")

    # ─── File Storage ─────────────────────────────────────────────────
    upload_dir: str = Field(default="uploads")
    fir_output_dir: str = Field(default="firs")
    max_upload_size_mb: int = Field(default=25)
    max_files_per_report: int = Field(default=10)


    # ─── Image Forensics ──────────────────────────────────────────────
    ela_quality: int = Field(default=90)                 # ELA JPEG re-save quality
    ela_tamper_threshold: float = Field(default=0.55)   # Score above = likely tampered

    # ─── Rate Limiting (anti-abuse) ───────────────────────────────────
    rate_limit_submissions_per_hour: int = Field(default=5)    # Per IP
    rate_limit_window_seconds: int = Field(default=3600)
    rate_limit_enabled: bool = Field(default=True)
    trust_proxy: bool = Field(default=False)   # true behind a proxy (Render, HF Spaces, nginx) that sets X-Forwarded-For


    # ─── Notifications (SMTP) ─────────────────────────────────────────
    # Simplest setup: a Brevo API key alone. The confirmed sender is looked up from the account.
    brevo_api_key: str = Field(default="")
    smtp_enabled: bool = Field(default=False)
    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587)
    smtp_username: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from_email: str = Field(default="")

    # ─── SMS OTP (Phase 2 — Twilio primary / Fast2SMS India fallback) ───
    public_url: str = Field(default="")                   # e.g. https://example.org, used for links in emails
    sms_enabled: bool = Field(default=False)
    sms_provider: str = Field(default="fast2sms")         # "twilio" | "fast2sms" | "2factor"
    twilio_account_sid: str = Field(default="")
    twilio_auth_token: str = Field(default="")
    twilio_from_number: str = Field(default="")           # +1XXXXXXXXXX
    fast2sms_api_key: str = Field(default="")             # Fast2SMS API key (India)
    twofactor_api_key: str = Field(default="")            # 2Factor.in API key (India OTP)

    # ─── DigiLocker OAuth 2.0 (Citizen Identity Verification) ────────
    digilocker_client_id: str = Field(default="")
    digilocker_client_secret: str = Field(default="")
    digilocker_redirect_uri: str = Field(default="http://localhost:8000/api/digilocker/callback")
    digilocker_use_sandbox: bool = Field(default=True)   # True = sandbox; False = production

    # ─── Follow-up Email (Phase 2 — automated updates to complainants) ─
    followup_emails_enabled: bool = Field(default=True)

    # ─── Police Station Identity ──────────────────────────────────────
    station_name: str = Field(default="Cyber Crime Police Station")
    station_address: str = Field(default="")
    station_code: str = Field(default="CC-001")
    station_state: str = Field(default="")
    station_district: str = Field(default="")

    @property
    def phone_required(self) -> bool:
        return self.require_phone == "yes" or (self.require_phone == "auto" and self.sms_enabled)

    @property
    def mail_enabled(self) -> bool:
        return bool(self.brevo_api_key) or self.smtp_enabled

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()

# Values that appear in this repository's history or examples are not secrets.
_PUBLIC_SECRETS = {"", "change-me-in-production-use-openssl-rand-hex-32", "replace_me_with_64_hex_chars_from_secrets_token_hex_32"}
SECRET_KEY_IS_TEMPORARY = settings.secret_key in _PUBLIC_SECRETS
if SECRET_KEY_IS_TEMPORARY:
    settings.secret_key = secrets.token_hex(32)

# ─── Resolve Absolute Paths ────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
UPLOAD_PATH = BASE_DIR / settings.upload_dir
FIR_PATH = BASE_DIR / settings.fir_output_dir

UPLOAD_PATH.mkdir(parents=True, exist_ok=True)
FIR_PATH.mkdir(parents=True, exist_ok=True)

# ─── Allowed Evidence File Types ───────────────────────────────────────
ALLOWED_EXTENSIONS = {
    # Images
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp",
    # Documents
    ".pdf", ".txt",
    # Videos (Phase 2 — deepfake forensics)
    ".mp4", ".mov", ".avi", ".webm", ".mkv", ".m4v",
}

VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".webm", ".mkv", ".m4v"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp"}
