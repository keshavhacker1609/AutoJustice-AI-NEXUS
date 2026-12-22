"""Officer actions on cases: assignment, status, notes, findings, transfer and export. All are audited."""
import uuid
import csv
import io
import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import Report, OfficerUser, AuditLog, CaseNote
from models.schemas import (
    CaseAssignRequest, CaseStatusUpdateRequest, CaseNoteCreate,
    CaseNoteResponse,
)
from config import settings
from routers.auth import require_editor, require_officer
from routers.reports import get_report_or_404 as _get_report_or_404
from services.reporter_trust_service import ReporterTrustService
from services.followup_email_service import followup_service

logger = logging.getLogger(__name__)
router = APIRouter()
_trust = ReporterTrustService()


def _csv_safe(value) -> str:
    """Stop spreadsheet programs treating complainant text as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


# ─── Case Assignment ──────────────────────────────────────────────────────────

@router.post("/{report_id}/assign")
def assign_case(
    report_id: str,
    payload: CaseAssignRequest,
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_editor),
):
    """Assign a case to an officer."""
    report = _get_report_or_404(report_id, db)

    target_officer = db.query(OfficerUser).filter(
        OfficerUser.id == payload.officer_id,
        OfficerUser.is_active == True,
    ).first()
    if not target_officer:
        raise HTTPException(404, "Target officer not found or inactive.")

    prev_officer = report.assigned_officer
    report.assigned_officer = target_officer.full_name
    report.assigned_officer_id = target_officer.id

    if payload.notes:
        note = CaseNote(
            id=str(uuid.uuid4()),
            report_id=report.id,
            officer_id=officer.id,
            note_text=f"Case assigned to {target_officer.full_name}. {payload.notes}",
            is_internal=True,
        )
        db.add(note)

    db.add(AuditLog(
        id=str(uuid.uuid4()),
        report_id=report.id,
        action="CASE_ASSIGNED",
        actor=officer.username,
        actor_id=officer.id,
        details={
            "assigned_to": target_officer.full_name,
            "assigned_to_id": target_officer.id,
            "previous_officer": prev_officer,
        },
    ))
    db.commit()
    return {"success": True, "assigned_to": target_officer.full_name}


# ─── Status Updates ───────────────────────────────────────────────────────────

@router.patch("/{report_id}/status")
def update_status(
    report_id: str,
    payload: CaseStatusUpdateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_editor),
):
    """Change the status of a case and tell the complainant."""
    report = _get_report_or_404(report_id, db)
    if report.is_forwarded:
        raise HTTPException(409, f"This case was transferred to {report.forwarded_to_station}.")
    if report.status == "PROCESSING":
        raise HTTPException(409, "This complaint is still being processed. Try again in a minute.")
    reason = (payload.reason or "").strip()
    if payload.status == "CLOSED" and len(reason) < 5:
        raise HTTPException(400, "Give a reason for closing the case. The complainant will see it.")
    if payload.status == report.status:
        return {"success": True, "status": report.status}

    previous, report.status = report.status, payload.status
    if payload.status == "CLOSED":
        report.closed_at, report.closure_reason = datetime.utcnow(), reason
    else:
        report.closed_at = report.closure_reason = None
    if reason:
        db.add(CaseNote(id=str(uuid.uuid4()), report_id=report.id, officer_id=officer.id, is_internal=True,
                        note_text=f"Status changed to {payload.status.replace('_', ' ').lower()}: {reason}"))
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="STATUS_UPDATED", actor=officer.username, actor_id=officer.id,
                    details={"from": previous, "to": payload.status, "reason": reason or None}))
    db.commit()

    if report.complainant_email:
        if payload.status == "CLOSED":
            background_tasks.add_task(followup_service.send_closure_update, report.complainant_email, report.complainant_name, report.case_number, reason)
        elif payload.status == "UNDER_INVESTIGATION":
            background_tasks.add_task(followup_service.send_status_update, report.complainant_email, report.complainant_name, report.case_number,
                                      payload.status, report.assigned_officer)
    return {"success": True, "status": report.status}


@router.post("/{report_id}/priority")
def toggle_priority(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_editor)):
    """Pin or unpin a case at the top of every list."""
    report = _get_report_or_404(report_id, db)
    report.is_priority = not report.is_priority
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="PRIORITY_SET" if report.is_priority else "PRIORITY_REMOVED",
                    actor=officer.username, actor_id=officer.id))
    db.commit()
    return {"success": True, "is_priority": report.is_priority}


# ─── Case Notes ───────────────────────────────────────────────────────────────

@router.post("/{report_id}/notes", response_model=CaseNoteResponse)
def add_note(
    report_id: str,
    payload: CaseNoteCreate,
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_editor),
):
    """Add an internal or public note to a case."""
    report = _get_report_or_404(report_id, db)

    note = CaseNote(
        id=str(uuid.uuid4()),
        report_id=report.id,
        officer_id=officer.id,
        note_text=payload.note_text.strip(),
        is_internal=payload.is_internal,
    )
    db.add(note)
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        report_id=report.id,
        action="NOTE_ADDED",
        actor=officer.username,
        actor_id=officer.id,
        details={"internal": payload.is_internal, "length": len(payload.note_text)},
    ))
    db.commit()
    db.refresh(note)

    return CaseNoteResponse(
        id=note.id,
        report_id=note.report_id,
        officer_id=note.officer_id,
        created_at=note.created_at,
        note_text=note.note_text,
        is_internal=note.is_internal,
        officer_name=officer.full_name,
    )


@router.get("/{report_id}/notes", response_model=List[CaseNoteResponse])
def get_notes(
    report_id: str,
    include_internal: bool = True,
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """All notes on a case, oldest first."""
    _get_report_or_404(report_id, db)

    query = db.query(CaseNote).filter(CaseNote.report_id == report_id)
    if not include_internal:
        query = query.filter(CaseNote.is_internal == False)

    notes = query.order_by(CaseNote.created_at.asc()).all()

    result = []
    for n in notes:
        officer_name = None
        if n.officer:
            officer_name = n.officer.full_name
        result.append(CaseNoteResponse(
            id=n.id,
            report_id=n.report_id,
            officer_id=n.officer_id,
            created_at=n.created_at,
            note_text=n.note_text,
            is_internal=n.is_internal,
            officer_name=officer_name,
        ))
    return result


# ─── CSV Export ───────────────────────────────────────────────────────────────

@router.get("/export/csv")
def export_cases_csv(
    risk_level: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(default=1000, le=5000),
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """
    Export cases to CSV for reporting/analysis.
    PII fields (phone, email) are included — handle with care (DPDP Act).
    """
    query = db.query(Report)

    if risk_level:
        query = query.filter(Report.risk_level == risk_level.upper())
    if status:
        query = query.filter(Report.status == status.upper())
    if date_from:
        try:
            query = query.filter(Report.created_at >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Report.created_at <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    reports = query.order_by(Report.created_at.desc()).limit(limit).all()

    # Build CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Case Number", "Date", "Status", "Risk Level", "Risk Score",
        "Category", "Type", "Detail Score",
        "Detail Assessment", "Evidence Editing Score", "Officer Finding",
        "Assigned Officer", "Report Prepared", "Evidence Files",
        "Complainant Name", "Phone", "Email",
    ])

    for r in reports:
        writer.writerow([_csv_safe(v) for v in (
            r.case_number,
            r.created_at.strftime("%Y-%m-%d %H:%M UTC"),
            r.status,
            r.risk_level or "",
            f"{r.risk_score:.2f}" if r.risk_score else "",
            r.crime_category or "",
            r.crime_subcategory or "",
            f"{r.authenticity_score:.2f}" if r.authenticity_score else "",
            r.fake_recommendation or "",
            f"{r.forensics_tamper_score:.2f}" if r.forensics_tamper_score else "",
            r.officer_finding or "",
            r.assigned_officer or "",
            "Yes" if r.fir_path else "No",
            len(r.evidence_files),
            r.complainant_name,
            r.complainant_phone or "",
            r.complainant_email or "",
        )])

    output.seek(0)
    filename = f"autojustice_cases_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.csv"
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        action="CASES_EXPORTED_CSV",
        actor=officer.username,
        actor_id=officer.id,
        details={"rows": len(reports), "filters": {"risk_level": risk_level, "status": status}},
    ))
    db.commit()

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ─── Officer Finding ──────────────────────────────────────────────────────────

def _set_finding(report: Report, genuine: bool, reason: str, officer: OfficerUser, db: Session) -> None:
    previous = {"GENUINE": True, "FALSE": False}.get(report.officer_finding)
    _trust.record_officer_decision(db, report.reporter_profile, genuine, previous)
    report.officer_finding = "GENUINE" if genuine else "FALSE"
    report.is_flagged_fake = not genuine
    report.fake_recommendation = "GENUINE" if genuine else "REJECT"
    db.add(CaseNote(id=str(uuid.uuid4()), report_id=report.id, officer_id=officer.id, is_internal=True,
                    note_text=f"Marked {'genuine' if genuine else 'false'}: {reason}"))
    db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="MARKED_GENUINE" if genuine else "MARKED_FALSE",
                    actor=officer.username, actor_id=officer.id, details={"reason": reason}))


@router.post("/{report_id}/flag-fake")
def flag_as_fake(report_id: str, reason: str = Query(..., min_length=5, max_length=1000), db: Session = Depends(get_db),
                 officer: OfficerUser = Depends(require_editor)):
    """Officer finding that a complaint is false. Closes the case; a reason is required."""
    report = _get_report_or_404(report_id, db)
    _set_finding(report, False, reason, officer, db)
    report.status, report.closed_at, report.closure_reason = "CLOSED", datetime.utcnow(), reason
    db.commit()
    return {"success": True}


@router.post("/{report_id}/unflag-fake")
def mark_genuine(report_id: str, reason: str = Query(default="Verified by officer", max_length=1000), db: Session = Depends(get_db),
                 officer: OfficerUser = Depends(require_editor)):
    """Officer finding that a complaint is genuine. Restores suggested provisions and reopens a case closed as false."""
    from services.ai_triage_service import AITriageService
    report = _get_report_or_404(report_id, db)
    was_false = report.officer_finding == "FALSE"
    _set_finding(report, True, reason, officer, db)
    if not report.bns_sections:
        report.bns_sections = AITriageService().analyze(report.incident_description).bns_sections
    if was_false and report.status == "CLOSED":
        report.status, report.closed_at, report.closure_reason = "TRIAGED", None, None
    db.commit()
    return {"success": True}


# ─── Jurisdiction / Inter-State Forwarding (Phase 2) ─────────────────────────

@router.get("/{report_id}/jurisdiction")
def check_jurisdiction(
    report_id: str,
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """Return the detected jurisdiction and forwarding recommendation for a case."""
    from services.jurisdiction_service import STATE_CYBER_CELL, jurisdiction_service
    report = _get_report_or_404(report_id, db)

    # Re-detect fresh (in case report predates jurisdiction feature)
    jur = jurisdiction_service.detect(
        incident_location=report.incident_location,
        incident_description=report.incident_description,
        complainant_address=report.complainant_address,
    )
    return {
        "case_number": report.case_number,
        "states": sorted(STATE_CYBER_CELL),
        "host_station": settings.station_name,
        "host_state": settings.station_state,
        "detected_state": jur.detected_state,
        "detected_district": jur.detected_district,
        "jurisdiction_name": jur.jurisdiction_name,
        "confidence": jur.confidence,
        "requires_forwarding": jur.requires_forwarding,
        "reason": jur.reason,
        "matched_keywords": jur.matched_keywords,
        "already_forwarded": bool(report.is_forwarded),
        "forwarded_to_station": report.forwarded_to_station,
        "forwarded_to_state": report.forwarded_to_state,
    }


@router.post("/{report_id}/forward")
def forward_case(
    report_id: str,
    target_station: Optional[str] = Query(default=None),
    target_state: Optional[str] = Query(default=None),
    reason: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    background_tasks: BackgroundTasks = None,
    officer: OfficerUser = Depends(require_editor),
):
    """
    Forward a case to another state's cyber cell. If target_station/state are
    not provided, uses the auto-detected jurisdiction.
    """
    from services.jurisdiction_service import jurisdiction_service, STATE_CYBER_CELL
    report = _get_report_or_404(report_id, db)

    if report.is_forwarded:
        raise HTTPException(409, f"Case already forwarded to {report.forwarded_to_station}.")

    # Determine target
    if not target_state:
        jur = jurisdiction_service.detect(
            incident_location=report.incident_location,
            incident_description=report.incident_description,
            complainant_address=report.complainant_address,
        )
        if not jur.requires_forwarding:
            raise HTTPException(
                400,
                f"Auto-detection found no jurisdiction outside {settings.station_state}. "
                "Specify target_state explicitly to override."
            )
        target_state = jur.detected_state
        target_station = target_station or jur.jurisdiction_name

    if target_state not in STATE_CYBER_CELL:
        raise HTTPException(400, "Unknown state or union territory.")
    target_station = target_station or STATE_CYBER_CELL.get(target_state, f"{target_state} Cyber Cell")

    # Update report
    report.is_forwarded = True
    report.forwarded_to_station = target_station
    report.forwarded_to_state = target_state
    report.forwarded_at = datetime.utcnow()
    report.forwarded_by = officer.full_name or officer.username
    report.forwarding_reason = reason or "Inter-state jurisdiction transfer."
    report.status = "ARCHIVED"  # Local copy archived after forwarding

    db.add(CaseNote(
        id=str(uuid.uuid4()),
        report_id=report.id,
        officer_id=officer.id,
        note_text=(
            f"Case forwarded to {target_station} ({target_state}). "
            f"Reason: {report.forwarding_reason}"
        ),
        is_internal=True,
    ))
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        report_id=report.id,
        action="CASE_FORWARDED",
        actor=officer.username,
        actor_id=officer.id,
        details={
            "target_station": target_station,
            "target_state": target_state,
            "reason": report.forwarding_reason,
            "host_state": settings.station_state,
        },
    ))
    db.commit()

    if report.complainant_email:
        background_tasks.add_task(followup_service.send_status_update, report.complainant_email, report.complainant_name, report.case_number,
                                  "ARCHIVED", None, f"Your case has been transferred to {target_station}.")

    return {
        "success": True,
        "case_number": report.case_number,
        "forwarded_to_station": target_station,
        "forwarded_to_state": target_state,
        "forwarded_at": report.forwarded_at.isoformat(),
    }


# ─── Analytics ───────────────────────────────────────────────────────────────

@router.get("/analytics/officer-workload")
def officer_workload(
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """Cases assigned per officer for workload balancing."""
    from sqlalchemy import func as f
    workload = db.query(
        Report.assigned_officer,
        f.count(Report.id).label("count"),
    ).filter(
        Report.assigned_officer.isnot(None),
        Report.status.notin_(["CLOSED", "ARCHIVED"]),
    ).group_by(Report.assigned_officer).all()

    return [{"officer": r.assigned_officer, "open_cases": r.count} for r in workload]


@router.get("/analytics/crime-trends")
def crime_trends(
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """Crime category trends over the past N days."""
    from sqlalchemy import func
    from datetime import timedelta
    cutoff = datetime.utcnow() - timedelta(days=days)

    rows = db.query(
        Report.crime_category,
        Report.risk_level,
        func.count(Report.id).label("count"),
    ).filter(
        Report.created_at >= cutoff,
        Report.crime_category.isnot(None),
    ).group_by(Report.crime_category, Report.risk_level).all()

    trends: dict = {}
    for row in rows:
        cat = row.crime_category
        if cat not in trends:
            trends[cat] = {"category": cat, "total": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        trends[cat]["total"] += row.count
        if row.risk_level in ("HIGH", "MEDIUM", "LOW"):
            trends[cat][row.risk_level] += row.count

    return sorted(trends.values(), key=lambda x: x["total"], reverse=True)
