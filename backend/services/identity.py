"""
Identity of complainants.

A complaint is registered only when the person behind it is confirmed: email, mobile
number (where SMS is available) and identity. Identity is confirmed through
DigiLocker, by an officer comparing an uploaded document, or in person.

The document image is deleted as soon as an officer decides. What stays is the type,
the last four characters, who checked it and when. Aadhaar copies are not accepted:
the number is protected by law, and DigiLocker confirms it without us holding it.
"""
import hashlib
import hmac
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from config import settings
from models.db_models import AuditLog, Citizen, Report
from services import site

DOCUMENTS = {
    "driving_licence": ("Driving licence", r"[A-Z]{2}\d{13}"),
    "voter_id": ("Voter ID", r"[A-Z]{3}\d{7}"),
    "passport": ("Passport", r"[A-Z]\d{7}"),
    "pan": ("PAN card", r"[A-Z]{3}P[A-Z]\d{4}[A-Z]"),
}
logger = logging.getLogger(__name__)
_AADHAAR = re.compile(r"[2-9]\d{11}")


def response_hours(risk_level: Optional[str]) -> int:
    return site.get({"HIGH": "respond_high_hours", "LOW": "respond_low_hours"}.get(risk_level, "respond_medium_hours"))


def clean_number(kind: str, number: str) -> str:
    """Normalised document number, or ValueError with a message for the citizen."""
    if kind not in DOCUMENTS:
        raise ValueError("Choose a document type.")
    value = re.sub(r"[\s/-]", "", number or "").upper()
    if _AADHAAR.fullmatch(value):
        raise ValueError("Please do not send your Aadhaar number. Use another document.")
    label, pattern = DOCUMENTS[kind]
    if not re.fullmatch(pattern, value):
        raise ValueError(f"This does not look like a {label} number. Check it and try again.")
    return value


def fingerprint(kind: str, number: str) -> str:
    """Lets us notice one document used by two people, without keeping the number."""
    return hmac.new((settings.data_key or "identity").encode(), f"{kind}:{number}".encode(), hashlib.sha256).hexdigest()


def outstanding(citizen: Optional[Citizen]) -> List[str]:
    """What is still needed before this person's complaints are registered."""
    if citizen is None:
        return ["email", "identity"]
    needed = []
    if not citizen.email_verified_at:
        needed.append("email")
    if settings.phone_required and not citizen.phone_verified_at:
        needed.append("phone")
    if citizen.identity_status != "VERIFIED":
        needed.append("identity")
    return needed


def register_complaints(db: Session, citizen: Citizen, actor: str, actor_id: Optional[str] = None) -> List[Report]:
    """Register every waiting complaint of a fully verified person. The caller commits."""
    if outstanding(citizen):
        return []
    waiting = db.query(Report).filter(Report.citizen_id == citizen.id, Report.registered_at.is_(None), Report.status != "PROCESSING").all()
    for report in waiting:
        register(db, report, actor, actor_id)
    return waiting


def register(db: Session, report: Report, actor: str, actor_id: Optional[str] = None) -> None:
    now = datetime.utcnow()
    report.registered_at = now
    report.due_at = report.due_at or now + timedelta(hours=response_hours(report.risk_level))
    # A complaint that looks fabricated waits for an officer even when the person is confirmed.
    if report.status == "TRIAGED" and report.fake_recommendation != "REJECT":
        report.status = "COMPLAINT_REGISTERED"
        _refresh_pdf(report)
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="COMPLAINT_REGISTERED", actor=actor, actor_id=actor_id))


def _refresh_pdf(report: Report) -> None:
    from services import pipeline
    try:
        pipeline.write_report_pdf(report)
    except Exception:
        logger.exception("PDF generation failed for %s", report.case_number)     # it is made again when opened


def compare_document(text: str, number: str, name: str) -> Tuple[bool, bool]:
    """Whether the number and the name can be read on the document. Help for the officer, not a decision."""
    squashed = re.sub(r"[^A-Z0-9]", "", (text or "").upper())
    words = [w for w in re.findall(r"[a-z]+", (name or "").lower()) if len(w) > 2]
    lower = (text or "").lower()
    return number in squashed, bool(words) and all(w in lower for w in words)
