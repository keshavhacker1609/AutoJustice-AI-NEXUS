"""
Tamper-evident audit log.

Each entry is sealed with a keyed hash that also covers the previous entry, so
changing, removing or reordering a past entry breaks every seal after it.
Sealing runs just after entries are written, under one lock, to keep a single chain.
"""
import hashlib
import hmac
import json
import logging
import threading
import time

from sqlalchemy import func

from config import SECRET_KEY_IS_TEMPORARY, settings
from database import SessionLocal
from models.db_models import AuditLog

logger = logging.getLogger(__name__)
_lock = threading.Lock()


def _key() -> bytes:
    if settings.data_key:
        return settings.data_key.encode()
    return b"" if SECRET_KEY_IS_TEMPORARY else settings.secret_key.encode()


def _key_id() -> str:
    key = _key()
    return hashlib.sha256(b"audit" + key).hexdigest()[:12] if key else "unkeyed"


def _hash(entry: AuditLog, previous: str) -> str:
    content = json.dumps([entry.seq, previous, entry.id, entry.report_id, entry.timestamp.isoformat(), entry.action, entry.actor, entry.actor_id,
                          entry.details, entry.ip_address], sort_keys=True, default=str)
    return hmac.new(_key() or b"unkeyed", content.encode(), hashlib.sha256).hexdigest()


def seal() -> int:
    """Seal entries written since the last run. Returns how many."""
    with _lock, SessionLocal() as db:
        last = db.query(AuditLog).filter(AuditLog.seq.isnot(None)).order_by(AuditLog.seq.desc()).first()
        seq, previous = (last.seq, last.entry_hash) if last else (0, "")
        rows = db.query(AuditLog).filter(AuditLog.seq.is_(None)).order_by(AuditLog.timestamp, AuditLog.id).limit(2000).all()
        for row in rows:
            seq += 1
            row.seq, row.seal_key = seq, _key_id()
            row.entry_hash = previous = _hash(row, previous)
        db.commit()
        return len(rows)


def verify() -> dict:
    """Check the whole chain."""
    while seal():
        pass
    with SessionLocal() as db:
        previous, expected, other_key = "", 1, 0
        for row in db.query(AuditLog).order_by(AuditLog.seq).yield_per(500):
            if row.seq != expected:
                return {"intact": False, "checked": expected - 1, "problem": f"Entry {expected} is missing."}
            if row.seal_key != _key_id():
                other_key += 1        # sealed before the key was changed; order is still checked
            elif not hmac.compare_digest(row.entry_hash or "", _hash(row, previous)):
                return {"intact": False, "checked": expected - 1, "problem": f"Entry {expected} was changed after it was recorded."}
            previous, expected = row.entry_hash, expected + 1
        total = db.query(func.count(AuditLog.id)).scalar() or 0
    return {"intact": True, "checked": total - other_key, "other_key": other_key, "keyed": bool(_key()), "problem": None}


def run_sealer(stop: threading.Event) -> None:
    while not stop.wait(5):
        try:
            seal()
        except Exception:
            logger.exception("Audit sealing failed")
            time.sleep(30)
