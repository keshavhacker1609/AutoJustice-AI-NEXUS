"""Citizen accounts: sign in by code, confirm identity, follow and add to complaints."""
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from config import FIR_PATH, settings
from database import get_db
from models.db_models import AuditLog, CaseMessage, CaseNote, Citizen, EvidenceFile, Report
from models.schemas import _utc_iso
from routers.auth import _create_access_token, _decode_token, security, verified_contact
from services import identity, pipeline, site, storage
from services.hash_service import HashService
from services.upload_check import kind_of, problem_with

router = APIRouter()

CONSENT_VERSION = "2026-12"
SESSION_HOURS = 12
MAX_EVIDENCE = 30


def issue_token(citizen: Citizen) -> str:
    return _create_access_token({"citizen": citizen.id, "v": citizen.token_version or 0}, timedelta(hours=SESSION_HOURS))


def get_or_create(db: Session, email: str) -> Citizen:
    citizen = db.query(Citizen).filter(Citizen.email == email).first()
    if not citizen:
        citizen = Citizen(id=str(uuid.uuid4()), email=email, token_version=0, identity_status="NONE")
        db.add(citizen)
        db.flush()
        # Complaints filed with this address before accounts existed belong to the same person.
        db.query(Report).filter(func.lower(Report.complainant_email) == email, Report.citizen_id.is_(None)).update(
            {"citizen_id": citizen.id}, synchronize_session=False)
    citizen.email_verified_at = citizen.email_verified_at or datetime.utcnow()
    return citizen


def require_citizen(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security), db: Session = Depends(get_db)) -> Citizen:
    payload = _decode_token(credentials.credentials) if credentials else None
    citizen = db.get(Citizen, payload["citizen"]) if payload and payload.get("citizen") else None
    if not citizen or payload.get("v") != (citizen.token_version or 0):
        raise HTTPException(401, "Please sign in again.")
    return citizen


def _own_report(report_id: str, citizen: Citizen, db: Session) -> Report:
    report = db.get(Report, report_id)
    if not report or report.citizen_id != citizen.id:
        raise HTTPException(404, "Complaint not found.")
    return report


def _log(db: Session, action: str, citizen: Citizen, report_id: str = None, **details) -> None:
    db.add(AuditLog(id=str(uuid.uuid4()), action=action, actor="CITIZEN", actor_id=citizen.id, report_id=report_id, details=details or None))


# --- Session and profile -----------------------------------------------------

class SessionRequest(BaseModel):
    email_token: str


class ProfileUpdate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    address: Optional[str] = Field(None, max_length=1000)


class PhoneRequest(BaseModel):
    phone_token: str


class MessageRequest(BaseModel):
    body: str = Field(..., min_length=2, max_length=3000)


@router.post("/session")
def sign_in(body: SessionRequest, db: Session = Depends(get_db)):
    """Exchange a verified email code for a session."""
    email = verified_contact(body.email_token, "email")
    if not email:
        raise HTTPException(401, "This code has expired. Please request a new one.")
    citizen = get_or_create(db, email)
    _log(db, "CITIZEN_SIGNED_IN", citizen)
    db.commit()
    return {"token": issue_token(citizen)}


@router.post("/sign-out-everywhere")
def sign_out_everywhere(citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    citizen.token_version = (citizen.token_version or 0) + 1
    db.commit()
    return {"success": True}


@router.get("/me")
def me(citizen: Citizen = Depends(require_citizen)):
    return {
        "email": citizen.email, "phone": citizen.phone, "phone_verified": bool(citizen.phone_verified_at), "phone_required": settings.phone_required,
        "sms_available": settings.sms_enabled or settings.debug, "full_name": citizen.full_name, "address": citizen.address,
        "identity": {"status": citizen.identity_status, "type": identity.DOCUMENTS.get(citizen.identity_type, (citizen.identity_type,))[0], "last4": citizen.identity_last4,
                     "note": citizen.identity_note if citizen.identity_status == "REJECTED" else None},
        "outstanding": identity.outstanding(citizen),
        "documents": [{"value": d, "label": identity.DOCUMENTS[d][0]} for d in site.get("identity_documents")],
    }


@router.put("/me")
def update_me(body: ProfileUpdate, citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    if citizen.identity_status in ("PENDING", "VERIFIED") and body.full_name.strip() != citizen.full_name:
        raise HTTPException(409, "Your name was checked against your document and cannot be changed here. Please contact the police station.")
    citizen.full_name, citizen.address = body.full_name.strip(), (body.address or "").strip() or None
    db.commit()
    return {"success": True}


@router.post("/phone")
def confirm_phone(body: PhoneRequest, citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    phone = verified_contact(body.phone_token, "sms")
    if not phone:
        raise HTTPException(400, "This code has expired. Please request a new one.")
    citizen.phone, citizen.phone_verified_at = phone, datetime.utcnow()
    db.query(Report).filter(Report.citizen_id == citizen.id, Report.registered_at.is_(None)).update({"complainant_phone": phone}, synchronize_session=False)
    _log(db, "PHONE_CONFIRMED", citizen)
    db.flush()
    identity.register_complaints(db, citizen, "SYSTEM")
    db.commit()
    return {"success": True}


@router.post("/identity")
async def submit_identity(
    kind: str = Form(...), number: str = Form(..., max_length=40), full_name: str = Form(..., min_length=2, max_length=255), consent: bool = Form(...),
    document: UploadFile = File(...), citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db),
):
    """Send an identity document for an officer to check."""
    if citizen.identity_status in ("PENDING", "VERIFIED"):
        raise HTTPException(409, "Your document has already been received.")
    if not consent:
        raise HTTPException(400, "We need your consent to check your document.")
    if kind not in site.get("identity_documents"):
        raise HTTPException(400, "This document is not accepted.")
    try:
        cleaned = identity.clean_number(kind, number)
    except ValueError as problem:
        raise HTTPException(400, str(problem))
    content = await document.read(10 * 1024 * 1024 + 1)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "The file is larger than 10 MB.")
    problem = problem_with(document.filename or "", content)
    if problem or kind_of(document.filename) not in ("image", "pdf"):
        raise HTTPException(400, f"Please send a photo or PDF of the document{': ' + problem if problem else ''}.")

    name = f"id-{uuid.uuid4()}{Path(document.filename).suffix.lower()}"
    storage.save(name, content)
    with storage.as_file(name) as path:
        text, _ = pipeline.ocr.extract_text(path, every_word=True)
    number_seen, name_seen = identity.compare_document(text, cleaned, full_name)
    mark = identity.fingerprint(kind, cleaned)
    others = db.query(Citizen).filter(Citizen.identity_fingerprint == mark, Citizen.id != citizen.id, Citizen.identity_status.in_(("PENDING", "VERIFIED"))).count()

    citizen.full_name = full_name.strip()
    citizen.identity_status, citizen.identity_type, citizen.identity_last4 = "PENDING", kind, cleaned[-4:]
    citizen.identity_name, citizen.identity_fingerprint, citizen.identity_file = full_name.strip(), mark, name
    citizen.identity_checks = {"number_on_document": number_seen, "name_on_document": name_seen, "used_by_others": others}
    citizen.identity_submitted_at, citizen.identity_note = datetime.utcnow(), None
    citizen.consent_version, citizen.consent_at = CONSENT_VERSION, datetime.utcnow()
    _log(db, "IDENTITY_SUBMITTED", citizen, document=kind)
    db.commit()
    return {"status": "PENDING"}


# --- Complaints --------------------------------------------------------------

def _summary(report: Report, unread: int = 0) -> dict:
    return {"id": report.id, "case_number": report.case_number, "created_at": _utc_iso(report.created_at), "status": report.status,
            "registered": report.registered_at is not None, "type": report.reported_type, "unread": unread, "opening": report.incident_description[:140]}


@router.get("/complaints")
def my_complaints(citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    unread = dict(db.query(CaseMessage.report_id, func.count(CaseMessage.id)).join(Report, Report.id == CaseMessage.report_id).filter(
        Report.citizen_id == citizen.id, CaseMessage.from_citizen.is_(False), CaseMessage.read_at.is_(None)).group_by(CaseMessage.report_id).all())
    reports = db.query(Report).filter(Report.citizen_id == citizen.id).order_by(Report.created_at.desc()).all()
    return [_summary(r, unread.get(r.id, 0)) for r in reports]


@router.get("/complaints/{report_id}")
def my_complaint(report_id: str, citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    report = _own_report(report_id, citizen, db)
    now = datetime.utcnow()
    for message in report.messages:
        if not message.from_citizen and message.read_at is None:
            message.read_at = now
    notes = db.query(CaseNote).filter(CaseNote.report_id == report.id, CaseNote.is_internal.is_(False)).order_by(CaseNote.created_at).all()
    correspondence = [{"from_citizen": m.from_citizen, "body": m.body, "created_at": _utc_iso(m.created_at)} for m in report.messages]
    correspondence += [{"from_citizen": False, "body": n.note_text, "created_at": _utc_iso(n.created_at)} for n in notes]
    db.commit()
    return {**_summary(report), "description": report.incident_description, "incident_date": report.incident_date, "location": report.incident_location,
            "station": report.forwarded_to_station or settings.station_name, "officer_assigned": bool(report.assigned_officer_id),
            "closure_reason": report.closure_reason, "registered_at": _utc_iso(report.registered_at) if report.registered_at else None,
            "content_hash": report.content_hash, "messages": sorted(correspondence, key=lambda m: m["created_at"]),
            "files": [{"name": f.original_filename, "size": f.file_size_bytes, "sha256": f.sha256_hash, "added": _utc_iso(f.uploaded_at)} for f in report.evidence_files],
            "can_add": report.status not in ("CLOSED", "ARCHIVED")}


@router.post("/complaints/{report_id}/messages")
def send_message(report_id: str, body: MessageRequest, citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    report = _own_report(report_id, citizen, db)
    if report.status in ("CLOSED", "ARCHIVED"):
        raise HTTPException(409, "This case is closed. Please contact the police station.")
    recent = db.query(CaseMessage).filter(CaseMessage.report_id == report.id, CaseMessage.from_citizen.is_(True), CaseMessage.created_at > datetime.utcnow() - timedelta(hours=1)).count()
    if recent >= 10:
        raise HTTPException(429, "You have sent several messages. Please wait a while before sending more.")
    db.add(CaseMessage(id=str(uuid.uuid4()), report_id=report.id, from_citizen=True, body=body.body.strip()))
    _log(db, "CITIZEN_MESSAGE", citizen, report.id)
    db.commit()
    return {"success": True}


@router.post("/complaints/{report_id}/evidence")
async def add_evidence(report_id: str, background_tasks: BackgroundTasks, files: List[UploadFile] = File(...),
                       citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    """Add files to an open complaint."""
    report = _own_report(report_id, citizen, db)
    if report.status in ("CLOSED", "ARCHIVED", "PROCESSING"):
        raise HTTPException(409, "Files cannot be added to this complaint right now.")
    if len(files) > settings.max_files_per_report or len(report.evidence_files) + len(files) > MAX_EVIDENCE:
        raise HTTPException(400, "Too many files. Please give further evidence to the officer directly.")
    limit, accepted, rejected = settings.max_upload_size_mb * 1024 * 1024, [], []
    for upload in files:
        content = await upload.read(limit + 1)
        problem = "file is too large" if len(content) > limit else problem_with(upload.filename or "", content)
        if problem:
            rejected.append(f"{upload.filename}: {problem}")
            continue
        stored = f"{uuid.uuid4()}{Path(upload.filename).suffix.lower()}"
        storage.save(stored, content, db)
        item = EvidenceFile(id=str(uuid.uuid4()), report_id=report.id, original_filename=Path(upload.filename).name[:255], stored_filename=stored,
                            file_type=kind_of(upload.filename), file_size_bytes=len(content), mime_type=(upload.content_type or "")[:100], sha256_hash=HashService.hash_bytes(content))
        db.add(item)
        accepted.append(item.id)
    if accepted:
        _log(db, "EVIDENCE_ADDED", citizen, report.id, files=len(accepted))
    db.commit()
    if accepted:
        background_tasks.add_task(pipeline.process_added_evidence, report.id, accepted)
    return {"accepted": len(accepted), "rejected": rejected}


@router.get("/complaints/{report_id}/acknowledgement")
def acknowledgement(report_id: str, citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    report = _own_report(report_id, citizen, db)
    path = pipeline.generator.generate_acknowledgement(pipeline.report_data(report), FIR_PATH / f"ACK_{report.case_number}.pdf")
    return FileResponse(path, media_type="application/pdf", filename=f"Acknowledgement_{report.case_number}.pdf")


@router.get("/export")
def export_my_data(citizen: Citizen = Depends(require_citizen), db: Session = Depends(get_db)):
    """Everything held about the person, in a machine-readable form."""
    reports = db.query(Report).filter(Report.citizen_id == citizen.id).all()
    return {
        "account": {"email": citizen.email, "phone": citizen.phone, "name": citizen.full_name, "address": citizen.address, "created_at": _utc_iso(citizen.created_at),
                    "identity": {"status": citizen.identity_status, "document": citizen.identity_type, "last_four": citizen.identity_last4},
                    "consent": {"version": citizen.consent_version, "given_at": _utc_iso(citizen.consent_at) if citizen.consent_at else None}},
        "complaints": [{**_summary(r), "description": r.incident_description, "incident_date": r.incident_date, "location": r.incident_location,
                        "files": [{"name": f.original_filename, "sha256": f.sha256_hash} for f in r.evidence_files],
                        "messages": [{"from_you": m.from_citizen, "body": m.body, "at": _utc_iso(m.created_at)} for m in r.messages]} for r in reports],
    }
