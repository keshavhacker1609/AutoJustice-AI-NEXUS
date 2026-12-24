"""
AutoJustice Nexus - SQLAlchemy ORM Models
Chain-of-custody compliant schema with SHA-256 integrity fields.
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Float, Boolean, DateTime,
    ForeignKey, Integer, JSON, Index, LargeBinary
)
from sqlalchemy.orm import relationship
from database import Base


def generate_uuid():
    return str(uuid.uuid4())


# ─── Core Report Models ───────────────────────────────────────────────────────

class Report(Base):
    """
    Core forensic case record. Every mutation is logged in AuditLog.
    Immutable fields (sha256_*) are set on creation and never updated.
    """
    __tablename__ = "reports"

    # ─── Identity ─────────────────────────────────────────────────────
    id = Column(String(36), primary_key=True, default=generate_uuid)
    case_number = Column(String(20), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ─── Complainant PII (restrict access; encrypt the database volume in production) ──
    complainant_name = Column(String(255), nullable=False)
    complainant_phone = Column(String(20), nullable=True, index=True)
    complainant_email = Column(String(255), nullable=True, index=True)
    complainant_address = Column(Text, nullable=True)

    # ─── Incident Details ─────────────────────────────────────────────
    incident_description = Column(Text, nullable=False)
    incident_date = Column(String(50), nullable=True)
    incident_location = Column(String(500), nullable=True)

    # ─── AI Analysis Results ──────────────────────────────────────────
    extracted_text = Column(Text, nullable=True)
    risk_level = Column(String(10), nullable=True, index=True)
    risk_score = Column(Float, nullable=True)
    crime_category = Column(String(100), nullable=True, index=True)
    crime_subcategory = Column(String(100), nullable=True)
    reported_type = Column(String(20), nullable=True)         # what the complainant chose on the form

    # ─── Extracted Entities (for FIR) ─────────────────────────────────
    entities = Column(JSON, nullable=True)
    bns_sections = Column(JSON, nullable=True)
    ai_summary = Column(Text, nullable=True)

    # ─── Fake Report Detection ────────────────────────────────────────
    authenticity_score = Column(Float, nullable=True)
    is_flagged_fake = Column(Boolean, default=False, index=True)
    fake_flags = Column(JSON, nullable=True)
    fake_recommendation = Column(String(50), nullable=True)

    # ─── Image Forensics ──────────────────────────────────────────────
    forensics_tamper_score = Column(Float, nullable=True)     # 0=clean, 1=tampered
    forensics_flags = Column(JSON, nullable=True)             # List of forensic anomalies
    forensics_summary = Column(Text, nullable=True)

    # ─── DigiLocker Identity Verification ────────────────────────────
    digilocker_verified     = Column(Boolean, default=False, nullable=False)
    digilocker_name         = Column(String(255), nullable=True)   # Aadhaar-verified name
    digilocker_dob          = Column(String(20), nullable=True)    # DOB from DigiLocker
    digilocker_gender       = Column(String(10), nullable=True)    # Gender from DigiLocker
    digilocker_aadhaar_suffix = Column(String(10), nullable=True)  # Last 4 digits
    digilocker_method       = Column(String(50), nullable=True)    # OAuth2 / Demo
    citizen_verification_id = Column(String(36), ForeignKey("citizen_verifications.id"), nullable=True)

    # ─── Reporter Trust ───────────────────────────────────────────────
    reporter_trust_score = Column(Float, nullable=True)       # 0=untrusted, 1=trusted
    reporter_profile_id = Column(String(36), ForeignKey("reporter_profiles.id"), nullable=True)

    # ─── FIR Status ───────────────────────────────────────────────────
    status = Column(String(30), default="PENDING", index=True)
    is_priority = Column(Boolean, default=False, nullable=True)
    citizen_id = Column(String(36), ForeignKey("citizens.id"), nullable=True, index=True)
    registered_at = Column(DateTime, nullable=True, index=True)   # set once the complainant's identity is confirmed
    due_at = Column(DateTime, nullable=True, index=True)          # when an officer should have responded
    responded_at = Column(DateTime, nullable=True)                # first action by an officer
    officer_finding = Column(String(10), nullable=True)       # GENUINE | FALSE, set only by an officer
    fir_path = Column(String(500), nullable=True)
    fir_generated_at = Column(DateTime, nullable=True)
    assigned_officer = Column(String(255), nullable=True, index=True)
    assigned_officer_id = Column(String(36), ForeignKey("officer_users.id"), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    closure_reason = Column(Text, nullable=True)

    # ─── Jurisdiction (Phase 2 — inter-state forwarding) ──────────────
    detected_state = Column(String(100), nullable=True, index=True)
    detected_district = Column(String(100), nullable=True)
    detected_jurisdiction = Column(String(100), nullable=True)   # E.g. "Delhi Cyber Cell"
    jurisdiction_confidence = Column(Float, nullable=True)       # 0.0 - 1.0
    is_forwarded = Column(Boolean, default=False, index=True)
    forwarded_to_station = Column(String(255), nullable=True)
    forwarded_to_state = Column(String(100), nullable=True)
    forwarded_at = Column(DateTime, nullable=True)
    forwarded_by = Column(String(255), nullable=True)
    forwarding_reason = Column(Text, nullable=True)

    # ─── Chain of Custody (SHA-256 Hashes) ───────────────────────────
    content_hash = Column(String(64), nullable=True, index=True)
    fir_hash = Column(String(64), nullable=True)

    # ─── Submission Metadata ──────────────────────────────────────────
    submission_ip = Column(String(45), nullable=True)
    user_agent = Column(String(500), nullable=True)

    # ─── Relationships ────────────────────────────────────────────────
    evidence_files = relationship("EvidenceFile", back_populates="report", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="report", cascade="all, delete-orphan")
    case_notes = relationship("CaseNote", back_populates="report", cascade="all, delete-orphan")
    reporter_profile = relationship("ReporterProfile", back_populates="reports")
    citizen = relationship("Citizen", back_populates="reports")
    leads = relationship("CaseLead", cascade="all, delete-orphan")
    messages = relationship("CaseMessage", cascade="all, delete-orphan", order_by="CaseMessage.created_at")
    assigned_officer_user = relationship("OfficerUser", back_populates="assigned_reports")
    citizen_verification  = relationship("CitizenVerification", back_populates="reports", foreign_keys=[citizen_verification_id])

    __table_args__ = (
        Index("ix_reports_created_risk", "created_at", "risk_level"),
    )


class EvidenceFile(Base):
    """
    Individual evidence file record. SHA-256 hashed on upload for tamper detection.
    The hash supports a certificate under Section 63, Bharatiya Sakshya Adhiniyam 2023.
    """
    __tablename__ = "evidence_files"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("reports.id"), nullable=False, index=True)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    original_filename = Column(String(500), nullable=False)
    stored_filename = Column(String(500), nullable=False)
    file_type = Column(String(20), nullable=False)
    file_size_bytes = Column(Integer, nullable=True)
    mime_type = Column(String(100), nullable=True)

    # ─── Integrity Fields ───────────────────────────────
    sha256_hash = Column(String(64), nullable=False)
    ocr_text = Column(Text, nullable=True)
    ocr_confidence = Column(Float, nullable=True)

    # ─── Forensic Metadata ────────────────────────────────────────────
    exif_data = Column(JSON, nullable=True)
    is_tampered = Column(Boolean, default=False)
    tamper_score = Column(Float, nullable=True)         # 0=clean, 1=definitely tampered
    tamper_flags = Column(JSON, nullable=True)          # Specific anomalies found
    ela_analysis = Column(JSON, nullable=True)          # ELA heatmap statistics
    gps_lat = Column(Float, nullable=True)              # Extracted GPS latitude
    gps_lon = Column(Float, nullable=True)              # Extracted GPS longitude

    report = relationship("Report", back_populates="evidence_files")


class AuditLog(Base):
    """
    Immutable audit trail for every system action. Required for legal defensibility.
    Records must never be deleted or modified.
    """
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("reports.id"), nullable=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    action = Column(String(100), nullable=False, index=True)
    actor = Column(String(255), nullable=True)
    actor_id = Column(String(36), nullable=True)
    details = Column(JSON, nullable=True)
    ip_address = Column(String(45), nullable=True)

    # Seal: see services/audit.py
    seq = Column(Integer, nullable=True, index=True)
    entry_hash = Column(String(64), nullable=True)
    seal_key = Column(String(12), nullable=True)

    report = relationship("Report", back_populates="audit_logs")


class CaseNote(Base):
    """
    Officer notes attached to a case. Immutable once written (only officer who wrote can delete).
    """
    __tablename__ = "case_notes"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("reports.id"), nullable=False, index=True)
    officer_id = Column(String(36), ForeignKey("officer_users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    note_text = Column(Text, nullable=False)
    is_internal = Column(Boolean, default=True)   # Internal = not visible to citizen

    report = relationship("Report", back_populates="case_notes")
    officer = relationship("OfficerUser", back_populates="case_notes")


# ─── User / Auth Models ───────────────────────────────────────────────────────

class OfficerUser(Base):
    """
    Police officer account for dashboard access.
    Passwords are stored as bcrypt hashes — never plaintext.
    """
    __tablename__ = "officer_users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    username = Column(String(50), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    badge_number = Column(String(50), nullable=True, unique=True)
    email = Column(String(255), nullable=True, unique=True)
    rank = Column(String(100), nullable=True)                # Inspector, SI, etc.
    department = Column(String(255), nullable=True)
    phone = Column(String(20), nullable=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="officer")             # admin / officer / read_only
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)

    failed_logins = Column(Integer, default=0, nullable=True)
    locked_until = Column(DateTime, nullable=True)
    token_version = Column(Integer, default=0, nullable=True)     # raising it ends every session
    must_change_password = Column(Boolean, default=False, nullable=True)
    totp_secret = Column(String(64), nullable=True)
    totp_enabled = Column(Boolean, default=False, nullable=True)
    totp_last_step = Column(Integer, nullable=True)
    recovery_codes = Column(JSON, nullable=True)                  # hashes of unused codes

    assigned_reports = relationship("Report", back_populates="assigned_officer_user")
    case_notes = relationship("CaseNote", back_populates="officer")


# ─── Reporter Reputation Models ───────────────────────────────────────────────

class ReporterProfile(Base):
    """
    Aggregated profile for a repeat reporter (identified by phone or email).
    Enables trust scoring based on historical submission quality.
    """
    __tablename__ = "reporter_profiles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    phone = Column(String(20), nullable=True, unique=True, index=True)
    email = Column(String(255), nullable=True, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)

    # ─── Submission History ───────────────────────────────────────────
    total_submissions = Column(Integer, default=0)
    genuine_count = Column(Integer, default=0)       # Verified genuine reports
    fake_flagged_count = Column(Integer, default=0)  # Reports flagged/rejected as fake
    high_risk_count = Column(Integer, default=0)     # HIGH risk reports submitted
    fir_generated_count = Column(Integer, default=0) # Reports that led to FIR

    # ─── Computed Trust Score ─────────────────────────────────────────
    trust_score = Column(Float, default=0.70)        # 0.0 (blocked) → 1.0 (fully trusted)
    is_blocked = Column(Boolean, default=False)      # Permanently blocked spammer
    block_reason = Column(Text, nullable=True)

    reports = relationship("Report", back_populates="reporter_profile")
    verifications = relationship("CitizenVerification", back_populates="reporter_profile")


# ─── DigiLocker Citizen Verification ─────────────────────────────────────────

class CitizenVerification(Base):
    """
    Persistent record of every DigiLocker identity verification.
    Linked to Reports and ReporterProfiles for full audit trail.
    Sessions survive server restarts (DB-backed, not in-memory).
    """
    __tablename__ = "citizen_verifications"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)

    # ─── Session Token ────────────────────────────────────────────────
    session_token = Column(String(128), unique=True, nullable=False, index=True)

    # ─── Aadhaar-verified Identity ────────────────────────────────────
    verified_name    = Column(String(255), nullable=False)
    dob              = Column(String(20), nullable=True)   # DD/MM/YYYY from DigiLocker
    gender           = Column(String(10), nullable=True)   # M / F / T
    aadhaar_suffix   = Column(String(10), nullable=True)   # Last 4 digits only
    aadhaar_masked   = Column(String(20), nullable=True)   # XXXX-XXXX-XXXX-1234
    digilocker_id    = Column(String(100), nullable=True)  # DigiLocker unique user ID

    # ─── Verification Metadata ────────────────────────────────────────
    verification_method = Column(String(50), nullable=False)  # DigiLocker-OAuth2-PKCE / Demo
    is_demo          = Column(Boolean, default=False, nullable=False)
    is_used          = Column(Boolean, default=False, nullable=False)  # True after report submitted
    is_expired       = Column(Boolean, default=False, nullable=False)

    # ─── Request Metadata (for fraud detection) ───────────────────────
    ip_address       = Column(String(45), nullable=True)
    user_agent       = Column(String(500), nullable=True)

    # ─── Linkage ──────────────────────────────────────────────────────
    reporter_profile_id = Column(String(36), ForeignKey("reporter_profiles.id"), nullable=True)

    # ─── Relationships ────────────────────────────────────────────────
    reporter_profile = relationship("ReporterProfile", back_populates="verifications")
    reports = relationship("Report", back_populates="citizen_verification")


# ─── Citizens ─────────────────────────────────────────────────────────────────

class Citizen(Base):
    """A person who files complaints. Signs in with a code sent to their email."""
    __tablename__ = "citizens"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    phone = Column(String(20), nullable=True, index=True)
    full_name = Column(String(255), nullable=True)
    address = Column(Text, nullable=True)
    email_verified_at = Column(DateTime, nullable=True)
    phone_verified_at = Column(DateTime, nullable=True)
    consent_version = Column(String(20), nullable=True)
    consent_at = Column(DateTime, nullable=True)
    token_version = Column(Integer, default=0, nullable=False)

    # NONE | PENDING | VERIFIED | REJECTED
    identity_status = Column(String(10), default="NONE", nullable=False, index=True)
    identity_type = Column(String(20), nullable=True)
    identity_last4 = Column(String(4), nullable=True)
    identity_name = Column(String(255), nullable=True)
    identity_fingerprint = Column(String(64), nullable=True, index=True)
    identity_file = Column(String(100), nullable=True)            # removed once decided
    identity_checks = Column(JSON, nullable=True)
    identity_submitted_at = Column(DateTime, nullable=True)
    identity_decided_at = Column(DateTime, nullable=True)
    identity_decided_by = Column(String(255), nullable=True)
    identity_note = Column(Text, nullable=True)

    reports = relationship("Report", back_populates="citizen")


class CaseMessage(Base):
    """Correspondence between the complainant and the officers on a case."""
    __tablename__ = "case_messages"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("reports.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    from_citizen = Column(Boolean, nullable=False)
    officer_id = Column(String(36), ForeignKey("officer_users.id"), nullable=True)
    body = Column(Text, nullable=False)
    read_at = Column(DateTime, nullable=True)

    officer = relationship("OfficerUser")


class CaseLead(Base):
    """One suspect detail named in a case, for finding other cases that share it."""
    __tablename__ = "case_leads"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("reports.id"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)
    value = Column(String(255), nullable=False, index=True)


class StoredFile(Base):
    """File contents, on hosts without a permanent disk."""
    __tablename__ = "stored_files"

    name = Column(String(100), primary_key=True)
    data = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SiteSetting(Base):
    """A setting changed by an administrator. See services/site.py."""
    __tablename__ = "site_settings"

    key = Column(String(50), primary_key=True)
    value = Column(JSON, nullable=False)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
