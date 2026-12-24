"""Tests run against a temporary database and folders, with email, SMS and Gemini switched off."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(tempfile.mkdtemp(prefix="autojustice-tests-"))
os.environ.update({
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(WORK / 'test.db').as_posix()}", "UPLOAD_DIR": str(WORK / "uploads"), "FIR_OUTPUT_DIR": str(WORK / "reports"),
    "DATA_KEY": "test-data-key", "REQUIRE_PHONE": "auto",
    "SECRET_KEY": "test-key-that-is-long-enough-for-hs256", "DEFAULT_ADMIN_PASSWORD": "test-admin-password", "RATE_LIMIT_ENABLED": "false",
    "SMTP_ENABLED": "false", "BREVO_API_KEY": "", "SMS_ENABLED": "false", "GEMINI_ENABLED": "false", "GEMINI_API_KEY": "", "DEBUG": "false",
    "STATION_STATE": "Maharashtra", "DIGILOCKER_CLIENT_ID": "",
})
if sys.platform == "win32" and Path("C:/Program Files/Tesseract-OCR/tesseract.exe").exists():
    os.environ.setdefault("TESSERACT_PATH", "C:/Program Files/Tesseract-OCR/tesseract.exe")
os.chdir(WORK)      # so a developer's backend/.env is never read
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(scope="session")
def admin(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "test-admin-password"})
    assert r.status_code == 200, r.text
    first = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/reports/", headers=first).status_code == 403        # must choose a password first
    r = client.post("/api/auth/change-password", headers=first, json={"current_password": "test-admin-password", "new_password": "chosen-by-the-admin"})
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=first).status_code == 401         # the old session ended
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def verified():
    """Return a function giving a session token for a verified email address."""
    import time
    from routers import auth

    def make(email="ravi@example.com", channel="email"):
        token = f"token-{channel}-{email}"
        auth._otp_store[f"sess_{token}"] = {"channel": channel, "identifier": email, "expires_at": time.time() + 600}
        return token
    return make


@pytest.fixture
def confirm_identity():
    """Mark the person behind an address as confirmed, as an officer would have done earlier."""
    from database import SessionLocal
    from routers.citizen import get_or_create

    def confirm(email):
        with SessionLocal() as db:
            person = get_or_create(db, email)
            person.identity_status, person.identity_decided_by = "VERIFIED", "Test Officer"
            person.full_name = person.full_name or "Ravi Kumar"
            db.commit()
    return confirm


@pytest.fixture
def file_complaint(client, verified, confirm_identity):
    def submit(description, email="ravi@example.com", files=(), identity=True, **extra):
        if identity:
            confirm_identity(email)
        data = {"complainant_name": "Ravi Kumar", "incident_description": description, "otp_session_token": verified(email), "consent": "true", **extra}
        r = client.post("/api/reports/submit", data=data, files=[("evidence_files", f) for f in files])
        assert r.status_code == 200, r.text
        return r.json()
    return submit
