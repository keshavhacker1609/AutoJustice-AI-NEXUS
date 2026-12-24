"""
Processing of a submitted complaint, run after the citizen has their receipt:
read evidence, check images, assess the narrative, suggest jurisdiction, prepare
the report, and acknowledge by email. Each step fails independently.
"""
import logging
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from config import FIR_PATH
from database import SessionLocal
from models.db_models import AuditLog, EvidenceFile, OfficerUser, Report
from services import identity, leads, storage
from services.ai_triage_service import AITriageService
from services.fake_detection_service import FakeDetectionService
from services.fir_generator import ComplaintReportGenerator
from services.followup_email_service import followup_service
from services.hash_service import HashService
from services.image_forensics_service import ImageForensicsService
from services.jurisdiction_service import jurisdiction_service
from services.ocr_service import OCRService
from services.reporter_trust_service import ReporterTrustService
from services.video_forensics_service import video_forensics_service

logger = logging.getLogger(__name__)

ocr = OCRService()
forensics = ImageForensicsService()
credibility = FakeDetectionService()
triage_service = AITriageService()
generator = ComplaintReportGenerator()
trust = ReporterTrustService()

SYNTHETIC_SCORE = 0.20
# Offences where altered or generated media is what is being reported.
_MEDIA_IS_THE_OFFENCE = {"Extortion", "Online Harassment", "Identity Theft", "Impersonation", "Child Safety"}


def report_data(report: Report) -> dict:
    """Everything the PDF generator needs."""
    fields = (
        "case_number", "created_at", "complainant_name", "complainant_phone", "complainant_email", "complainant_address",
        "digilocker_verified", "registered_at", "incident_description", "incident_date", "incident_location", "risk_level", "risk_score",
        "crime_category", "crime_subcategory", "ai_summary", "entities", "bns_sections", "authenticity_score",
        "fake_recommendation", "fake_flags", "content_hash", "assigned_officer")
    data = {name: getattr(report, name) for name in fields}
    citizen = report.citizen
    data["phone_verified"] = bool(citizen and citizen.phone_verified_at)
    data["identity"] = f"confirmed by {citizen.identity_decided_by}" if citizen and citizen.identity_status == "VERIFIED" else None
    data["evidence_files"] = [
        {"original_filename": f.original_filename, "sha256_hash": f.sha256_hash, "uploaded_at": f.uploaded_at, "tamper_score": f.tamper_score}
        for f in report.evidence_files]
    return data


def write_report_pdf(report: Report) -> Path:
    """Create the officer PDF and record its hash. The caller commits."""
    name = f"CR_{report.case_number}.pdf"
    path = generator.generate(report_data(report), FIR_PATH / name)
    report.fir_path = name
    report.fir_generated_at = datetime.utcnow()
    report.fir_hash = HashService.hash_file(path)
    return path


def _read_evidence(files):
    texts, flags, summaries, highest, synthetic = [], [], [], 0.0, False
    for item in files:
        try:
            with storage.as_file(item.stored_filename) as path:
                if path is None:
                    flags.append(f"{item.original_filename}: stored file is missing")
                    continue
                result = _read_one(item, path, texts)
        except Exception:
            logger.exception("Evidence processing failed for file %s", item.id)
            flags.append(f"{item.original_filename}: could not be processed; view it directly")
            continue
        if result is None:
            continue
        item.tamper_score, item.is_tampered, item.tamper_flags = result["tamper_score"], result["is_tampered"], result["flags"]
        highest = max(highest, result["tamper_score"])
        synthetic = synthetic or result["synthetic"]
        flags += [f"{item.original_filename}: {f}" for f in result["flags"] if not f.startswith("INFO")]
        summaries.append(f"{item.original_filename}: {result['summary']}")
    return "\n".join(texts), flags, summaries, highest, synthetic


def _read_one(item, path: Path, texts: list):
    """Read text and run the checks for one file. Returns the check result, or None for documents."""
    item.ocr_text, item.ocr_confidence = ocr.extract_text(path)
    if item.ocr_text:
        texts.append(item.ocr_text)
    if item.file_type == "image":
        item.exif_data = ocr.extract_exif_metadata(path) or None
        result = forensics.analyze(path)
        item.gps_lat, item.gps_lon, item.ela_analysis = result["gps_lat"], result["gps_lon"], result["ela_stats"] or None
        return result
    if item.file_type == "video":
        result = video_forensics_service.analyze(path)
        item.ela_analysis = {"metadata": result["metadata"]}
        return result
    return None


def process_report(report_id: str, frequency_note: str = "") -> None:
    db = SessionLocal()
    try:
        report = db.get(Report, report_id)
        if not report:
            logger.error("Report %s not found", report_id)
            return
        files = db.query(EvidenceFile).filter(EvidenceFile.report_id == report_id).all()

        evidence_text, image_flags, summaries, tamper, synthetic = _read_evidence(files)
        report.extracted_text = evidence_text[:20000] or None
        if any(f.file_type in ("image", "video") for f in files):
            report.forensics_tamper_score = tamper
            report.forensics_flags = image_flags
            report.forensics_summary = "\n".join(summaries) or None
        db.commit()

        triage = triage_service.analyze(report.incident_description, evidence_text, report.reported_type)
        check = credibility.analyze(report.incident_description, evidence_text, report=report, db=db, evidence_count=len(files))
        flags, score, level = list(check.flags), check.authenticity_score, check.recommendation
        risk_level, risk_score = triage.risk_level, triage.risk_score

        if synthetic and triage.crime_category in _MEDIA_IS_THE_OFFENCE:
            flags.append("Uploaded media is computer-generated or altered, which is consistent with the offence reported")
        elif synthetic:
            # Fabricated evidence: hold the case back for an officer and discount its priority.
            score, level = min(score, SYNTHETIC_SCORE), "REJECT"
            risk_score = round(risk_score * score ** 0.5, 2)
            risk_level = "MEDIUM" if risk_level == "HIGH" else "LOW"
            flags.append("Evidence identified as computer-generated; an officer must decide before any action")
        elif tamper >= 0.30 and level == "GENUINE":
            score, level = min(score, 0.60), "REVIEW"
            flags.append("Possible editing in the evidence; obtain the original file")
        if frequency_note:
            flags.append(frequency_note)
            if level == "GENUINE":
                score, level = min(score, 0.60), "REVIEW"

        report.crime_category, report.crime_subcategory = triage.crime_category, triage.crime_subcategory
        report.risk_level, report.risk_score = risk_level, risk_score
        report.ai_summary, report.entities = triage.ai_summary, triage.entities
        report.authenticity_score, report.fake_recommendation = score, level
        report.is_flagged_fake = level == "REJECT"
        # Provisions are suggested only once there is enough consistent detail to support them.
        report.bns_sections = triage.bns_sections if level == "GENUINE" else []
        if level == "REVIEW" and triage.bns_sections:
            flags.append("Provisions withheld until an officer confirms the facts")

        place = jurisdiction_service.detect(report.incident_location, report.incident_description, report.complainant_address)
        report.detected_state, report.detected_district = place.detected_state, place.detected_district
        report.detected_jurisdiction, report.jurisdiction_confidence = place.jurisdiction_name, place.confidence
        if place.requires_forwarding:
            flags.append(place.reason)

        report.fake_flags = list(dict.fromkeys(flags))
        leads.index_case(db, report)
        report.reporter_trust_score = trust.record_analysis(db, report.reporter_profile, risk_level)
        report.status = "TRIAGED"
        if risk_level == "HIGH":       # urgent cases do not wait for the identity check
            report.due_at = datetime.utcnow() + timedelta(hours=identity.response_hours("HIGH"))
        if report.registered_at is None and not identity.outstanding(report.citizen):
            identity.register(db, report, "SYSTEM")
        elif report.registered_at and level != "REJECT":
            report.status = "COMPLAINT_REGISTERED"
        db.add(AuditLog(id=str(uuid.uuid4()), report_id=report.id, action="ANALYSIS_COMPLETED", actor="SYSTEM", details={
            "risk_level": risk_level, "category": triage.crime_category, "detail": level, "engine": triage.entities["analysis"]["engine"]}))
        db.commit()

        if risk_level == "HIGH" and level != "REJECT" and not report.fir_path:
            try:
                write_report_pdf(report)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("PDF generation failed for %s", report.case_number)
        logger.info("Processed %s: %s, %s, %s", report.case_number, report.crime_category, report.risk_level, level)

        if report.complainant_email:
            followup_service.send_acknowledgement(report.complainant_email, report.complainant_name, report.case_number, report.registered_at is not None)
        if risk_level == "HIGH":
            _alert_officers(db, report)
    except Exception:
        logger.exception("Processing failed for report %s", report_id)
        db.rollback()
        _hand_to_officer(db, report_id)
    finally:
        db.close()


def _alert_officers(db, report: Report) -> None:
    officers = db.query(OfficerUser).filter(OfficerUser.is_active.is_(True), OfficerUser.role != "read_only", OfficerUser.email.isnot(None)).limit(20).all()
    for officer in officers:
        followup_service.send_officer_alert(officer.email, report.case_number, report.crime_category)


def process_added_evidence(report_id: str, file_ids: list) -> None:
    """Read files added later, and index any new leads. The category and priority stay as the officer knows them."""
    db = SessionLocal()
    try:
        report = db.get(Report, report_id)
        files = db.query(EvidenceFile).filter(EvidenceFile.id.in_(file_ids)).all()
        text, flags, summaries, tamper, _ = _read_evidence(files)
        if text:
            report.extracted_text = f"{report.extracted_text or ''}\n{text}".strip()[:20000]
            entities = dict(report.entities or {})
            triage_service._add_evidence_leads(entities, report.extracted_text)
            report.entities = entities
            leads.index_case(db, report)
        if tamper:
            report.forensics_tamper_score = max(report.forensics_tamper_score or 0, tamper)
        report.fake_flags = list(dict.fromkeys((report.fake_flags or []) + flags + [f"{len(files)} file(s) added by the complainant after filing"]))
        db.commit()
    except Exception:
        logger.exception("Reading added evidence failed for %s", report_id)
        db.rollback()
    finally:
        db.close()


def _hand_to_officer(db, report_id: str) -> None:
    """A complaint must never be lost or shown as low priority because of a software fault."""
    try:
        report = db.get(Report, report_id)
        if report and report.status == "PROCESSING":
            report.status, report.risk_level, report.risk_score = "TRIAGED", "MEDIUM", 0.5
            report.fake_recommendation = "REVIEW"
            report.fake_flags = ["Automatic assessment failed; an officer must review this complaint"]
            db.commit()
    except Exception:
        logger.exception("Could not hand report %s to an officer", report_id)


def resume_interrupted() -> int:
    """Process complaints left unfinished by a restart."""
    db = SessionLocal()
    try:
        ids = [row.id for row in db.query(Report.id).filter(Report.status == "PROCESSING").order_by(Report.created_at)]
    finally:
        db.close()
    for report_id in ids:
        process_report(report_id)
    return len(ids)
