"""
AutoJustice Nexus - Pydantic Request/Response Schemas
"""
from datetime import datetime, timezone
from typing import Annotated, Any, Dict, List, Optional

from pydantic import BaseModel, Field, PlainSerializer


def _utc_iso(value: datetime) -> str:
    """Stored timestamps are naive UTC; mark them so browsers convert correctly."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_utc_iso, return_type=str)]
STATUSES = ("PENDING", "PROCESSING", "TRIAGED", "COMPLAINT_REGISTERED", "UNDER_INVESTIGATION", "CLOSED", "ARCHIVED")


# ─── Authentication Schemas ───────────────────────────────────────────────────

class OfficerLoginRequest(BaseModel):
    username: str
    password: str
    code: Optional[str] = Field(None, max_length=20)      # from the authenticator app, or a recovery code


class Token(BaseModel):
    """With code_required set, the password was right and a two-step code is still needed."""
    code_required: bool = False
    access_token: Optional[str] = None
    token_type: str = "bearer"
    officer_id: Optional[str] = None
    full_name: Optional[str] = None
    role: Optional[str] = None
    badge_number: Optional[str] = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=10, max_length=72)


class OfficerCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=10, max_length=72)
    badge_number: Optional[str] = None
    email: Optional[str] = None
    rank: Optional[str] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    role: str = Field(default="officer", pattern="^(admin|officer|read_only)$")


class OfficerResponse(BaseModel):
    id: str
    username: str
    full_name: str
    badge_number: Optional[str]
    email: Optional[str]
    rank: Optional[str]
    department: Optional[str]
    role: str
    is_active: bool
    last_login: Optional[UtcDatetime]
    created_at: UtcDatetime
    totp_enabled: Optional[bool] = False
    must_change_password: Optional[bool] = False
    two_step_required: bool = False

    model_config = {"from_attributes": True}


# ─── Report Submission ────────────────────────────────────────────────────────

class EvidenceFileResponse(BaseModel):
    id: str
    original_filename: str
    file_type: str
    file_size_bytes: Optional[int]
    sha256_hash: str
    ocr_text: Optional[str]
    ocr_confidence: Optional[float]
    uploaded_at: UtcDatetime
    is_tampered: bool
    tamper_score: Optional[float]
    tamper_flags: Optional[List[str]]
    gps_lat: Optional[float]
    gps_lon: Optional[float]
    ela_analysis: Optional[Dict[str, Any]] = None
    exif_data: Optional[Dict[str, Any]] = None

    model_config = {"from_attributes": True}


# ─── Report Response (Full Detail) ───────────────────────────────────────────

class ReportResponse(BaseModel):
    id: str
    case_number: str
    created_at: UtcDatetime
    status: str

    complainant_name: str
    complainant_phone: Optional[str] = None
    complainant_email: Optional[str] = None
    complainant_address: Optional[str] = None
    incident_description: str
    incident_date: Optional[str]
    incident_location: Optional[str]

    extracted_text: Optional[str]
    risk_level: Optional[str]
    risk_score: Optional[float]
    crime_category: Optional[str]
    crime_subcategory: Optional[str]
    reported_type: Optional[str] = None
    ai_summary: Optional[str]
    entities: Optional[Dict[str, Any]]
    bns_sections: Optional[List[str]]

    authenticity_score: Optional[float]
    is_flagged_fake: bool
    fake_flags: Optional[List[str]]
    fake_recommendation: Optional[str]

    forensics_tamper_score: Optional[float]
    forensics_flags: Optional[List[str]]
    forensics_summary: Optional[str]

    reporter_trust_score: Optional[float]

    digilocker_verified: bool = False
    digilocker_name: Optional[str] = None

    content_hash: Optional[str]
    fir_path: Optional[str]
    fir_hash: Optional[str]
    fir_generated_at: Optional[UtcDatetime]
    assigned_officer: Optional[str]
    assigned_officer_id: Optional[str] = None
    submission_ip: Optional[str]

    is_priority: Optional[bool] = False
    officer_finding: Optional[str] = None
    closure_reason: Optional[str] = None
    detected_state: Optional[str] = None
    detected_district: Optional[str] = None
    is_forwarded: Optional[bool] = False
    forwarded_to_station: Optional[str] = None
    updated_at: Optional[UtcDatetime] = None
    registered_at: Optional[UtcDatetime] = None
    due_at: Optional[UtcDatetime] = None
    responded_at: Optional[UtcDatetime] = None
    complainant: Optional[Dict[str, Any]] = None

    evidence_files: List[EvidenceFileResponse] = []

    model_config = {"from_attributes": True}


class SubmissionReceipt(BaseModel):
    """What the complainant gets back. Contains no internal assessment."""
    id: str
    case_number: str
    created_at: UtcDatetime
    status: str
    content_hash: str
    files_accepted: List[str]
    files_rejected: List[str]
    access_token: str
    citizen_token: str
    outstanding: List[str]


class PublicCaseStatus(BaseModel):
    """Visible to anyone holding the case number, so it carries no personal data."""
    case_number: str
    created_at: UtcDatetime
    updated_at: Optional[UtcDatetime] = None
    status: str
    registered: bool
    station: str
    officer_assigned: bool
    evidence_count: int
    public_notes: List[Dict[str, Any]] = []


# ─── Report List (Compact) ────────────────────────────────────────────────────

class ReportListItem(BaseModel):
    id: str
    case_number: str
    created_at: UtcDatetime
    status: str
    complainant_name: str
    risk_level: Optional[str]
    risk_score: Optional[float]
    crime_category: Optional[str]
    is_flagged_fake: bool
    fake_recommendation: Optional[str]
    authenticity_score: Optional[float]
    forensics_tamper_score: Optional[float]
    reporter_trust_score: Optional[float]
    assigned_officer: Optional[str]
    evidence_count: int = 0
    crime_subcategory: Optional[str] = None
    fake_flags: Optional[List[str]] = None
    is_priority: Optional[bool] = False
    has_report: bool = False
    digilocker_verified: bool = False
    registered: bool = False
    due_at: Optional[UtcDatetime] = None
    responded: bool = False
    unread_messages: int = 0

    model_config = {"from_attributes": True}


# ─── Case Management Schemas ──────────────────────────────────────────────────

class CaseAssignRequest(BaseModel):
    officer_id: str
    notes: Optional[str] = None


class CaseStatusUpdateRequest(BaseModel):
    status: str = Field(..., pattern="^(TRIAGED|COMPLAINT_REGISTERED|UNDER_INVESTIGATION|CLOSED)$")
    reason: Optional[str] = None


class CaseNoteCreate(BaseModel):
    note_text: str = Field(..., min_length=2, max_length=5000)
    is_internal: bool = True


class MessageCreate(BaseModel):
    body: str = Field(..., min_length=2, max_length=3000)


class CaseNoteResponse(BaseModel):
    id: str
    report_id: str
    officer_id: str
    created_at: UtcDatetime
    note_text: str
    is_internal: bool
    officer_name: Optional[str] = None

    model_config = {"from_attributes": True}


class CaseSearchRequest(BaseModel):
    query: Optional[str] = None
    risk_level: Optional[str] = None
    status: Optional[str] = None
    crime_category: Optional[str] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    assigned_officer_id: Optional[str] = None
    is_flagged_fake: Optional[bool] = None
    limit: int = Field(default=50, le=200)
    offset: int = Field(default=0, ge=0)


# ─── Dashboard Statistics ─────────────────────────────────────────────────────

class RiskDistribution(BaseModel):
    high: int = 0
    medium: int = 0
    low: int = 0
    pending: int = 0


class DashboardStats(BaseModel):
    total_reports: int
    awaiting_identity: int = 0
    identity_checks: int = 0
    overdue: int = 0
    unread_messages: int = 0
    pending_triage: int
    firs_generated: int
    fake_flagged: int
    risk_distribution: RiskDistribution
    top_crime_categories: List[Dict[str, Any]]
    recent_reports: List[ReportListItem]
    daily_submissions: List[Dict[str, Any]]
    avg_authenticity_score: float
    high_risk_today: int
    under_investigation: int
    avg_tamper_score: float


# ─── AI Analysis Result (Internal) ───────────────────────────────────────────

class TriageResult(BaseModel):
    risk_level: str
    risk_score: float
    crime_category: str
    crime_subcategory: str
    ai_summary: str
    entities: Dict[str, Any]
    bns_sections: List[str]


class FakeDetectionResult(BaseModel):
    authenticity_score: float
    is_suspicious: bool
    flags: List[str]
    recommendation: str  # GENUINE / REVIEW / REJECT
    details: Dict[str, Any]
