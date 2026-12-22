"""
Triage: category, severity, entities and suggested provisions for a complaint.

Uses the local analyser. If Gemini is enabled, it is asked only about complaints
the analyser is unsure of, and it may raise severity but never lower it.
"""
from models.schemas import TriageResult
from services import ai_assist
from services.legal_reference import sections_for
from services.text_analysis import CATEGORIES, TextAnalysis, analyse, extract_entities

_LEVELS = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
_FLOOR = {"LOW": 0.20, "MEDIUM": 0.50, "HIGH": 0.80}
UNSURE_BELOW = 0.45

# Incident types offered on the complaint form: (category it suggests, lowest priority it allows).
REPORTED_TYPES = {
    "money": ("Financial Crime", "LOW"),
    "scam": ("Cyber Fraud", "LOW"),
    "threat": ("Extortion", "MEDIUM"),
    "account": ("Data Breach", "LOW"),
    "identity": ("Identity Theft", "LOW"),
    "child": ("Child Safety", "HIGH"),
    "other": (None, "LOW"),
}


class AITriageService:
    def analyze(self, description: str, evidence_text: str = "", reported_type: str = None) -> TriageResult:
        result = analyse(description)
        engine = "local"

        if result.quality != "REJECT" and result.category_confidence < UNSURE_BELOW:
            opinion = ai_assist.classify(description, CATEGORIES)
            if opinion:
                engine = "local+gemini"
                result.category = opinion["category"]
                result.category_reasons.append(f"assistant opinion: {opinion.get('reason', '')}".strip())
                if result.subcategory.startswith("Unclassified"):
                    result.subcategory = result.category
                if _LEVELS[opinion["risk_level"]] > _LEVELS[result.risk_level]:
                    result.risk_level = opinion["risk_level"]
                    result.risk_score = _FLOOR[result.risk_level]
                    result.risk_reasons = [opinion.get("reason") or "Assistant opinion"]

        if result.quality != "REJECT":
            self._use_reported_type(result, reported_type)

        entities = dict(result.entities)
        self._add_evidence_leads(entities, evidence_text)
        entities["analysis"] = {
            "engine": engine,
            "risk_reasons": result.risk_reasons,
            "category_reasons": result.category_reasons,
            "category_confidence": result.category_confidence,
            "quality_reasons": result.quality_reasons,
            "missing_details": result.missing_details,
        }
        return TriageResult(
            risk_level=result.risk_level, risk_score=result.risk_score,
            crime_category=result.category, crime_subcategory=result.subcategory,
            ai_summary=result.summary, entities=entities,
            bns_sections=self._sections(result),
        )

    @staticmethod
    def _use_reported_type(result: TextAnalysis, reported_type: str) -> None:
        """The complainant's own choice settles the category when the wording is unclear, and can only raise priority."""
        category, floor = REPORTED_TYPES.get(reported_type or "", (None, "LOW"))
        if category and category != result.category and result.category_confidence < UNSURE_BELOW:
            result.category = result.subcategory = category
            result.category_reasons = ["chosen by the complainant; the wording alone is unclear"]
        if _LEVELS[floor] > _LEVELS[result.risk_level]:
            result.risk_level, result.risk_score = floor, _FLOOR[floor]
            result.risk_reasons = ["The complainant reported harm to a child" if floor == "HIGH" else "The complainant reported a threat"]

    @staticmethod
    def _sections(result: TextAnalysis):
        return sections_for(result.category, result.signals)

    @staticmethod
    def _add_evidence_leads(entities: dict, evidence_text: str) -> None:
        """Numbers and IDs that appear only in the evidence are still leads."""
        if not evidence_text:
            return
        found = extract_entities(evidence_text)
        leads = {}
        for key in ("contact_numbers", "upi_ids", "transaction_ids"):
            extra = [v for v in found[key] if v not in (entities.get(key) or [])]
            if extra:
                leads[key] = extra[:5]
        if leads:
            entities["evidence_leads"] = leads
