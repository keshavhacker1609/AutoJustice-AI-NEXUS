"""
Credibility check: is there enough to act on, and does the evidence agree?

The outcome is one of
  GENUINE  enough consistent detail to act on
  REVIEW   incomplete, or something needs an officer's judgement
  REJECT   not a usable complaint, or evidence identified as synthetic

It does not judge truthfulness from writing style, and it never accuses the
complainant; only an officer can mark a complaint false.
"""
import re
from typing import List, Optional, Tuple

from models.schemas import FakeDetectionResult
from services.text_analysis import analyse, extract_entities, _extract_money, normalise

REVIEW_CEILING = 0.60
REJECT_SCORE = 0.10

# Interface text of chatbot applications, as opposed to someone merely mentioning one.
_CHATBOT_UI = re.compile(
    r"chatgpt can make mistakes|message chatgpt|ask chatgpt|gemini can make mistakes|enter a prompt here|ask gemini|"
    r"claude can make mistakes|reply to claude|message copilot|copilot may make mistakes|regenerate response|as an ai language model", re.I)


class FakeDetectionService:
    def analyze(self, description: str, evidence_text: str = "", report=None, db=None, evidence_count: int = 0) -> FakeDetectionResult:
        text = analyse(description)
        score, level = text.quality_score, text.quality
        flags: List[str] = []
        if level != "GENUINE":
            flags.extend(text.quality_reasons)

        delta, evidence_flags, contradiction = self._compare_evidence(description, evidence_text, evidence_count)
        flags.extend(evidence_flags)

        chatbot = bool(evidence_text and _CHATBOT_UI.search(evidence_text))
        if chatbot:
            flags.append("Evidence includes a chatbot conversation; such text can be produced by anyone and needs corroboration")

        duplicate = self._find_duplicate(report, db)
        if duplicate:
            flags.append(duplicate)

        if level != "REJECT":
            score = max(0.25, min(0.98, score + delta))
            if contradiction or chatbot or duplicate:
                score, level = min(score, REVIEW_CEILING), "REVIEW"
        else:
            score = REJECT_SCORE

        return FakeDetectionResult(
            authenticity_score=round(score, 3), is_suspicious=level == "REJECT",
            flags=list(dict.fromkeys(flags)), recommendation=level,
            details={"quality_reasons": text.quality_reasons, "missing_details": text.missing_details,
                     "contradiction": contradiction, "chatbot_evidence": chatbot, "duplicate": bool(duplicate)},
        )

    @staticmethod
    def _compare_evidence(description: str, evidence: str, count: int) -> Tuple[float, List[str], bool]:
        """Compare identifiers in the narrative with those read from the evidence."""
        evidence = (evidence or "").strip()
        if not evidence:
            if count:
                return 0.0, ["No text could be read from the evidence; view the files directly"], False
            return 0.0, [], False
        said, shown = extract_entities(description), extract_entities(evidence)
        delta, flags = 0.0, []

        for key, label in (("contact_numbers", "phone number"), ("upi_ids", "UPI ID"), ("transaction_ids", "transaction reference")):
            if set(said[key]) & set(shown[key]):
                delta += 0.05
                flags.append(f"Evidence shows the same {label} as the complaint")

        said_amounts = {m.value for m in _extract_money(normalise(description))}
        shown_digits = {re.sub(r"\D", "", d) for d in re.findall(r"\d[\d,]*(?:\.\d{2})?", evidence)}
        shown_digits |= {re.sub(r"\D", "", d.split(".")[0]) for d in re.findall(r"\d[\d,]*\.\d{2}", evidence)}
        # OCR often reads the rupee sign as a digit, so "245,000" may be Rs 45,000.
        matched = any(d == str(v) or (len(d) == len(str(v)) + 1 and d.endswith(str(v))) for v in said_amounts for d in shown_digits)
        shown_amounts = [m.value for m in _extract_money(evidence) if m.value >= 100]
        contradiction = False
        if said_amounts and matched:
            delta += 0.05
            flags.append("Evidence shows the same amount as the complaint")
        elif said_amounts and shown_amounts:
            contradiction = True
            flags.append("Amounts in the evidence do not match the complaint")
        return min(delta, 0.10), flags, contradiction

    @staticmethod
    def _find_duplicate(report, db) -> Optional[str]:
        """Same narrative already filed under another case. The report itself is excluded."""
        if db is None or report is None:
            return None
        from models.db_models import Report
        earlier = (
            db.query(Report)
            .filter(Report.id != report.id, Report.incident_description == report.incident_description, Report.created_at <= report.created_at)
            .order_by(Report.created_at.asc()).first()
        )
        if not earlier:
            return None
        same_person = (earlier.complainant_email or "").lower() == (report.complainant_email or "").lower()
        who = "the same complainant" if same_person else "a different complainant"
        return f"Identical narrative already filed by {who} as {earlier.case_number}"
