"""Administration: identity checks, station settings, audit verification, repeated leads."""
import uuid
from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import AuditLog, Citizen, OfficerUser, Report
from models.schemas import _utc_iso
from routers.auth import require_admin, require_editor, require_officer
from services import audit, identity, leads, site, storage
from services.followup_email_service import followup_service
from services.jurisdiction_service import STATE_DATA

router = APIRouter()


class Decision(BaseModel):
    approve: bool
    note: str = Field("", max_length=500)


def _pending(citizen_id: str, db: Session) -> Citizen:
    citizen = db.get(Citizen, citizen_id)
    if not citizen or citizen.identity_status != "PENDING":
        raise HTTPException(404, "This identity check is no longer waiting.")
    return citizen


@router.get("/identity")
def identity_queue(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    rows = db.query(Citizen).filter(Citizen.identity_status == "PENDING").order_by(Citizen.identity_submitted_at).all()
    return [{"id": c.id, "name": c.identity_name, "email": c.email, "phone": c.phone if c.phone_verified_at else None,
             "document": identity.DOCUMENTS.get(c.identity_type, (c.identity_type,))[0], "last4": c.identity_last4, "checks": c.identity_checks or {},
             "submitted_at": _utc_iso(c.identity_submitted_at), "is_pdf": (c.identity_file or "").endswith(".pdf"),
             "complaints": [{"id": r.id, "case_number": r.case_number, "risk_level": r.risk_level} for r in c.reports if r.registered_at is None]} for c in rows]


@router.get("/identity/{citizen_id}/document")
def identity_document(citizen_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_editor)):
    citizen = _pending(citizen_id, db)
    data = storage.load(citizen.identity_file) if citizen.identity_file else None
    if data is None:
        raise HTTPException(404, "The document is not available. Ask the person to send it again.")
    db.add(AuditLog(id=str(uuid.uuid4()), action="IDENTITY_DOCUMENT_VIEWED", actor=officer.username, actor_id=officer.id, details={"citizen": citizen.id}))
    db.commit()
    kind = "application/pdf" if citizen.identity_file.endswith(".pdf") else "image/" + citizen.identity_file.rsplit(".", 1)[-1].replace("jpg", "jpeg")
    return Response(data, media_type=kind, headers={"Cache-Control": "no-store", "Content-Security-Policy": "sandbox"})


@router.post("/identity/{citizen_id}/decision")
def decide_identity(citizen_id: str, body: Decision, background_tasks: BackgroundTasks, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_editor)):
    """Confirm or refuse. The document image is deleted either way."""
    citizen = _pending(citizen_id, db)
    note = body.note.strip()
    if not body.approve and len(note) < 5:
        raise HTTPException(400, "Say what is wrong, so the person can correct it.")
    if body.approve and (citizen.identity_checks or {}).get("used_by_others") and len(note) < 5:
        raise HTTPException(400, "This document is also used on another account. Record why you are confirming it.")
    file, citizen.identity_file = citizen.identity_file, None
    citizen.identity_status = "VERIFIED" if body.approve else "REJECTED"
    citizen.identity_decided_at, citizen.identity_decided_by, citizen.identity_note = datetime.utcnow(), officer.full_name, note or None
    db.add(AuditLog(id=str(uuid.uuid4()), action="IDENTITY_CONFIRMED" if body.approve else "IDENTITY_REFUSED", actor=officer.username, actor_id=officer.id,
                    details={"citizen": citizen.id, "document": citizen.identity_type, "note": note or None}))
    db.flush()
    registered = identity.register_complaints(db, citizen, officer.username, officer.id) if body.approve else []
    db.commit()
    if file:
        storage.delete(file)
    background_tasks.add_task(followup_service.send_identity_result, citizen.email, citizen.full_name or "", body.approve, note, [r.case_number for r in registered])
    return {"registered": len(registered), "outstanding": identity.outstanding(citizen)}


@router.post("/cases/{report_id}/confirm-in-person")
def confirm_in_person(report_id: str, body: Decision, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_editor)):
    """The officer has met the complainant and seen their document."""
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "Case not found.")
    if report.registered_at:
        raise HTTPException(409, "This complaint is already registered.")
    if len(body.note.strip()) < 5:
        raise HTTPException(400, "Record which document you saw.")
    file = None
    if report.citizen:
        file, report.citizen.identity_file = report.citizen.identity_file, None
        report.citizen.identity_status, report.citizen.identity_type = "VERIFIED", "in_person"
        report.citizen.identity_decided_at, report.citizen.identity_decided_by, report.citizen.identity_note = datetime.utcnow(), officer.full_name, body.note.strip()
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="IDENTITY_CONFIRMED_IN_PERSON", actor=officer.username, actor_id=officer.id, details={"note": body.note.strip()}))
    identity.register(db, report, officer.username, officer.id)
    db.flush()
    if report.citizen:
        identity.register_complaints(db, report.citizen, officer.username, officer.id)
    db.commit()
    if file:
        storage.delete(file)
    return {"success": True}


@router.get("/settings")
def read_settings(admin: OfficerUser = Depends(require_admin)):
    return {"fields": site.describe(), "states": sorted(STATE_DATA), "documents": [{"value": k, "label": v[0]} for k, v in identity.DOCUMENTS.items()]}


@router.put("/settings")
def write_settings(changes: Dict[str, Any], db: Session = Depends(get_db), admin: OfficerUser = Depends(require_admin)):
    before = {k: site.get(k) for k in changes if k in site.FIELDS}
    try:
        changed = site.update(db, changes, admin.username)
    except ValueError as problem:
        raise HTTPException(400, str(problem))
    if changed:
        db.add(AuditLog(id=str(uuid.uuid4()), action="SETTINGS_CHANGED", actor=admin.username, actor_id=admin.id,
                        details={k: "changed" if k == "provisions" else {"from": before[k], "to": v} for k, v in changed.items()}))
        db.commit()
        site.load(db)
    return {"changed": sorted(changed)}


@router.post("/audit/verify")
def verify_audit(admin: OfficerUser = Depends(require_admin)):
    return audit.verify()


@router.get("/repeated-leads")
def repeated_leads(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    return [{**row, "latest": _utc_iso(row["latest"])} for row in leads.repeated(db)]
