"""
Settings an administrator can change while the system is running.

Defaults come from the environment. Changes are stored in the database, checked
before saving, recorded in the audit log, and take effect at once.
"""
import re
from typing import Any, Dict

from config import settings
from services import legal_reference

_values: Dict[str, Any] = {}


def _text(low: int, high: int):
    def check(value):
        value = str(value or "").strip()
        if not low <= len(value) <= high:
            raise ValueError(f"must be {low} to {high} characters" if low else f"can be at most {high} characters")
        return value
    return check


def _number(low: int, high: int):
    def check(value):
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError("must be a whole number")
        if not low <= value <= high:
            raise ValueError(f"must be between {low:,} and {high:,}")
        return value
    return check


def _phone(value):
    value = str(value or "").strip()
    if value and not re.fullmatch(r"\+?[\d -]{3,16}", value):
        raise ValueError("must be a phone number")
    return value


def _documents(value):
    from services.identity import DOCUMENTS
    chosen = [d for d in DOCUMENTS if d in (value or [])]
    if not chosen:
        raise ValueError("choose at least one")
    return chosen


def _provisions(value):
    if not isinstance(value, dict):
        raise ValueError("is not valid")
    result = {}
    for category in legal_reference.BASE_SECTIONS:
        lines = value.get(category, [])
        lines = lines.splitlines() if isinstance(lines, str) else lines
        lines = [str(line).strip()[:200] for line in lines if str(line).strip()]
        if any(re.search(r"\b66\s?A\b", line) for line in lines):
            raise ValueError("cannot include IT Act s.66A; the Supreme Court struck it down in 2015")
        result[category] = lines[:12]
    return result


def _yes_no(value):
    if not isinstance(value, bool):
        raise ValueError("must be on or off")
    return value


def _state(value):
    from services.jurisdiction_service import STATE_DATA
    if value and value not in STATE_DATA:
        raise ValueError("must be a state or union territory of India")
    return value


# key: (group, label, kind, default, check)
FIELDS = {
    "station_name": ("Police station", "Name", "text", lambda: settings.station_name, _text(3, 120)),
    "station_address": ("Police station", "Address", "text", lambda: settings.station_address, _text(0, 300)),
    "station_phone": ("Police station", "Public phone number", "text", lambda: "", _phone),
    "station_district": ("Police station", "District", "text", lambda: settings.station_district, _text(0, 100)),
    "station_state": ("Police station", "State", "state", lambda: settings.station_state, _state),
    "grievance_contact": ("Police station", "Grievance officer: name and contact", "text", lambda: "", _text(0, 300)),
    "helpline_number": ("Helplines", "Financial fraud helpline", "text", lambda: "1930", _phone),
    "emergency_number": ("Helplines", "Emergency number", "text", lambda: "112", _phone),
    "child_helpline_number": ("Helplines", "Child helpline", "text", lambda: "1098", _phone),
    "respond_high_hours": ("Response times", "High priority: respond within (hours)", "number", lambda: 24, _number(1, 720)),
    "respond_medium_hours": ("Response times", "Medium priority: respond within (hours)", "number", lambda: 72, _number(1, 720)),
    "respond_low_hours": ("Response times", "Low priority: respond within (hours)", "number", lambda: 168, _number(1, 2160)),
    "high_loss": ("Priority", "Loss that makes a case high priority (rupees)", "number", lambda: 100_000, _number(1_000, 100_000_000)),
    "medium_loss": ("Priority", "Loss that makes a case medium priority (rupees)", "number", lambda: 1_000, _number(1, 10_000_000)),
    "identity_documents": ("Identity checks", "Documents accepted", "documents", lambda: ["driving_licence", "voter_id", "passport", "pan"], _documents),
    "two_step_required": ("Officer accounts", "Require two-step sign-in for every officer", "switch", lambda: False, _yes_no),
    "provisions": ("Legal provisions", "Provisions suggested for each category", "provisions", lambda: {k: list(v) for k, v in legal_reference.BASE_SECTIONS.items()}, _provisions),
}


def get(key: str) -> Any:
    return _values[key] if key in _values else FIELDS[key][3]()


def load(db) -> None:
    """Read saved values. Values that no longer pass their check are ignored."""
    from models.db_models import SiteSetting
    _values.clear()
    for row in db.query(SiteSetting):
        if row.key in FIELDS:
            try:
                _values[row.key] = FIELDS[row.key][4](row.value)
            except ValueError:
                continue
    _apply()


def _apply() -> None:
    for key in ("station_name", "station_address", "station_district", "station_state"):
        if key in _values:
            setattr(settings, key, _values[key])


def update(db, changes: Dict[str, Any], actor: str) -> Dict[str, Any]:
    """Check and save changes. Raises ValueError naming the field. The caller commits, then calls load()."""
    from models.db_models import SiteSetting
    checked = {}
    for key, value in changes.items():
        if key not in FIELDS:
            raise ValueError(f"Unknown setting: {key}")
        try:
            checked[key] = FIELDS[key][4](value)
        except ValueError as problem:
            raise ValueError(f"{FIELDS[key][1]} {problem}.")
    if checked.get("medium_loss", get("medium_loss")) >= checked.get("high_loss", get("high_loss")):
        raise ValueError("The high priority loss must be larger than the medium priority loss.")
    changed = {k: v for k, v in checked.items() if v != get(k)}
    for key, value in changed.items():
        db.merge(SiteSetting(key=key, value=value, updated_by=actor))
    return changed


def describe() -> list:
    return [{"key": k, "group": f[0], "label": f[1], "kind": f[2], "value": get(k)} for k, f in FIELDS.items()]
