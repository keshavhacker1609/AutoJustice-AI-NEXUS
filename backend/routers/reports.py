"""Complaint submission, public tracking, and officer access to reports and evidence."""
import logging
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from config import FIR_PATH, UPLOAD_PATH, settings
from database import get_db
from middleware.rate_limiter import client_ip
from models.db_models import AuditLog, CaseNote, EvidenceFile, OfficerUser, Report
from models.schemas import PublicCaseStatus, ReportListItem, ReportResponse, SubmissionReceipt, _utc_iso
from routers.auth import case_token, read_case_token, require_editor, require_officer, verified_contact
from services import pipeline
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
        is_priority=bool(r.is_priority), has_report=bool(r.fir_path))


# --- Submission --------------------------------------------------------------

@router.post("/submit", response_model=SubmissionReceipt)
async def submit_report(
    request: Request,
    background_tasks: BackgroundTasks,
    complainant_name: str = Form(..., min_length=2, max_length=255),
    incident_description: str = Form(...),
    otp_session_token: str = Form(...),
    phone_otp_token: Optional[str] = Form(None),
    digilocker_session_token: Optional[str] = Form(None),
    complainant_phone: Optional[str] = Form(None, max_length=20),
    complainant_address: Optional[str] = Form(None, max_length=1000),
    incident_type: Optional[str] = Form(None, max_length=20),
    incident_date: Optional[str] = Form(None, max_length=50),
    incident_location: Optional[str] = Form(None, max_length=500),
    evidence_files: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    """Accept a complaint and return a receipt at once; analysis continues in the background."""
    # The contact details stored are the ones that were verified, not whatever the form says.
    email = verified_contact(otp_session_token, "email")
    if not email:
        raise HTTPException(401, "Your email verification has expired. Please verify your email again.")
    phone = verified_contact(phone_otp_token, "sms") or (complainant_phone or "").strip() or None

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
    db.add(report)
    db.flush()

    written = []
    try:
        for upload, content in accepted:
            stored = f"{uuid.uuid4()}{Path(upload.filename).suffix.lower()}"
            (UPLOAD_PATH / stored).write_bytes(content)
            written.append(UPLOAD_PATH / stored)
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
        for path in written:
            path.unlink(missing_ok=True)
        raise
    db.refresh(report)

    if identity:
        from routers.digilocker import service as digilocker
        digilocker.mark_session_used(digilocker_session_token, db)
    background_tasks.add_task(pipeline.process_report, report.id, frequency_note if frequent else "")
    return SubmissionReceipt(
        id=report.id, case_number=report.case_number, created_at=report.created_at, status=report.status, content_hash=report.content_hash,
        files_accepted=[Path(u.filename).name for u, _ in accepted], files_rejected=rejected, access_token=case_token(report.id))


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
        case_number=report.case_number, created_at=report.created_at, updated_at=report.updated_at, status=report.status,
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
    needs_review: bool = False, edited_evidence: bool = False, mine: bool = False, has_report: bool = False,
    db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer),
):
    """Case list, newest first with priority cases on top. Total count is in X-Total-Count."""
    query = db.query(Report).options(selectinload(Report.evidence_files))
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
    return ReportResponse.model_validate(report)


@router.get("/{report_id}/evidence/{evidence_id}")
def get_evidence(report_id: str, evidence_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Original evidence file, exactly as received."""
    item = db.query(EvidenceFile).filter(EvidenceFile.id == evidence_id, EvidenceFile.report_id == report_id).first()
    path = UPLOAD_PATH / item.stored_filename if item else None
    if not path or not path.exists():
        raise HTTPException(404, "Evidence file not found.")
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report_id, action="EVIDENCE_OPENED", actor=officer.username, actor_id=officer.id,
                    details={"file": item.original_filename}))
    db.commit()
    return FileResponse(path, filename=item.original_filename, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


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
    if report.status in ("PENDING", "TRIAGED"):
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
        path = UPLOAD_PATH / item.stored_filename
        if not path.exists():
            results.append({"file": item.original_filename, "status": "FILE_MISSING", "stored_hash": item.sha256_hash})
            continue
        current = HashService.hash_file(path)
        results.append({"file": item.original_filename, "status": "INTACT" if current == item.sha256_hash else "TAMPERED",
                        "stored_hash": item.sha256_hash, "current_hash": current})
    intact = all(r["status"] == "INTACT" for r in results)
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="INTEGRITY_CHECKED", actor=officer.username, actor_id=officer.id,
                    details={"files": len(results), "all_intact": intact}))
    db.commit()
    return {"case_number": report.case_number, "all_intact": intact, "evidence_count": len(results), "results": results}
