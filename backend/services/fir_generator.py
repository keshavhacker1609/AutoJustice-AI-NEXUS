"""
PDF documents: the internal complaint report for officers, and the
acknowledgement given to the complainant.

The complaint report is a working document. It is not an FIR; registration
under section 173 BNSS is a decision for the officer in charge.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import settings
from services import site
from services.legal_reference import ELECTRONIC_EVIDENCE

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
INK, MUTED, RULE, SHADE = colors.HexColor("#1f2937"), colors.HexColor("#5b6675"), colors.HexColor("#c9ced6"), colors.HexColor("#f3f4f6")
WIDTH = A4[0] - 36 * mm - 12   # frame padding

_HINDI_FONTS = [
    ("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 0),
    ("C:/Windows/Fonts/Nirmala.ttc", 0), ("C:/Windows/Fonts/Nirmala.ttf", 0),
]
_hindi_font = None

QUALITY_TEXT = {"GENUINE": "Sufficient detail to act on", "REVIEW": "Needs officer review", "REJECT": "Not usable as submitted"}


def _find_hindi_font():
    global _hindi_font
    if _hindi_font is None:
        _hindi_font = ""
        for path, index in _HINDI_FONTS:
            if Path(path).exists():
                try:
                    try:
                        font = TTFont("Hindi", path, subfontIndex=index, shapable=True)
                    except TypeError:
                        font = TTFont("Hindi", path, subfontIndex=index)
                    pdfmetrics.registerFont(font)
                    _hindi_font = "Hindi"
                    break
                except Exception as exc:
                    logger.warning("Cannot use font %s: %s", path, exc)
    return _hindi_font


def _styles() -> Dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=INK)
    return {
        "body": base,
        "title": ParagraphStyle("title", base, fontName="Helvetica-Bold", fontSize=15, leading=19),
        "head": ParagraphStyle("head", base, fontName="Helvetica-Bold", fontSize=10.5, spaceBefore=5 * mm, spaceAfter=1.5 * mm),
        "label": ParagraphStyle("label", base, fontSize=8.5, textColor=MUTED),
        "small": ParagraphStyle("small", base, fontSize=8, leading=11, textColor=MUTED),
        "mono": ParagraphStyle("mono", base, fontName="Courier", fontSize=7, leading=9, wordWrap="CJK"),
    }


def _p(value: Any, style: ParagraphStyle) -> Paragraph:
    """Paragraph from untrusted text: escaped, None-safe, with a font that can show it."""
    text = "Not provided" if value in (None, "", [], {}) else str(value)
    text = text.replace("\u20b9", "Rs ")
    if re.search(r"[\u0900-\u097F]", text) and _find_hindi_font():
        extra = {"shaping": 1} if hasattr(style, "shaping") or "shaping" in ParagraphStyle.defaults else {}
        style = ParagraphStyle(style.name + "-hi", style, fontName="Hindi", **extra)
    else:
        text = text.encode("cp1252", "replace").decode("cp1252")
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def format_ist(value) -> str:
    if not value:
        return "Not recorded"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST).strftime("%d %b %Y, %H:%M IST")


def _grid(rows: List[tuple], s, columns=2) -> Table:
    """Label/value pairs laid out in one or two columns."""
    cells, line = [], []
    for label, value in rows:
        line += [_p(label, s["label"]), _p(value, s["body"])]
        if len(line) == columns * 2:
            cells.append(line)
            line = []
    if line:
        cells.append(line + [""] * (columns * 2 - len(line)))
    widths = [WIDTH * 0.17, WIDTH * 0.33] * 2 if columns == 2 else [WIDTH * 0.24, WIDTH * 0.76]
    table = Table(cells, colWidths=widths)
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5), ("LEFTPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def _join(value) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value or "")


class ComplaintReportGenerator:
    def generate(self, report_data: Dict[str, Any], output_path) -> Path:
        """Internal report for officers, including the automated assessment."""
        d, s = report_data, _styles()
        entities = d.get("entities") or {}
        analysis = entities.get("analysis") or {}
        story = self._header("Complaint report", d, s)
        story.append(_grid([
            ("Case number", d.get("case_number")), ("Received", format_ist(d.get("created_at"))),
            ("Priority", d.get("risk_level")), ("Category", d.get("crime_category")),
            ("Type", d.get("crime_subcategory")), ("Registered", format_ist(d["registered_at"]) if d.get("registered_at") else "Not yet: identity not confirmed"),
            ("Assigned to", d.get("assigned_officer") or "Unassigned"),
        ], s))
        story += self._complainant(d, s) + self._incident(d, s)

        leads = [
            ("Suspect", entities.get("suspect")), ("Amount", entities.get("financial_amount")), ("Payment channel", entities.get("financial_vector")),
            ("Platform", entities.get("platform")), ("Phone numbers", _join(entities.get("contact_numbers"))), ("UPI IDs", _join(entities.get("upi_ids"))),
            ("Transactions", _join(entities.get("transaction_ids"))), ("Links / usernames", _join(entities.get("urls_links"))),
            ("Email addresses", _join(entities.get("emails"))), ("Banks", _join(entities.get("banks"))),
        ]
        leads = [(k, v) for k, v in leads if v]
        for key, values in (entities.get("evidence_leads") or {}).items():
            leads.append((f"In evidence: {key.replace('_', ' ')}", _join(values)))
        story.append(_p("Leads extracted from the complaint", s["head"]))
        story.append(_grid(leads, s) if leads else _p("None found.", s["body"]))

        story.append(_p("Automated assessment", s["head"]))
        story.append(_grid([
            ("Summary", d.get("ai_summary")),
            ("Priority basis", "; ".join(analysis.get("risk_reasons") or []) or "Not recorded"),
            ("Detail", QUALITY_TEXT.get(d.get("fake_recommendation"), "Not assessed")),
            ("Points to check", "\n".join(d.get("fake_flags") or []) or "None"),
            ("Ask complainant for", ", ".join(analysis.get("missing_details") or []) or "Nothing further identified"),
        ], s, columns=1))
        story.append(Spacer(1, 1.5 * mm))
        story.append(_p("Produced by software to help prioritise work. It is not evidence and not a finding of fact.", s["small"]))

        story.append(_p("Provisions to consider", s["head"]))
        sections = d.get("bns_sections") or []
        story.append(_p("\n".join(sections) if sections else "None suggested. The officer must determine the applicable provisions.", s["body"]))

        story += self._evidence(d, s, internal=True) + self._certificate(d, s) + self._signatures(d, s)
        return self._build(story, output_path, d, "Complaint report")

    def generate_acknowledgement(self, report_data: Dict[str, Any], output_path) -> Path:
        """Copy for the complainant: what they submitted, with file hashes and no internal assessment."""
        d, s = report_data, _styles()
        story = self._header("Complaint acknowledgement", d, s)
        story.append(_grid([("Case number", d.get("case_number")), ("Received", format_ist(d.get("created_at"))),
                             ("Registered", format_ist(d["registered_at"]) if d.get("registered_at") else "Not yet: confirm your identity")], s))
        story += self._complainant(d, s) + self._incident(d, s) + self._evidence(d, s, internal=False)
        story.append(_p("What to do next", s["head"]))
        story.append(_p(
            f"Keep this case number. If money was taken, call {site.get('helpline_number')} as soon as possible and inform your bank in writing. "
            "Keep the original messages, files and devices; do not delete or edit them.\n"
            "This acknowledgement is not a First Information Report (FIR).", s["body"]))
        return self._build(story, output_path, d, "Complaint acknowledgement")

    @staticmethod
    def _header(title, d, s):
        return [_p(title, s["title"]), _p(f"{settings.station_name}\n{settings.station_address}", s["small"]), Spacer(1, 4 * mm)]

    @staticmethod
    def _complainant(d, s):
        verified = []
        if d.get("complainant_email"):
            verified.append("email")
        if d.get("phone_verified"):
            verified.append("mobile")
        if d.get("digilocker_verified"):
            verified.append("identity (DigiLocker)")
        elif d.get("identity"):
            verified.append(f"identity {d['identity']}")
        return [_p("Complainant", s["head"]), _grid([
            ("Name", d.get("complainant_name")), ("Phone", d.get("complainant_phone")), ("Email", d.get("complainant_email")),
            ("Verified", ", ".join(verified) or "No"), ("Address", d.get("complainant_address")),
        ], s)]

    @staticmethod
    def _incident(d, s):
        return [_p("Incident", s["head"]),
                _grid([("Date of incident", d.get("incident_date")), ("Place / platform", d.get("incident_location"))], s),
                Spacer(1, 2 * mm), _p("Statement of the complainant", s["label"]), _p(d.get("incident_description"), s["body"])]

    @staticmethod
    def _evidence(d, s, internal):
        story = [_p("Evidence files", s["head"])]
        files = d.get("evidence_files") or []
        if not files:
            return story + [_p("No files were submitted.", s["body"])]
        header = ["File", "Received", "SHA-256"] + (["Integrity check"] if internal else [])
        rows = [[_p(h, s["label"]) for h in header]]
        for f in files:
            row = [_p(f.get("original_filename"), s["body"]), _p(format_ist(f.get("uploaded_at")), s["small"]), _p(f.get("sha256_hash"), s["mono"])]
            if internal:
                score = f.get("tamper_score") or 0
                row.append(_p("Identified as synthetic" if score >= 0.7 else "Signs of editing" if score >= 0.3 else "Nothing found", s["small"]))
            rows.append(row)
        widths = [0.27, 0.17, 0.36, 0.20] if internal else [0.32, 0.20, 0.48]
        table = Table(rows, colWidths=[WIDTH * w for w in widths], repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), SHADE), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return story + [table]

    @staticmethod
    def _certificate(d, s):
        return [KeepTogether([
            _p("Electronic evidence", s["head"]),
            _p(f"The SHA-256 values above were computed when each file was received. Hash of the complaint text: {d.get('content_hash') or 'not recorded'}.\n"
               f"To produce these records in court, a certificate under {ELECTRONIC_EVIDENCE} is required: Part A signed by the person in charge of the device, "
               "Part B by an expert. This document is not that certificate.", s["small"]),
        ])]

    @staticmethod
    def _signatures(d, s):
        table = Table([[_p(t, s["label"]) for t in ("Complainant", "Investigating officer", "Officer in charge")]], colWidths=[WIDTH / 3] * 3)
        table.setStyle(TableStyle([("LINEABOVE", (i, 0), (i, 0), 0.6, INK, None, (1, 0)) for i in range(3)] + [("RIGHTPADDING", (0, 0), (-1, -1), 12)]))
        return [KeepTogether([Spacer(1, 20 * mm), table])]

    @staticmethod
    def _build(story, output_path, d, title) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        def footer(canvas, doc):
            canvas.saveState()
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(MUTED)
            canvas.drawString(18 * mm, 10 * mm, f"{title}  |  {d.get('case_number')}  |  generated {format_ist(datetime.now(timezone.utc))}")
            canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
            canvas.restoreState()

        SimpleDocTemplate(
            str(output_path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
            title=f"{title} {d.get('case_number')}", author=settings.station_name,
        ).build(story, onFirstPage=footer, onLaterPages=footer)
        return output_path
