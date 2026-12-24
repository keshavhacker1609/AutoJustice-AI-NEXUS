"""
Links between cases.

Phone numbers, UPI IDs, links, usernames and accounts named in complaints are indexed, so
an officer sees at once when the same suspect detail appears in another case.
"""
from collections import defaultdict
from typing import Dict, List

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.db_models import CaseLead, Report

KINDS = {"contact_numbers": "phone", "upi_ids": "upi", "urls_links": "link", "emails": "email", "transaction_ids": "transaction"}
# Public sites are not leads by themselves.
_COMMON = ("google.", "facebook.com", "instagram.com", "whatsapp.com", "youtube.com", "cybercrime.gov.in", "onlinesbi", "sbi.co.in", "amazon.in", "flipkart.com")


def index_case(db: Session, report: Report) -> int:
    """Replace the indexed leads of one case. The caller commits."""
    db.query(CaseLead).filter(CaseLead.report_id == report.id).delete()
    entities = report.entities or {}
    own = {(report.complainant_email or "").lower(), (report.complainant_phone or "")[-10:]}
    found = set()
    for source in (entities, entities.get("evidence_leads") or {}):
        for key, kind in KINDS.items():
            for value in source.get(key) or []:
                value = str(value).strip().lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")
                bare = kind == "link" and "/" not in value and any(c in value for c in _COMMON)
                if value and value not in own and not bare and len(value) <= 255:
                    found.add((kind, value))
    db.add_all(CaseLead(report_id=report.id, kind=kind, value=value) for kind, value in found)
    return len(found)


def linked_cases(db: Session, report: Report) -> List[dict]:
    mine = {(l.kind, l.value) for l in db.query(CaseLead).filter(CaseLead.report_id == report.id)}
    if not mine:
        return []
    shared: Dict[str, list] = defaultdict(list)
    for lead in db.query(CaseLead).filter(CaseLead.value.in_([v for _, v in mine]), CaseLead.report_id != report.id):
        if (lead.kind, lead.value) in mine:
            shared[lead.report_id].append(lead.value)
    cases = db.query(Report).filter(Report.id.in_(shared)).all() if shared else []
    return [{"id": c.id, "case_number": c.case_number, "category": c.crime_category, "status": c.status, "risk_level": c.risk_level,
             "shared": sorted(shared[c.id])} for c in sorted(cases, key=lambda c: (-len(shared[c.id]), c.case_number))]


def repeated(db: Session, limit: int = 50) -> List[dict]:
    """Details that appear in more than one case, most frequent first."""
    count = func.count(func.distinct(CaseLead.report_id))
    rows = db.query(CaseLead.kind, CaseLead.value, count.label("cases")).group_by(CaseLead.kind, CaseLead.value).having(count > 1).order_by(count.desc(), CaseLead.value).limit(limit).all()
    result = []
    for kind, value, cases in rows:
        reports = db.query(Report).join(CaseLead, CaseLead.report_id == Report.id).filter(CaseLead.kind == kind, CaseLead.value == value).order_by(Report.created_at.desc()).all()
        loss = sum(_amount(r) for r in reports)
        result.append({"kind": kind, "value": value, "cases": cases, "reported_loss": loss, "latest": reports[0].created_at,
                       "examples": [{"id": r.id, "case_number": r.case_number} for r in reports[:6]]})
    return result


def _amount(report: Report) -> int:
    text = str((report.entities or {}).get("financial_amount") or "")
    digits = "".join(c for c in text if c.isdigit())
    return int(digits) if digits and len(digits) < 12 else 0


def index_missing(db: Session) -> int:
    """Index cases that predate this feature."""
    done = db.query(CaseLead.report_id).distinct()
    cases = db.query(Report).filter(Report.entities.isnot(None), Report.id.notin_(done)).all()
    total = sum(index_case(db, c) for c in cases)
    db.commit()
    return total
