"""Identity checks, accounts, sign-in security, storage, audit sealing and linked cases."""
import io
import time

import pytest
from PIL import Image, ImageDraw

STORY = "On 12 March 2026 a caller posing as HDFC Bank took my OTP and Rs 45,000 was debited by UPI to {upi}. His number was {phone}."


def document(text=""):
    image = Image.new("RGB", (900, 500), "white")
    ImageDraw.Draw(image).text((40, 60), text or "ELECTION COMMISSION", fill="black", font_size=44)
    out = io.BytesIO()
    image.save(out, "PNG")
    return ("card.png", out.getvalue(), "image/png")


def citizen(receipt):
    return {"Authorization": f"Bearer {receipt['citizen_token']}"}


def send_document(client, receipt, number="ABC1234567", kind="voter_id", name="Asha Rao", file=None):
    return client.post("/api/citizen/identity", headers=citizen(receipt), files={"document": file or document()},
                       data={"kind": kind, "number": number, "full_name": name, "consent": "true"})


def test_complaint_is_registered_only_after_identity_is_confirmed(client, admin, file_complaint):
    receipt = file_complaint(STORY.format(upi="wait@ybl", phone="9876500001"), email="asha@example.com", identity=False, complainant_name="Asha Rao")
    assert receipt["outstanding"] == ["identity"]
    url = f"/api/reports/{receipt['id']}"
    before = client.get(url, headers=admin).json()
    assert before["registered_at"] is None and before["status"] == "TRIAGED"
    assert receipt["id"] not in [r["id"] for r in client.get("/api/reports/?limit=200", headers=admin).json()]
    assert receipt["id"] in [r["id"] for r in client.get("/api/reports/?view=awaiting&limit=200", headers=admin).json()]
    public = client.get("/api/dashboard/live-stats").json()["total_reports"]
    for status in ("COMPLAINT_REGISTERED", "UNDER_INVESTIGATION"):
        assert client.patch(f"/api/cases/{receipt['id']}/status", headers=admin, json={"status": status}).status_code == 409

    assert send_document(client, receipt, file=document("ASHA RAO ABC1234567")).status_code == 200
    assert send_document(client, receipt).status_code == 409                                      # one at a time
    waiting = next(p for p in client.get("/api/admin/identity", headers=admin).json() if p["email"] == "asha@example.com")
    assert waiting["last4"] == "4567" and "ABC1234567" not in str(waiting)
    assert client.get(f"/api/admin/identity/{waiting['id']}/document", headers=admin).content.startswith(b"\x89PNG")
    r = client.post(f"/api/admin/identity/{waiting['id']}/decision", headers=admin, json={"approve": True})
    assert r.json() == {"registered": 1, "outstanding": []}
    after = client.get(url, headers=admin).json()
    assert after["registered_at"] and after["due_at"] and after["status"] == "COMPLAINT_REGISTERED" and after["fir_path"]
    assert after["complainant"]["identity"] == "VERIFIED"
    assert client.get("/api/dashboard/live-stats").json()["total_reports"] == public + 1
    # The image is gone, and later complaints are registered at once.
    from database import SessionLocal
    from models.db_models import Citizen
    with SessionLocal() as db:
        assert db.get(Citizen, waiting["id"]).identity_file is None
    again = file_complaint("I paid Rs 9,000 on 4 April 2026 to a seller on OLX who then blocked me. Number 9811100001.", email="asha@example.com", identity=False)
    assert again["outstanding"] == [] and client.get(f"/api/reports/{again['id']}", headers=admin).json()["registered_at"]


def test_refused_document_can_be_sent_again(client, admin, file_complaint):
    receipt = file_complaint(STORY.format(upi="again@ybl", phone="9876500002"), email="refused@example.com", identity=False)
    assert send_document(client, receipt, number="XYZ1234567").status_code == 200
    person = next(p for p in client.get("/api/admin/identity", headers=admin).json() if p["email"] == "refused@example.com")
    url = f"/api/admin/identity/{person['id']}/decision"
    assert client.post(url, headers=admin, json={"approve": False}).status_code == 400              # a reason is required
    assert client.post(url, headers=admin, json={"approve": False, "note": "The photo is blurred"}).status_code == 200
    me = client.get("/api/citizen/me", headers=citizen(receipt)).json()
    assert me["identity"]["status"] == "REJECTED" and me["identity"]["note"] == "The photo is blurred"
    assert send_document(client, receipt, number="XYZ1234567").status_code == 200


def test_document_numbers_are_checked_and_aadhaar_is_refused(client, file_complaint):
    receipt = file_complaint(STORY.format(upi="num@ybl", phone="9876500003"), email="numbers@example.com", identity=False)
    assert "Aadhaar" in send_document(client, receipt, number="2345 6789 0123").json()["detail"]
    assert send_document(client, receipt, number="12").status_code == 400
    assert send_document(client, receipt, file=("x.png", b"not an image", "image/png")).status_code == 400


def test_same_document_on_two_accounts_needs_a_recorded_reason(client, admin, file_complaint):
    for email in ("one@example.com", "two@example.com"):
        receipt = file_complaint(STORY.format(upi=f"{email[:3]}@ybl", phone="9876500004"), email=email, identity=False)
        assert send_document(client, receipt, number="DUP1234567").status_code == 200
    second = next(p for p in client.get("/api/admin/identity", headers=admin).json() if p["email"] == "two@example.com")
    assert second["checks"]["used_by_others"] == 1
    assert client.post(f"/api/admin/identity/{second['id']}/decision", headers=admin, json={"approve": True}).status_code == 400


def test_urgent_cases_are_visible_before_the_identity_check(client, admin, file_complaint):
    receipt = file_complaint("A man on Instagram is threatening to kill my 13 year old daughter and demands her nude photos. His number is 9876500005.",
                             email="urgent@example.com", identity=False)
    row = next(r for r in client.get("/api/reports/?limit=200", headers=admin).json() if r["id"] == receipt["id"])
    assert row["risk_level"] == "HIGH" and row["registered"] is False and row["due_at"]
    assert client.patch(f"/api/cases/{receipt['id']}/status", headers=admin, json={"status": "UNDER_INVESTIGATION"}).status_code == 200


def test_identity_confirmed_in_person(client, admin, file_complaint):
    receipt = file_complaint(STORY.format(upi="walkin@ybl", phone="9876500006"), email="walkin@example.com", identity=False)
    url = f"/api/admin/cases/{receipt['id']}/confirm-in-person"
    assert client.post(url, headers=admin, json={"approve": True}).status_code == 400
    assert client.post(url, headers=admin, json={"approve": True, "note": "Saw driving licence"}).status_code == 200
    assert client.get(f"/api/reports/{receipt['id']}", headers=admin).json()["registered_at"]


def test_phone_is_required_when_sms_works(client, admin, file_complaint, verified, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "sms_enabled", True)
    receipt = file_complaint(STORY.format(upi="phone@ybl", phone="9876500007"), email="phone@example.com")
    assert receipt["outstanding"] == ["phone"]
    r = client.post("/api/citizen/phone", headers=citizen(receipt), json={"phone_token": verified("9812300000", "sms")})
    assert r.status_code == 200
    c = client.get(f"/api/reports/{receipt['id']}", headers=admin).json()
    assert c["registered_at"] and c["complainant_phone"] == "9812300000" and c["complainant"]["phone_verified"]


def test_account_shows_only_own_complaints(client, admin, file_complaint, verified):
    mine = file_complaint(STORY.format(upi="mine@ybl", phone="9876500008"), email="mine@example.com")
    other = file_complaint(STORY.format(upi="other@ybl", phone="9876500009"), email="other@example.com")
    token = client.post("/api/citizen/session", json={"email_token": verified("mine@example.com")}).json()["token"]
    me = {"Authorization": f"Bearer {token}"}
    assert [c["id"] for c in client.get("/api/citizen/complaints", headers=me).json()] == [mine["id"]]
    for method, path in (("get", ""), ("get", "/acknowledgement"), ("post", "/messages")):
        extra = {"json": {"body": "hello there"}} if method == "post" else {}
        assert getattr(client, method)(f"/api/citizen/complaints/{other['id']}{path}", headers=me, **extra).status_code == 404
    seen = client.get(f"/api/citizen/complaints/{mine['id']}", headers=me).json()
    assert not {"risk_level", "fake_flags", "ai_summary", "crime_category"} & set(seen)             # no internal assessment
    assert client.get("/api/reports/", headers=me).status_code == 401                               # not an officer
    assert client.get("/api/citizen/me", headers=admin).status_code == 401
    assert client.get(f"/api/citizen/complaints/{mine['id']}/acknowledgement", headers=me).content.startswith(b"%PDF")
    client.post("/api/citizen/sign-out-everywhere", headers=me)
    assert client.get("/api/citizen/me", headers=me).status_code == 401


def test_messages_and_later_evidence(client, admin, file_complaint, monkeypatch):
    from services.followup_email_service import followup_service
    notices = []
    monkeypatch.setattr(followup_service, "_send", lambda to, subject, html: notices.append((to, subject, html)) or True)
    receipt = file_complaint(STORY.format(upi="talk@ybl", phone="9876500010"), email="talk@example.com")
    officer_url, citizen_url = f"/api/cases/{receipt['id']}/messages", f"/api/citizen/complaints/{receipt['id']}"
    notices.clear()
    assert client.post(officer_url, headers=admin, json={"body": "Please send the bank statement for March."}).status_code == 200
    assert len(notices) == 1 and "bank statement" not in notices[0][2]                              # the email does not carry the message
    assert client.get("/api/citizen/complaints", headers=citizen(receipt)).json()[0]["unread"] == 1
    assert client.get(citizen_url, headers=citizen(receipt)).json()["messages"][-1]["body"].startswith("Please send")
    assert client.post(f"{citizen_url}/messages", headers=citizen(receipt), json={"body": "Attached now."}).status_code == 200
    row = lambda: next(r for r in client.get("/api/reports/?limit=200", headers=admin).json() if r["id"] == receipt["id"])
    assert row()["unread_messages"] == 1 and row()["responded"]
    assert client.get(officer_url, headers=admin).json()["messages"][-1]["from_citizen"]
    assert row()["unread_messages"] == 0

    r = client.post(f"{citizen_url}/evidence", headers=citizen(receipt), files=[("files", ("note.txt", b"He also used 9876599999 and second@okaxis", "text/plain")),
                                                                                  ("files", ("bad.exe", b"MZ", "application/octet-stream"))])
    assert r.json()["accepted"] in (0, 1) and any("bad.exe" in p for p in r.json()["rejected"])
    client.patch(f"/api/cases/{receipt['id']}/status", headers=admin, json={"status": "CLOSED", "reason": "Resolved with the bank"})
    assert client.post(f"{citizen_url}/messages", headers=citizen(receipt), json={"body": "One more thing"}).status_code == 409


def test_cases_naming_the_same_suspect_are_linked(client, admin, file_complaint):
    a = file_complaint("On 2 May 2026 I sent Rs 5,000 to ringleader@ybl for a rented flat that does not exist. He called from 9876511111.", email="link1@example.com")
    b = file_complaint("A man selling concert tickets took Rs 3,200 on 9 May 2026 through ringleader@ybl and stopped replying to me.", email="link2@example.com")
    linked = client.get(f"/api/cases/{a['id']}/linked", headers=admin).json()
    assert [(c["id"], c["shared"]) for c in linked] == [(b["id"], ["ringleader@ybl"])]
    row = next(r for r in client.get("/api/admin/repeated-leads", headers=admin).json() if r["value"] == "ringleader@ybl")
    assert row["cases"] == 2 and row["reported_loss"] == 8200


def test_deadlines(client, admin, file_complaint):
    from datetime import datetime, timedelta
    from database import SessionLocal
    from models.db_models import Report
    receipt = file_complaint(STORY.format(upi="late@ybl", phone="9876500011"), email="late@example.com")
    with SessionLocal() as db:
        db.get(Report, receipt["id"]).due_at = datetime.utcnow() - timedelta(hours=1)
        db.commit()
    ids = lambda: [r["id"] for r in client.get("/api/reports/?overdue=true&limit=200", headers=admin).json()]
    assert receipt["id"] in ids()
    client.patch(f"/api/cases/{receipt['id']}/status", headers=admin, json={"status": "UNDER_INVESTIGATION"})
    assert receipt["id"] not in ids()


# --- Officer accounts ---------------------------------------------------------

@pytest.fixture
def officer(client, admin):
    """A new officer who has chosen a password."""
    def make(username):
        r = client.post("/api/auth/officers", headers=admin, json={"username": username, "full_name": username.title(), "password": "first-password"})
        assert r.status_code == 200, r.text
        token = client.post("/api/auth/login", json={"username": username, "password": "first-password"}).json()["access_token"]
        r = client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {token}"}, json={"current_password": "first-password", "new_password": "second-password"})
        return r_id(client, admin, username), {"Authorization": f"Bearer {r.json()['access_token']}"}
    return make


def r_id(client, admin, username):
    return next(o["id"] for o in client.get("/api/auth/officers", headers=admin).json() if o["username"] == username)


def test_accounts_lock_after_failed_attempts(client, admin, officer):
    officer("locked")
    wrong = {"username": "locked", "password": "not-the-password"}
    replies = {client.post("/api/auth/login", json=wrong).json()["detail"] for _ in range(5)}
    replies.add(client.post("/api/auth/login", json={"username": "locked", "password": "second-password"}).json()["detail"])
    replies.add(client.post("/api/auth/login", json={"username": "nobody", "password": "second-password"}).json()["detail"])
    assert len(replies) == 1            # the reply does not reveal which accounts exist or are locked


def test_two_step_sign_in(client, admin, officer):
    from services import totp
    _, me = officer("twostep")
    assert client.post("/api/auth/two-step/start", headers=me, json={"password": "wrong"}).status_code == 400
    setup = client.post("/api/auth/two-step/start", headers=me, json={"password": "second-password"}).json()
    assert setup["qr"].startswith("<svg")
    now = int(time.time()) // 30
    assert client.post("/api/auth/two-step/confirm", headers=me, json={"code": "000000" if totp.code_at(setup["secret"], now) != "000000" else "111111"}).status_code == 400
    codes = client.post("/api/auth/two-step/confirm", headers=me, json={"code": totp.code_at(setup["secret"], now)}).json()["recovery_codes"]
    body = {"username": "twostep", "password": "second-password"}
    r = client.post("/api/auth/login", json=body).json()
    assert r["code_required"] and r["access_token"] is None
    assert client.post("/api/auth/login", json={**body, "code": totp.code_at(setup["secret"], now)}).status_code == 401      # already used
    assert client.post("/api/auth/login", json={**body, "code": totp.code_at(setup["secret"], now + 1)}).status_code == 200
    assert client.post("/api/auth/login", json={**body, "code": codes[0]}).status_code == 200
    assert client.post("/api/auth/login", json={**body, "code": codes[0]}).status_code == 401


def test_totp_matches_the_published_test_values():
    from services import totp
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert [totp.code_at(secret, t // 30) for t in (59, 1111111109, 20000000000)] == ["287082", "081804", "353130"]


def test_reset_and_deactivation_end_sessions(client, admin, officer):
    officer_id, me = officer("resetme")
    assert client.get("/api/reports/", headers=me).status_code == 200
    password = client.post(f"/api/auth/officers/{officer_id}/reset", headers=admin).json()["temporary_password"]
    assert client.get("/api/reports/", headers=me).status_code == 401
    token = client.post("/api/auth/login", json={"username": "resetme", "password": password}).json()["access_token"]
    assert client.get("/api/reports/", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    client.put(f"/api/auth/officers/{officer_id}/deactivate", headers=admin)
    client.put(f"/api/auth/officers/{officer_id}/reactivate", headers=admin)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# --- Settings -----------------------------------------------------------------

def test_settings_take_effect_and_are_checked(client, admin, officer, file_complaint):
    _, me = officer("settings")
    assert client.put("/api/admin/settings", headers=me, json={"station_name": "Other"}).status_code == 403
    for bad in ({"unknown": 1}, {"high_loss": 10}, {"respond_high_hours": 0}, {"station_state": "Atlantis"}, {"identity_documents": []},
                {"provisions": {"Financial Crime": ["IT Act 2000 s.66A"]}}):
        assert client.put("/api/admin/settings", headers=admin, json=bad).status_code == 400, bad
    original = {f["key"]: f["value"] for f in client.get("/api/admin/settings", headers=admin).json()["fields"]}
    try:
        r = client.put("/api/admin/settings", headers=admin, json={"high_loss": 5000, "medium_loss": 1000, "station_phone": "0177 262 0331", "helpline_number": "1931"})
        assert r.json()["changed"] == ["helpline_number", "high_loss", "station_phone"]
        c = file_complaint(STORY.format(upi="limit@ybl", phone="9876500012"), email="limit@example.com")
        assert client.get(f"/api/reports/{c['id']}", headers=admin).json()["risk_level"] == "HIGH"
        page = client.get("/").text
        assert "1931" in page and "0177 262 0331" in page
    finally:
        assert client.put("/api/admin/settings", headers=admin, json=original).status_code == 200


# --- Storage and audit --------------------------------------------------------

@pytest.mark.parametrize("place", ["disk", "database"])
def test_files_are_encrypted_and_survive_in_both_stores(client, admin, file_complaint, monkeypatch, place):
    from config import UPLOAD_PATH, settings
    from database import SessionLocal
    from models.db_models import EvidenceFile, StoredFile
    monkeypatch.setattr(settings, "evidence_store", place)
    name, content, kind = document("CHAT WITH SUSPECT")
    receipt = file_complaint(STORY.format(upi=f"{place}@ybl", phone="9876500013"), email=f"{place}@example.com", files=[(name, content, kind)])
    with SessionLocal() as db:
        item = db.query(EvidenceFile).filter(EvidenceFile.report_id == receipt["id"]).one()
        row = db.get(StoredFile, item.stored_filename)
        raw = row.data if place == "database" else (UPLOAD_PATH / item.stored_filename).read_bytes()
        assert (row is not None) == (place == "database") and not raw.startswith(b"\x89PNG")
        evidence_id = item.id
    assert client.get(f"/api/reports/{receipt['id']}/evidence/{evidence_id}", headers=admin).content == content
    assert client.get(f"/api/reports/{receipt['id']}/verify-integrity", headers=admin).json()["all_intact"]


def test_changing_the_audit_log_is_detected(client, admin):
    from database import SessionLocal
    from models.db_models import AuditLog
    result = client.post("/api/admin/audit/verify", headers=admin).json()
    assert result["intact"] and result["checked"] > 10 and result["keyed"]
    with SessionLocal() as db:
        entry = db.query(AuditLog).filter(AuditLog.seq == 5).one()
        actor, entry.actor = entry.actor, "someone-else"
        db.commit()
        assert client.post("/api/admin/audit/verify", headers=admin).json()["problem"].startswith("Entry 5 was changed")
        entry.actor = actor
        db.commit()
    assert client.post("/api/admin/audit/verify", headers=admin).json()["intact"]
