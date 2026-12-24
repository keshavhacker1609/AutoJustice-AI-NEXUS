"""Dashboard statistics, audit log and explanations for officers."""
from datetime import datetime, timedelta
from typing import List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import get_db
from models.db_models import AuditLog, CaseMessage, Citizen, OfficerUser, Report
from config import SECRET_KEY_IS_TEMPORARY, settings
from models.schemas import DashboardStats, RiskDistribution, _utc_iso
from routers.auth import require_officer
from routers.reports import IN_SCOPE, list_item, overdue_condition
from services import mailer, storage
from services.ocr_service import OCRService

router = APIRouter()

IST = timedelta(hours=5, minutes=30)
FINISHED = ("CLOSED", "ARCHIVED")


def _today_start_utc() -> datetime:
    """Midnight in India, as naive UTC to match stored timestamps."""
    return (datetime.utcnow() + IST).replace(hour=0, minute=0, second=0, microsecond=0) - IST


def _count(db: Session):
    return db.query(func.count(Report.id)).filter(IN_SCOPE)


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """
    Aggregated statistics for the police command dashboard.
    Called every 30 seconds for live refresh.
    """
    now = datetime.utcnow()
    today_start = _today_start_utc()

    # ── Core counts ───────────────────────────────────────────────────
    total = _count(db).scalar() or 0
    pending = _count(db).filter(Report.status == "PENDING").scalar() or 0
    processing = _count(db).filter(Report.status == "PROCESSING").scalar() or 0
    firs_gen = _count(db).filter(Report.fir_path.isnot(None)).scalar() or 0
    fake_flagged = _count(db).filter(Report.fake_recommendation.in_(("REVIEW", "REJECT")), Report.officer_finding.is_(None), Report.status.notin_(FINISHED)).scalar() or 0
    under_inv = _count(db).filter(Report.status == "UNDER_INVESTIGATION").scalar() or 0

    # ── Risk distribution ─────────────────────────────────────────────
    high_count = _count(db).filter(Report.risk_level == "HIGH", Report.status.notin_(FINISHED)).scalar() or 0
    medium_count = _count(db).filter(Report.risk_level == "MEDIUM", Report.status.notin_(FINISHED)).scalar() or 0
    low_count = _count(db).filter(Report.risk_level == "LOW", Report.status.notin_(FINISHED)).scalar() or 0

    # ── Today's HIGH risk ─────────────────────────────────────────────
    high_today = _count(db).filter(
        Report.risk_level == "HIGH",
        Report.created_at >= today_start
    ).scalar() or 0

    # ── Top crime categories ──────────────────────────────────────────
    cat_query = db.query(
        Report.crime_category,
        func.count(Report.id).label("count")
    ).filter(
        IN_SCOPE, Report.crime_category.isnot(None)
    ).group_by(Report.crime_category).order_by(func.count(Report.id).desc()).limit(8).all()

    top_categories = [
        {"category": row.crime_category, "count": row.count}
        for row in cat_query
    ]

    # ── Daily submissions (last 14 days) ──────────────────────────────
    daily_data: Dict[str, Dict[str, int]] = {}
    for i in range(13, -1, -1):
        day = (now + IST - timedelta(days=i)).strftime("%Y-%m-%d")
        daily_data[day] = {"date": day, "total": 0, "high": 0, "medium": 0, "low": 0}

    recent_all = db.query(Report.created_at, Report.risk_level).filter(
        IN_SCOPE, Report.created_at >= today_start - timedelta(days=13)
    ).all()

    for r in recent_all:
        day_key = (r.created_at + IST).strftime("%Y-%m-%d")
        if day_key in daily_data:
            daily_data[day_key]["total"] += 1
            if r.risk_level == "HIGH":
                daily_data[day_key]["high"] += 1
            elif r.risk_level == "MEDIUM":
                daily_data[day_key]["medium"] += 1
            elif r.risk_level == "LOW":
                daily_data[day_key]["low"] += 1

    # ── Average authenticity score ─────────────────────────────────────
    avg_auth_row = db.query(func.avg(Report.authenticity_score)).filter(
        Report.authenticity_score.isnot(None)
    ).scalar()
    avg_auth = round(float(avg_auth_row or 0), 3)

    # ── Average tamper score ───────────────────────────────────────────
    avg_tamper_row = db.query(func.avg(Report.forensics_tamper_score)).filter(
        Report.forensics_tamper_score.isnot(None)
    ).scalar()
    avg_tamper = round(float(avg_tamper_row or 0), 3)

    # ── Recent reports ────────────────────────────────────────────────
    urgent = db.query(Report).filter(IN_SCOPE, Report.status.notin_(FINISHED + ("UNDER_INVESTIGATION",))).order_by(
        Report.is_priority.is_(True).desc(), (Report.risk_level == "HIGH").desc(), Report.created_at.desc()).limit(10).all()
    recent_reports = [list_item(r) for r in urgent]

    return DashboardStats(
        total_reports=total,
        awaiting_identity=db.query(func.count(Report.id)).filter(Report.registered_at.is_(None), Report.status.notin_(FINISHED)).scalar() or 0,
        identity_checks=db.query(func.count(Citizen.id)).filter(Citizen.identity_status == "PENDING").scalar() or 0,
        overdue=_count(db).filter(overdue_condition()).scalar() or 0,
        unread_messages=db.query(func.count(CaseMessage.id)).filter(CaseMessage.from_citizen.is_(True), CaseMessage.read_at.is_(None)).scalar() or 0,
        pending_triage=pending + processing,
        firs_generated=firs_gen,
        fake_flagged=fake_flagged,
        under_investigation=under_inv,
        risk_distribution=RiskDistribution(
            high=high_count,
            medium=medium_count,
            low=low_count,
            pending=pending + processing,
        ),
        top_crime_categories=top_categories,
        recent_reports=recent_reports,
        daily_submissions=list(daily_data.values()),
        avg_authenticity_score=avg_auth,
        avg_tamper_score=avg_tamper,
        high_risk_today=high_today,
    )


@router.get("/audit-log")
def get_audit_log(
    limit: int = Query(default=50, le=200),
    action: str = Query(default=None),
    db: Session = Depends(get_db),
    officer: OfficerUser = Depends(require_officer),
):
    """Recent audit log entries for compliance monitoring."""
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action.upper())
    logs = query.order_by(AuditLog.timestamp.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "report_id": l.report_id,
            "timestamp": _utc_iso(l.timestamp),
            "action": l.action,
            "actor": l.actor,
            "actor_id": l.actor_id,
            "ip_address": l.ip_address,
            "details": l.details,
        }
        for l in logs
    ]


@router.get("/system-health")
def system_health(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """System health overview for the dashboard status bar."""
    now = datetime.utcnow()
    last_hour = now - timedelta(hours=1)
    last_day = now - timedelta(days=1)

    recent_submissions = db.query(func.count(Report.id)).filter(
        Report.created_at >= last_hour
    ).scalar() or 0

    recent_high_risk = db.query(func.count(Report.id)).filter(
        Report.risk_level == "HIGH",
        Report.created_at >= last_day,
    ).scalar() or 0

    pending_firs = db.query(func.count(Report.id)).filter(
        Report.risk_level.in_(["HIGH", "MEDIUM"]),
        Report.fir_path.is_(None),
        Report.is_flagged_fake == False,
        Report.status == "TRIAGED",
    ).scalar() or 0

    blocked_reporters = db.query(func.count(Report.id)).filter(
        Report.is_flagged_fake == True,
        Report.created_at >= last_day,
    ).scalar() or 0

    return {
        "status": "operational",
        "station": settings.station_name,
        "assistant_enabled": bool(settings.gemini_enabled and settings.gemini_api_key),
        "text_recognition": OCRService.available(),
        "email_enabled": settings.mail_enabled, "email_advice": mailer.advice(mailer.last_attempt["reason"]), "email_owner_only": mailer.owner_only(), "email_ok": mailer.last_attempt["ok"], "email_reason": mailer.last_attempt["reason"],
        "storage_temporary": not storage.is_permanent(), "files_encrypted": bool(settings.data_key),
        "sms_enabled": settings.sms_enabled, "secret_key_temporary": SECRET_KEY_IS_TEMPORARY,
        "submissions_last_hour": recent_submissions,
        "high_risk_last_24h": recent_high_risk,
        "pending_fir_generation": pending_firs,
        "fake_flagged_last_24h": blocked_reporters,
        "timestamp": now.isoformat(),
    }


@router.get("/forensics-summary")
def forensics_summary(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Summary of image forensics findings."""
    total_with_images = db.query(func.count(Report.id)).filter(
        Report.forensics_tamper_score.isnot(None)
    ).scalar() or 0

    tampered = db.query(func.count(Report.id)).filter(
        Report.forensics_tamper_score >= 0.70
    ).scalar() or 0

    suspicious = db.query(func.count(Report.id)).filter(
        Report.forensics_tamper_score >= 0.30,
        Report.forensics_tamper_score < 0.70,
    ).scalar() or 0

    avg_score_row = db.query(func.avg(Report.forensics_tamper_score)).filter(
        Report.forensics_tamper_score.isnot(None)
    ).scalar()

    return {
        "total_analyzed": total_with_images,
        "tampered_detected": tampered,
        "suspicious_detected": suspicious,
        "clean": max(0, total_with_images - tampered - suspicious),
        "avg_tamper_score": round(float(avg_score_row or 0), 3),
    }


@router.get("/explain/{report_id}")
def explain_assessment(report_id: str, db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """The recorded reasons behind a case's category, priority and detail assessment."""
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "Case not found.")
    entities = report.entities or {}
    analysis = entities.get("analysis") or {}
    leads = {
        "Suspect named": bool(entities.get("suspect")),
        "Phone number": bool(entities.get("contact_numbers")),
        "UPI ID or transaction reference": bool(entities.get("upi_ids") or entities.get("transaction_ids")),
        "Link, email or username": bool(entities.get("urls_links") or entities.get("emails")),
        "Amount": bool(entities.get("financial_amount")),
        "Evidence files": bool(report.evidence_files),
    }
    return {
        "case_number": report.case_number, "category": report.crime_category, "subcategory": report.crime_subcategory,
        "category_reasons": analysis.get("category_reasons") or [], "category_confidence": analysis.get("category_confidence"),
        "risk_level": report.risk_level, "risk_reasons": analysis.get("risk_reasons") or [],
        "detail_assessment": report.fake_recommendation, "detail_reasons": analysis.get("quality_reasons") or [],
        "missing_details": analysis.get("missing_details") or [], "points_to_check": report.fake_flags or [],
        "leads": leads, "engine": analysis.get("engine", "local"),
    }


@router.get("/live-stats")
def live_stats(db: Session = Depends(get_db)):
    """Public totals. Only registered complaints count."""
    return {
        "total_reports": db.query(func.count(Report.id)).filter(Report.registered_at.isnot(None)).scalar() or 0,
        "reports_today": db.query(func.count(Report.id)).filter(Report.registered_at >= _today_start_utc()).scalar() or 0,
    }


@router.get("/reporter-trust-summary")
def reporter_trust_summary(db: Session = Depends(get_db), officer: OfficerUser = Depends(require_officer)):
    """Summary of reporter trust distribution."""
    from models.db_models import ReporterProfile

    total = db.query(func.count(ReporterProfile.id)).scalar() or 0
    blocked = db.query(func.count(ReporterProfile.id)).filter(
        ReporterProfile.is_blocked == True
    ).scalar() or 0
    low_trust = db.query(func.count(ReporterProfile.id)).filter(
        ReporterProfile.trust_score < 0.40,
        ReporterProfile.is_blocked == False,
    ).scalar() or 0
    high_trust = db.query(func.count(ReporterProfile.id)).filter(
        ReporterProfile.trust_score >= 0.80
    ).scalar() or 0

    return {
        "total_reporter_profiles": total,
        "blocked": blocked,
        "low_trust": low_trust,
        "high_trust": high_trust,
        "neutral": max(0, total - blocked - low_trust - high_trust),
    }
