"""
Private file storage for evidence and identity documents.

Files go to disk, or into the database on hosts whose disk is erased at restart.
With DATA_KEY set they are encrypted (AES-256-GCM) and can only be read with it.
"""
import hashlib
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import UPLOAD_PATH, settings
from database import SessionLocal
from models.db_models import StoredFile

_MAGIC = b"AJE1"


def uses_database() -> bool:
    if settings.evidence_store in ("disk", "database"):
        return settings.evidence_store == "database"
    return bool(os.environ.get("SPACE_ID") or os.environ.get("RENDER")) or UPLOAD_PATH.as_posix().startswith("/tmp")


def is_permanent() -> bool:
    """False when a restart would erase the files."""
    if not uses_database():
        return not (os.environ.get("SPACE_ID") or os.environ.get("RENDER")) or UPLOAD_PATH.as_posix().startswith(("/data", "/var/data"))
    return not settings.database_url.startswith("sqlite") or not os.environ.get("SPACE_ID")


def _key() -> Optional[bytes]:
    return hashlib.sha256(settings.data_key.encode()).digest() if settings.data_key else None


def _seal(name: str, data: bytes) -> bytes:
    key = _key()
    if not key:
        return data
    nonce = os.urandom(12)
    return _MAGIC + nonce + AESGCM(key).encrypt(nonce, data, name.encode())


def _open(name: str, payload: bytes) -> bytes:
    if not payload.startswith(_MAGIC):
        return payload
    key = _key()
    if not key:
        raise PermissionError("This file is encrypted and DATA_KEY is not set")
    return AESGCM(key).decrypt(payload[4:16], payload[16:], name.encode())


def save(name: str, data: bytes, db=None) -> None:
    """Store a file. Given a session, a database copy is part of that transaction."""
    payload = _seal(name, data)
    if uses_database() and db is not None:
        db.add(StoredFile(name=name, data=payload))
    elif uses_database():
        with SessionLocal() as db:
            db.merge(StoredFile(name=name, data=payload))
            db.commit()
    else:
        (UPLOAD_PATH / name).write_bytes(payload)


def load(name: str) -> Optional[bytes]:
    """Original bytes, or None if the file is not in either store."""
    path = UPLOAD_PATH / Path(name).name
    if path.exists():
        return _open(name, path.read_bytes())
    with SessionLocal() as db:
        row = db.get(StoredFile, name)
        return _open(name, row.data) if row else None


def delete(name: str) -> None:
    (UPLOAD_PATH / Path(name).name).unlink(missing_ok=True)
    with SessionLocal() as db:
        row = db.get(StoredFile, name)
        if row:
            db.delete(row)
            db.commit()


@contextmanager
def as_file(name: str) -> Iterator[Optional[Path]]:
    """A temporary readable copy, for tools that need a path. Removed afterwards."""
    data = load(name)
    if data is None:
        yield None
        return
    handle, temporary = tempfile.mkstemp(suffix=Path(name).suffix)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        yield Path(temporary)
    finally:
        Path(temporary).unlink(missing_ok=True)
