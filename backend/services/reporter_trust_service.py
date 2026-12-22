"""
Reporter history.

Standing depends only on decisions made by officers. Automated results are never
held against a complainant, because an incomplete complaint is not a false one.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy.orm import Session
from models.db_models import ReporterProfile, Report

logger = logging.getLogger(__name__)

NEUTRAL_TRUST = 0.70
PRIOR_WEIGHT = 3
BLOCK_AFTER = 5


class ReporterTrustService:

    def get_or_create_profile(
        self,
        db: Session,
        phone: Optional[str],
        email: Optional[str],
    ) -> Optional[ReporterProfile]:
        """
        Retrieve existing reporter profile or create a new one.
        Identifies reporter by phone (primary) or email (secondary).
        Returns None if neither phone nor email is provided.
        """
        if not phone and not email:
            return None

        profile = None

        # ── Try phone first ────────────────────────────────────────────
        if phone:
            clean_phone = self._clean_phone(phone)
            profile = db.query(ReporterProfile).filter(
                ReporterProfile.phone == clean_phone
            ).first()

        # ── Try email if phone didn't match ────────────────────────────
        if not profile and email:
            clean_email = email.strip().lower()
            profile = db.query(ReporterProfile).filter(
                ReporterProfile.email == clean_email
            ).first()

        # ── Create new profile if not found ───────────────────────────
        if not profile:
            profile = ReporterProfile(
                phone=self._clean_phone(phone) if phone else None,
                email=email.strip().lower() if email else None,
                trust_score=0.70,  # Default for new reporters
                total_submissions=0,
            )
            db.add(profile)
            db.flush()

        return profile

    def get_trust_score(self, profile: Optional[ReporterProfile]) -> float:
        """
        Return current trust score for a reporter.
        New reporters get a neutral 0.70 score.
        Blocked reporters return 0.0.
        """
        if not profile:
            return NEUTRAL_TRUST
        if profile.is_blocked:
            return 0.0
        return profile.trust_score if profile.trust_score is not None else NEUTRAL_TRUST

    def record_submission(
        self,
        db: Session,
        profile: Optional[ReporterProfile],
        report_id: str,
    ) -> None:
        """
        Record a new submission for this reporter.
        Increments submission counter and updates last_seen.
        """
        if not profile:
            return

        profile.total_submissions = (profile.total_submissions or 0) + 1
        profile.last_seen = datetime.utcnow()
        # Link report to profile (done in reports router via FK)
        db.flush()

    def record_analysis(self, db: Session, profile: Optional[ReporterProfile], risk_level: str) -> float:
        """Note the outcome of automated triage. This never lowers a reporter's standing."""
        if not profile:
            return NEUTRAL_TRUST
        if risk_level == "HIGH":
            profile.high_risk_count = (profile.high_risk_count or 0) + 1
        db.flush()
        return self.get_trust_score(profile)

    def record_officer_decision(self, db: Session, profile: Optional[ReporterProfile], genuine: bool, previous: Optional[bool] = None) -> None:
        """
        Apply an officer's finding that a complaint was genuine or false.
        `previous` is the officer's earlier finding on the same case, which is undone first.
        """
        if not profile or previous is genuine:
            return
        if previous is True:
            profile.genuine_count = max((profile.genuine_count or 0) - 1, 0)
        elif previous is False:
            profile.fake_flagged_count = max((profile.fake_flagged_count or 0) - 1, 0)
        if genuine:
            profile.genuine_count = (profile.genuine_count or 0) + 1
        else:
            profile.fake_flagged_count = (profile.fake_flagged_count or 0) + 1
        profile.trust_score = self._compute_trust_score(profile)

        false_reports, decided = profile.fake_flagged_count or 0, (profile.fake_flagged_count or 0) + (profile.genuine_count or 0)
        profile.is_blocked = false_reports >= BLOCK_AFTER and false_reports / decided > 0.6
        profile.block_reason = f"{false_reports} of {decided} reviewed complaints were found false by officers" if profile.is_blocked else None
        db.flush()

    def check_submission_frequency(
        self,
        db: Session,
        profile: Optional[ReporterProfile],
    ) -> tuple[bool, str]:
        """
        Check if the reporter is submitting too frequently (rate abuse).
        Returns (is_suspicious, reason).
        """
        if not profile:
            return False, ""

        # Count submissions in last 24 hours
        cutoff = datetime.utcnow() - timedelta(hours=24)
        recent_count = db.query(Report).filter(
            Report.reporter_profile_id == profile.id,
            Report.created_at >= cutoff,
        ).count()

        if recent_count >= 10:
            return True, f"Excessive submissions: {recent_count} in last 24 hours"

        # Count in last hour
        cutoff_1h = datetime.utcnow() - timedelta(hours=1)
        hour_count = db.query(Report).filter(
            Report.reporter_profile_id == profile.id,
            Report.created_at >= cutoff_1h,
        ).count()

        if hour_count >= 4:
            return True, f"Rapid submissions: {hour_count} in last hour"

        return False, ""

    # ─── Private Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _compute_trust_score(profile: ReporterProfile) -> float:
        """Share of officer-reviewed complaints found genuine, starting from a neutral prior."""
        genuine, false_reports = profile.genuine_count or 0, profile.fake_flagged_count or 0
        return round((genuine + NEUTRAL_TRUST * PRIOR_WEIGHT) / (genuine + false_reports + PRIOR_WEIGHT), 3)

    @staticmethod
    def _clean_phone(phone: Optional[str]) -> Optional[str]:
        """Normalize phone number to digits-only for consistent lookup."""
        if not phone:
            return None
        digits = "".join(c for c in phone if c.isdigit())
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]  # Strip country code
        return digits if len(digits) >= 10 else phone.strip()
