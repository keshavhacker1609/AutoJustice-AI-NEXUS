"""Complaint submission, public tracking, and officer access to reports and evidence."""
import logging
import mimetypes
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, selectinload

from config import FIR_PATH, settings
from database import get_db
from middleware.rate_limiter import client_ip
from models.db_models import AuditLog, CaseMessage, CaseNote, Citizen, EvidenceFile, OfficerUser, Report
from models.schemas import PublicCaseStatus, ReportListItem, ReportResponse, SubmissionReceipt, _utc_iso
from routers import citizen as citizens
from routers.auth import _decode_token, case_token, read_case_token, require_editor, require_officer, verified_contact
from services import identity as identities, pipeline, storage
from services.ai_triage_service import REPORTED_TYPES
from services.hash_service import HashService
from services.upload_check import kind_of, problem_with

logger = logging.getLogger(__name__)
router = APIRouter()


def _new_case_number(db: Session) -> str:
    year = datetime.utcnow().year
    while True:
        number = f"CY-{year}-{secrets.randbelow(90_000_000) + 10_000_000}"
        if not db.query(Report.id).filter(Report.case_number == number).first():
            return number


def get_report_or_404(report_id: str, db: Session) -> Report:
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "Case not found.")
    return report


def list_item(r: Report) -> ReportListItem:
    return ReportListItem(
        id=r.id, case_number=r.case_number, created_at=r.created_at, status=r.status, complainant_name=r.complainant_name,
        risk_level=r.risk_level, risk_score=r.risk_score, crime_category=r.crime_category, crime_subcategory=r.crime_subcategory,
        is_flagged_fake=bool(r.is_flagged_fake), fake_recommendation=r.fake_recommendation, fake_flags=r.fake_flags,
        authenticity_score=r.authenticity_score, forensics_tamper_score=r.forensics_tamper_score, reporter_trust_score=r.reporter_trust_score,
        assigned_officer=r.assigned_officer, evidence_count=len(r.evidence_files), digilocker_verified=bool(r.digilocker_verified),
        is_priority=bool(r.is_priority), has_report=bool(r.fir_path), registered=r.registered_at is not None, due_at=r.due_at,
        responded=r.responded_at is not None, unread_messages=sum(m.from_citizen and m.read_at is None for m in r.messages))


# What officers work on: confirmed complainants, and urgent cases that must not wait for the identity check.
IN_SCOPE = or_(Report.registered_at.isnot(None), Report.risk_level == "HIGH")


def overdue_condition():
    return and_(Report.due_at < datetime.utcnow(), Report.responded_at.is_(None), Report.status.notin_(("CLOSED", "ARCHIVED")))


# --- Submission --------------------------------------------------------------

@router.post("/submit", response_model=SubmissionReceipt)
async def submit_report(
    request: Request,
    background_tasks: BackgroundTasks,
    complainant_name: str = Form(..., min_length=2, max_length=255),
    incident_description: str = Form(...),
    consent: bool = Form(...),
    otp_session_token: Optional[str] = Form(None),
    phone_otp_token: Optional[str] = Form(None),
    digilocker_session_token: Optional[str] = Form(None),
    complainant_phone: Optional[str] = Form(None, max_length=20),
    complainant_address: Optional[str] = Form(None, max_length=1000),
    incident_type: Optional[str] = Form(None, max_length=20),
    incident_date: Optional[str] = Form(None, max_length=50),
    incident_location: Optional[str] = Form(None, max_length=500),
    evidence_files: List[UploadFile] = File(default=[]),
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """Accept a complaint and return a receipt at once; analysis continues in the background."""
    if not consent:
        raise HTTPException(400, "Please confirm the declaration before filing.")
    # The contact details stored are the ones that were verified, not whatever the form says.
    citizen = _signed_in_citizen(authorization, db)
    email = citizen.email if citizen else verified_contact(otp_session_token, "email")
    if not email:
        raise HTTPException(401, "Your email verification has expired. Please verify your email again.")
    checked_phone = verified_contact(phone_otp_token, "sms") or (citizen.phone if citizen and citizen.phone_verified_at else None)
    phone = checked_phone or (complainant_phone or "").strip() or None

    description = incident_description.strip()
    if len(description) < 20:
        raise HTTPException(400, "Please describe the incident in at least 20 characters.")
    if len(description) > 5000:
        raise HTTPException(400, "The description can be at most 5,000 characters.")
    name = complainant_name.strip()
    if len(name) < 2:
        raise HTTPException(400, "Please enter your full name.")

    profile = pipeline.trust.get_or_create_profile(db, phone, email)
    if profile and profile.is_blocked:
        raise HTTPException(403, "Online filing is not available for this contact. Please visit your nearest police station.")
    frequent, frequency_note = pipeline.trust.check_submission_frequency(db, profile)

    # Read and check every file before anything is saved.
    uploads = [u for u in evidence_files if u.filename]
    if len(uploads) > settings.max_files_per_report:
        raise HTTPException(400, f"You can attach at most {settings.max_files_per_report} files.")
    accepted, rejected = [], []
    limit = settings.max_upload_size_mb * 1024 * 1024
    for upload in uploads:
        content = await upload.read(limit + 1)
        if len(content) > limit:
            raise HTTPException(413, f"{upload.filename} is larger than {settings.max_upload_size_mb} MB.")
        problem = problem_with(upload.filename, content)
        if problem:
            rejected.append(f"{upload.filename}: {problem}")
        else:
            accepted.append((upload, content))

    identity = _verified_identity(digilocker_session_token, db)
    report = Report(
        id=str(uuid.uuid4()), case_number=_new_case_number(db), complainant_name=name, complainant_phone=phone, complainant_email=email,
        complainant_address=(complainant_address or "").strip() or None, incident_description=description,
        incident_date=(incident_date or "").strip() or None, incident_location=(incident_location or "").strip() or None,
        reported_type=incident_type if incident_type in REPORTED_TYPES else None,
        status="PROCESSING", submission_ip=client_ip(request), user_agent=request.headers.get("User-Agent", "")[:500],
        reporter_profile_id=profile.id if profile else None, reporter_trust_score=pipeline.trust.get_trust_score(profile),
        digilocker_verified=bool(identity), content_hash=HashService.hash_report_content(description, "", name))
    if identity:
        report.digilocker_name, report.digilocker_dob, report.digilocker_gender = identity["name"], identity["dob"], identity["gender"]
        report.digilocker_aadhaar_suffix, report.digilocker_method = identity["aadhaar_suffix"], identity["verification_method"]
        report.citizen_verification_id = identity["id"]
    written = []
    try:
        for upload, content in accepted:
            stored = f"{uuid.uuid4()}{Path(upload.filename).suffix.lower()}"
            storage.save(stored, content, db)
            written.append(stored)
        citizen = citizen or citizens.get_or_create(db, email)
        _update_citizen(citizen, report, checked_phone, identity)
        db.add(report)
        db.flush()
        for (upload, content), stored in zip(accepted, written):
            db.add(EvidenceFile(
                id=str(uuid.uuid4()), report_id=report.id, original_filename=Path(upload.filename).name[:255], stored_filename=stored,
                file_type=kind_of(upload.filename), file_size_bytes=len(content), mime_type=(upload.content_type or "")[:100],
                sha256_hash=HashService.hash_bytes(content)))
        pipeline.trust.record_submission(db, profile, report.id)
        db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="REPORT_SUBMITTED", actor="CITIZEN", ip_address=report.submission_ip,
                        details={"files_accepted": len(accepted), "files_rejected": len(rejected)}))
        db.commit()
    except Exception:
        db.rollback()
        for stored in written:
            storage.delete(stored)
        raise
    db.refresh(report)

    if identity:
        from routers.digilocker import service as digilocker
        digilocker.mark_session_used(digilocker_session_token, db)
    background_tasks.add_task(pipeline.process_report, report.id, frequency_note if frequent else "")
    return SubmissionReceipt(
        id=report.id, case_number=report.case_number, created_at=report.created_at, status=report.status, content_hash=report.content_hash,
        files_accepted=[Path(u.filename).name for u, _ in accepted], files_rejected=rejected, access_token=case_token(report.id),
        citizen_token=citizens.issue_token(citizen), outstanding=identities.outstanding(citizen))


def _signed_in_citizen(authorization: str, db: Session) -> Optional[Citizen]:
    payload = _decode_token(authorization.removeprefix("Bearer ").strip()) if authorization else None
    citizen = db.get(Citizen, payload["citizen"]) if payload and payload.get("citizen") else None
    return citizen if citizen and payload.get("v") == (citizen.token_version or 0) else None


def _update_citizen(citizen: Citizen, report: Report, phone: Optional[str], digilocker: Optional[dict]) -> None:
    now = datetime.utcnow()
    if citizen.identity_status in ("PENDING", "VERIFIED"):
        report.complainant_name = citizen.full_name or report.complainant_name       # the name that was checked
    else:
        citizen.full_name = report.complainant_name
        if digilocker:
            citizen.identity_status, citizen.identity_type, citizen.identity_decided_at = "VERIFIED", "digilocker", now
            citizen.identity_decided_by = "DigiLocker"
            citizen.full_name = citizen.identity_name = report.complainant_name = digilocker["name"] or report.complainant_name
    citizen.address = report.complainant_address or citizen.address
    if phone and not citizen.phone_verified_at:
        citizen.phone, citizen.phone_verified_at = phone, now
    citizen.consent_version, citizen.consent_at = citizens.CONSENT_VERSION, now
    report.citizen = citizen


def _verified_identity(token: Optional[str], db: Session) -> Optional[dict]:
    """A real, unused DigiLocker verification. Demo sessions never count."""
    if not token:
        return None
    from routers.digilocker import service as digilocker
    profile = digilocker.verify_session(token, db)
    return profile if profile and not profile["is_demo"] and not profile["is_used"] else None


@router.post("/validate-evidence")
async def validate_evidence(file: UploadFile = File(...)):
    """Check a file's type before submission, so problems show up early."""
    content = await file.read(2048)
    problem = problem_with(file.filename or "", content)
    return {"valid": problem is None, "filename": file.filename, "problem": problem}


# --- Public tracking ---------------------------------------------------------

def _by_case_number(case_number: str, db: Session) -> Report:
    report = db.query(Report).filter(Report.case_number == case_number.strip().upper()).first()
    if not report:
        raise HTTPException(404, "No case found with that number.")
    return report


@router.get("/track/{case_number}", response_model=PublicCaseStatus)
def track_case(case_number: str, db: Session = Depends(get_db)):
    """Progress of a case. Shows no personal data and no internal assessment."""
    report = _by_case_number(case_number, db)
    notes = db.query(CaseNote).filter(CaseNote.report_id == report.id, CaseNote.is_internal.is_(False)).order_by(CaseNote.created_at).all()
    return PublicCaseStatus(
        case_number=report.case_number, created_at=report.created_at, updated_at=report.updated_at, status=report.status, registered=report.registered_at is not None,
        station=report.forwarded_to_station or settings.station_name, officer_assigned=bool(report.assigned_officer_id),
        evidence_count=len(report.evidence_files), public_notes=[{"text": n.note_text, "created_at": _utc_iso(n.created_at)} for n in notes])


@router.get("/track/{case_number}/acknowledgement")
def download_acknowledgement(case_number: str, x_case_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Complainant's own copy; needs the token issued with the receipt."""
    report = _by_case_number(case_number, db)
    if read_case_token(x_case_token) != report.id:
        raise HTTPException(403, "This download is only available right after filing. Ask the police station for a copy.")
    path = pipeline.generator.generate_acknowledgement(pipeline.report_data(report), FIR_PATH / f"ACK_{report.case_number}.pdf")
    return FileResponse(path, media_type="application/pdf", filename=f"Acknowledgement_{report.case_number}.pdf")


# --- Officer access ----------------------------------------------------------

@router.get("/", response_model=List[ReportListItem])
def list_reports(
    response: Response,
    limit: int = 50, offset: int = 0,
    q: Optional[str] = None, risk_level: Optional[str] = None, status: Optional[str] = None, category: Optional[str] = None,
    view: str = "main", overdue: bool = False, unread: bool = False,
    needs_review: bool = False, edited_evidence: bool = False, mine: bool = False, has_report: bool = False,
    db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer),
):
    """Case list, newest first with priority cases on top. Total count is in X-Total-Count."""
    query = db.query(Report).options(selectinload(Report.evidence_files), selectinload(Report.messages))
    if view == "awaiting":
        query = query.filter(Report.registered_at.is_(None), Report.status.notin_(("CLOSED", "ARCHIVED")))
    elif view != "all" and not (q and q.strip()):       # a search looks everywhere
        query = query.filter(IN_SCOPE)
    if overdue:
        query = query.filter(overdue_condition())
    if unread:
        query = query.filter(Report.messages.any(and_(CaseMessage.from_citizen.is_(True), CaseMessage.read_at.is_(None))))
    if q and q.strip():
        term = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(or_(*(column.ilike(term, escape="\\") for column in (
            Report.case_number, Report.complainant_name, Report.complainant_phone, Report.complainant_email,
            Report.incident_description, Report.extracted_text))))
    if risk_level:
        query = query.filter(Report.risk_level == risk_level.upper())
    if status:
        query = query.filter(Report.status == status.upper())
    if category:
        query = query.filter(Report.crime_category == category)
    if needs_review:
        query = query.filter(Report.fake_recommendation.in_(("REVIEW", "REJECT")), Report.officer_finding.is_(None),
                             Report.status.notin_(("CLOSED", "ARCHIVED")))
    if edited_evidence:
        query = query.filter(Report.forensics_tamper_score >= 0.30)
    if mine:
        query = query.filter(Report.assigned_officer_id == officer.id)
    if has_report:
        query = query.filter(Report.fir_path.isnot(None))
    response.headers["X-Total-Count"] = str(query.count())
    rows = query.order_by(Report.is_priority.is_(True).desc(), Report.created_at.desc()).offset(max(offset, 0)).limit(max(1, min(limit, 200))).all()
    return [list_item(r) for r in rows]


@router.get("/{report_id}", response_model=ReportResponse)
def get_report(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    report = get_report_or_404(report_id, db)
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="CASE_VIEWED", actor=officer.username, actor_id=officer.id))
    db.commit()
    result, person = ReportResponse.model_validate(report), report.citizen
    if person:
        result.complainant = {
            "identity": person.identity_status, "document": identities.DOCUMENTS.get(person.identity_type, (person.identity_type,))[0], "last4": person.identity_last4,
            "confirmed_by": person.identity_decided_by if person.identity_status == "VERIFIED" else None, "email_verified": bool(person.email_verified_at),
            "phone_verified": bool(person.phone_verified_at) and person.phone == report.complainant_phone, "outstanding": identities.outstanding(person),
            "other_complaints": db.query(Report).filter(Report.citizen_id == person.id, Report.id != report.id).count()}
    return result


@router.get("/{report_id}/evidence/{evidence_id}")
def get_evidence(report_id: str, evidence_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Original evidence file, exactly as received."""
    item = db.query(EvidenceFile).filter(EvidenceFile.id == evidence_id, EvidenceFile.report_id == report_id).first()
    data = storage.load(item.stored_filename) if item else None
    if data is None:
        raise HTTPException(404, "Evidence file not found.")
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report_id, action="EVIDENCE_OPENED", actor=officer.username, actor_id=officer.id,
                    details={"file": item.original_filename}))
    db.commit()
    return Response(data, media_type=mimetypes.guess_type(item.original_filename)[0] or "application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.original_filename)}", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@router.get("/{report_id}/fir/download")
def download_report_pdf(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    report = get_report_or_404(report_id, db)
    if not report.fir_path:
        raise HTTPException(404, "No report has been prepared for this case yet.")
    path = FIR_PATH / Path(report.fir_path).name
    if not path.exists():      # storage is temporary on some hosts
        path = pipeline.write_report_pdf(report)
        db.commit()
    return FileResponse(path, media_type="application/pdf", filename=f"ComplaintReport_{report.case_number}.pdf")


@router.post("/{report_id}/generate-fir")
def generate_report_pdf(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_editor)):
    """Prepare or refresh the PDF. Does not reopen or advance a case that is already further along."""
    report = get_report_or_404(report_id, db)
    try:
        pipeline.write_report_pdf(report)
    except Exception:
        db.rollback()
        logger.exception("PDF generation failed for %s", report.case_number)
        raise HTTPException(500, "The report could not be generated.")
    if report.registered_at and report.status in ("PENDING", "TRIAGED"):
        report.status = "COMPLAINT_REGISTERED"
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="REPORT_GENERATED", actor=officer.username, actor_id=officer.id))
    db.commit()
    return {"success": True, "fir_path": report.fir_path, "case_number": report.case_number}


@router.get("/{report_id}/verify-integrity")
def verify_evidence_integrity(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Compare every stored file with the hash recorded when it was received."""
    report = get_report_or_404(report_id, db)
    results = []
    for item in report.evidence_files:
        data = storage.load(item.stored_filename)
        if data is None:
            results.append({"file": item.original_filename, "status": "FILE_MISSING", "stored_hash": item.sha256_hash})
            continue
        current = HashService.hash_bytes(data)
        results.append({"file": item.original_filename, "status": "INTACT" if current == item.sha256_hash else "TAMPERED",
                        "stored_hash": item.sha256_hash, "current_hash": current})
    intact = all(r["status"] == "INTACT" for r in results)
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="INTEGRITY_CHECKED", actor=officer.username, actor_id=officer.id,
                    details={"files": len(results), "all_intact": intact}))
    db.commit()
    return {"case_number": report.case_number, "all_intact": intact, "evidence_count": len(results), "results": results}
