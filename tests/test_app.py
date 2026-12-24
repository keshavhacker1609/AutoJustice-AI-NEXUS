import io
import re

import pytest
from PIL import Image, PngImagePlugin

FRAUD = "On 12 March 2026 a caller posing as HDFC Bank took my OTP and Rs 45,000 was debited by UPI to fraud@ybl. His number was 9876501234."


def case(client, admin, receipt):
    r = client.get(f"/api/reports/{receipt['id']}", headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def test_genuine_complaint_end_to_end(client, admin, file_complaint):
    receipt = file_complaint(FRAUD, complainant_phone="9812345678", incident_location="Pune")
    assert set(receipt) == {"id", "case_number", "created_at", "status", "content_hash", "files_accepted", "files_rejected", "access_token", "citizen_token", "outstanding"}
    c = case(client, admin, receipt)
    assert (c["crime_category"], c["risk_level"], c["fake_recommendation"]) == ("Financial Crime", "MEDIUM", "GENUINE")
    assert not c["is_flagged_fake"] and not any("Identical" in f for f in c["fake_flags"])       # not a duplicate of itself
    assert c["bns_sections"] and c["fir_path"] and c["status"] == "COMPLAINT_REGISTERED"
    assert c["digilocker_verified"] is False                                                      # email is not identity proof
    pdf = client.get(f"/api/reports/{c['id']}/fir/download", headers=admin)
    assert pdf.content.startswith(b"%PDF")


def test_report_without_phone_and_with_markup_still_gets_a_pdf(client, admin, file_complaint):
    c = case(client, admin, file_complaint(FRAUD + " Sender was <b VM-HDFC> & co. मदद करें", email="nophone@example.com"))
    assert c["fir_path"] and c["complainant_phone"] is None


def test_duplicate_is_flagged_only_the_second_time(client, admin, file_complaint):
    text = "I paid Rs 7,000 on 3 April 2026 to a seller on OLX who then blocked me. Number 9811111111."
    first = case(client, admin, file_complaint(text, email="dup@example.com"))
    second = case(client, admin, file_complaint(text, email="dup@example.com"))
    assert first["fake_recommendation"] == "GENUINE"
    assert second["fake_recommendation"] == "REVIEW" and any(first["case_number"] in f for f in second["fake_flags"])


def test_public_tracking_has_no_personal_data(client, file_complaint):
    receipt = file_complaint(FRAUD, email="private@example.com", complainant_phone="9800000001")
    body = client.get(f"/api/reports/track/{receipt['case_number']}").text
    for secret in ("Ravi", "private@", "9800000001", "HDFC", "testclient", "risk", "authenticity"):
        assert secret not in body


def test_acknowledgement_needs_the_receipt_token(client, file_complaint):
    a, b = file_complaint(FRAUD + " One.", email="a@example.com"), file_complaint(FRAUD + " Two.", email="b@example.com")
    url = f"/api/reports/track/{a['case_number']}/acknowledgement"
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"X-Case-Token": b["access_token"]}).status_code == 403
    assert client.get(url, headers={"X-Case-Token": a["access_token"]}).content.startswith(b"%PDF")
    assert client.get(f"/api/reports/{a['id']}", headers={"Authorization": f"Bearer {a['access_token']}"}).status_code == 401


def test_verified_email_is_the_one_stored(client, admin, file_complaint):
    c = case(client, admin, file_complaint(FRAUD + " Three.", email="real@example.com", complainant_email="someone.else@example.com"))
    assert c["complainant_email"] == "real@example.com"


def test_submission_needs_verification(client, verified):
    data = {"complainant_name": "Ravi", "incident_description": FRAUD, "consent": "true"}
    assert client.post("/api/reports/submit", data={**data, "consent": "false", "otp_session_token": verified("c@example.com")}).status_code == 400
    assert client.post("/api/reports/submit", data={**data, "otp_session_token": "wrong"}).status_code == 401
    assert client.post("/api/reports/submit", data={**data, "otp_session_token": verified("9812345678", "sms")}).status_code == 401


def test_bad_files_are_listed_and_good_files_kept(client, admin, file_complaint):
    receipt = file_complaint(FRAUD + " Four.", files=[("chat.txt", b"Paid Rs 45,000 to fraud@ybl", "text/plain"), ("virus.jpg", b"MZ\x90", "image/jpeg")])
    assert receipt["files_accepted"] == ["chat.txt"] and "virus.jpg" in receipt["files_rejected"][0]
    c = case(client, admin, receipt)
    assert any("same amount" in f for f in c["fake_flags"])
    item = c["evidence_files"][0]
    assert client.get(f"/api/reports/{c['id']}/evidence/{item['id']}", headers=admin).content == b"Paid Rs 45,000 to fraud@ybl"
    assert client.get(f"/api/reports/{c['id']}/evidence/{item['id']}").status_code == 401
    assert client.get(f"/api/reports/{c['id']}/verify-integrity", headers=admin).json()["all_intact"]


def test_changed_evidence_is_detected(client, admin, file_complaint):
    from config import UPLOAD_PATH
    from database import SessionLocal
    from models.db_models import EvidenceFile
    receipt = file_complaint(FRAUD + " Five.", files=[("a.txt", b"original", "text/plain")])
    with SessionLocal() as db:
        stored = db.query(EvidenceFile).filter(EvidenceFile.report_id == receipt["id"]).one().stored_filename
    (UPLOAD_PATH / stored).write_bytes(b"changed")
    assert client.get(f"/api/reports/{receipt['id']}/verify-integrity", headers=admin).json()["results"][0]["status"] == "TAMPERED"


def generated_png():
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", "receipt, Steps: 30, Sampler: Euler a")
    buffer = io.BytesIO()
    Image.new("RGB", (400, 400), "navy").save(buffer, "PNG", pnginfo=info)
    return ("proof.png", buffer.getvalue(), "image/png")


def test_generated_evidence_is_held_back(client, admin, file_complaint):
    c = case(client, admin, file_complaint(FRAUD + " Six.", files=[generated_png()]))
    assert c["is_flagged_fake"] and c["fake_recommendation"] == "REJECT" and not c["fir_path"] and c["bns_sections"] == []


def test_deepfake_victim_is_not_accused(client, admin, file_complaint):
    text = "Someone is blackmailing me with a fake nude image of me made by AI and wants Rs 20,000. It came on Telegram from 9833333333 on 2 March 2026."
    c = case(client, admin, file_complaint(text, email="victim@example.com", files=[generated_png()]))
    assert not c["is_flagged_fake"] and c["risk_level"] == "HIGH" and c["crime_category"] == "Extortion"


def test_vague_complaints_do_not_harm_standing(client, admin, file_complaint):
    for i in range(6):
        c = case(client, admin, file_complaint(f"I was cheated online by a seller {i}", email="vague@example.com"))
    assert c["reporter_trust_score"] == 0.70
    file_complaint("I was cheated online by a seller again", email="vague@example.com")


def test_case_workflow(client, admin, file_complaint):
    cid = file_complaint(FRAUD + " Seven.", email="flow@example.com", incident_location="Jaipur")["id"]
    base = f"/api/cases/{cid}"
    me = client.get("/api/auth/me", headers=admin).json()
    assert client.post(f"{base}/assign", headers=admin, json={"officer_id": me["id"]}).status_code == 200
    assert client.post(f"{base}/priority", headers=admin).json()["is_priority"] is True
    assert client.get(f"/api/reports/{cid}", headers=admin).json()["is_priority"] is True          # saved, not just echoed
    assert client.get("/api/reports/", headers=admin).json()[0]["id"] == cid
    assert client.patch(f"{base}/status", headers=admin, json={"status": "UNDER_INVESTIGATION"}).status_code == 200
    assert client.patch(f"{base}/status", headers=admin, json={"status": "NONSENSE"}).status_code == 422
    assert client.patch(f"{base}/status", headers=admin, json={"status": "CLOSED"}).status_code == 400
    assert client.patch(f"{base}/status", headers=admin, json={"status": "CLOSED", "reason": "abc"}).status_code == 400
    client.post(f"{base}/notes", headers=admin, json={"note_text": "Internal thought", "is_internal": True})
    client.post(f"{base}/notes", headers=admin, json={"note_text": "Please bring your bank statement", "is_internal": False})
    number = client.get(f"/api/reports/{cid}", headers=admin).json()["case_number"]
    tracking = client.get(f"/api/reports/track/{number}").json()
    assert tracking["officer_assigned"] and [n["text"] for n in tracking["public_notes"]] == ["Please bring your bank statement"]
    assert client.get(f"{base}/notes").status_code == 401
    place = client.get(f"{base}/jurisdiction", headers=admin).json()
    assert place["detected_state"] == "Rajasthan" and place["requires_forwarding"]
    assert client.post(f"{base}/forward", headers=admin, params={"target_state": "Narnia"}).status_code == 400
    assert client.post(f"{base}/forward", headers=admin, params={"target_state": "Rajasthan", "reason": "Incident there"}).status_code == 200
    assert client.patch(f"{base}/status", headers=admin, json={"status": "TRIAGED"}).status_code == 409


def test_officer_finding_changes_standing_and_can_be_reversed(client, admin, file_complaint):
    cid = file_complaint(FRAUD + " Eight.", email="finding@example.com")["id"]
    assert client.post(f"/api/cases/{cid}/flag-fake", headers=admin).status_code == 422                # a reason is required
    assert client.post(f"/api/cases/{cid}/flag-fake", headers=admin, params={"reason": "Bank confirms no transaction"}).status_code == 200
    from database import SessionLocal
    from models.db_models import Report

    def standing():
        with SessionLocal() as db:
            p = db.get(Report, cid).reporter_profile
            return p.fake_flagged_count, p.genuine_count or 0, p.trust_score
    assert standing()[0] == 1 and standing()[2] < 0.70
    assert client.post(f"/api/cases/{cid}/unflag-fake", headers=admin).status_code == 200
    assert standing()[:2] == (0, 1) and standing()[2] > 0.70
    assert client.get(f"/api/reports/{cid}", headers=admin).json()["status"] == "TRIAGED"


def test_read_only_officer(client, admin, file_complaint):
    body = {"username": "viewer", "full_name": "View Only", "password": "viewer-password", "role": "read_only"}
    assert client.post("/api/auth/officers", headers=admin, json=body).status_code == 200
    assert client.post("/api/auth/officers", headers=admin, json={**body, "username": "x1y", "role": "superuser"}).status_code == 422
    token = client.post("/api/auth/login", json={"username": "viewer", "password": "viewer-password"}).json()["access_token"]
    first = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/auth/change-password", headers=first, json={"current_password": "wrong", "new_password": "another-password"}).status_code == 400
    token = client.post("/api/auth/change-password", headers=first, json={"current_password": "viewer-password", "new_password": "another-password"}).json()["access_token"]
    viewer = {"Authorization": f"Bearer {token}"}
    cid = file_complaint(FRAUD + " Nine.", email="ro@example.com")["id"]
    assert client.get(f"/api/reports/{cid}", headers=viewer).status_code == 200
    assert client.patch(f"/api/cases/{cid}/status", headers=viewer, json={"status": "UNDER_INVESTIGATION"}).status_code == 403
    assert client.post(f"/api/reports/{cid}/generate-fir", headers=viewer).status_code == 403
    assert client.post("/api/auth/officers", headers=viewer, json=body).status_code == 403
    assert client.post("/api/auth/login", json={"username": "viewer", "password": "viewer-password"}).status_code == 401


def test_every_officer_endpoint_needs_sign_in(client):
    import main
    public = {"/api/health", "/api/auth/login", "/api/auth/send-otp", "/api/auth/verify-otp", "/api/reports/submit", "/api/reports/validate-evidence",
              "/api/citizen/session", "/api/reports/track/{case_number}", "/api/reports/track/{case_number}/acknowledgement", "/api/dashboard/live-stats"}
    checked = 0
    for route in main.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path in public or path.startswith("/api/digilocker") or path in ("/api/docs", "/api/redoc"):
            continue
        for method in route.methods - {"HEAD", "OPTIONS"}:
            r = client.request(method, re.sub(r"\{\w+\}", "x", path))
            assert r.status_code == 401, f"{method} {path} returned {r.status_code}"
            checked += 1
    assert checked >= 20


def test_verification_codes(client, monkeypatch):
    from routers import auth
    from services import mailer
    monkeypatch.setattr(auth.settings, "smtp_enabled", True)
    monkeypatch.setattr(mailer, "send", lambda *a: (True, ""))
    assert client.post("/api/auth/send-otp", json={"email": "bad"}).status_code == 400
    assert client.post("/api/auth/send-otp", json={"email": "New@Example.com"}).status_code == 200
    assert client.post("/api/auth/send-otp", json={"email": "new@example.com"}).status_code == 429
    code = auth._otp_store["new@example.com"]["otp"]
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/auth/verify-otp", json={"email": "new@example.com", "otp": wrong}).status_code == 400
    token = client.post("/api/auth/verify-otp", json={"email": "new@example.com", "otp": code}).json()["session_token"]
    assert auth.verified_contact(token, "email") == "new@example.com" and auth.verified_contact(token, "sms") is None
    assert client.post("/api/auth/verify-otp", json={"email": "new@example.com", "otp": code}).status_code == 400     # single use


def test_resend_falls_back_to_its_shared_sender(monkeypatch):
    from types import SimpleNamespace
    from services import mailer
    monkeypatch.setattr(mailer, "settings", SimpleNamespace(
        mail_enabled=True, brevo_api_key="", smtp_host="smtp.resend.com", smtp_from_email="me@gmail.com", smtp_username="x", smtp_password="k", app_name="App"))
    senders = []

    def post(url, json, **kwargs):
        senders.append(json["from"])
        return SimpleNamespace(status_code=403 if "gmail" in json["from"] else 200)
    monkeypatch.setattr(mailer.httpx, "post", post)
    assert mailer.send("a@example.com", "s", "h") == (True, "")
    assert senders == ["App <me@gmail.com>", "App <onboarding@resend.dev>"]


def test_mail_failure_is_explained_to_administrators_only(client, admin, monkeypatch):
    from types import SimpleNamespace
    from services import mailer
    monkeypatch.setattr(mailer, "last_attempt", {"ok": None, "reason": ""})
    monkeypatch.setattr(mailer.settings, "smtp_enabled", True)
    monkeypatch.setattr(mailer.settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(mailer.httpx, "post", lambda *a, **k: SimpleNamespace(status_code=403, json=lambda: {"message": "You can only send testing emails to your own address"}))
    assert client.put("/api/auth/me/email", headers=admin, json={"email": "chief@example.com"}).status_code == 200
    result = client.post("/api/auth/test-email", headers=admin).json()
    assert not result["sent"] and "only send testing emails" in result["reason"]
    public = client.post("/api/auth/send-otp", json={"email": "someone@example.com"})
    assert public.status_code == 503 and "testing emails" not in public.text and "not a problem with your address" in public.text
    assert 'id="mailNotice"' in client.get("/file").text


def fake_brevo(monkeypatch, senders, sent, status=201, message=""):
    from types import SimpleNamespace
    from services import mailer
    monkeypatch.setattr(mailer, "_sender_cache", "")
    monkeypatch.setattr(mailer.settings, "brevo_api_key", " xkeysib-test ")
    monkeypatch.setattr(mailer.httpx, "get", lambda url, headers, **k: SimpleNamespace(status_code=200, json=lambda: {"senders": senders}))

    def post(url, headers, json, **k):
        sent.append((headers["api-key"], json["sender"]["email"], json["to"][0]["email"]))
        return SimpleNamespace(status_code=status, json=lambda: {"message": message})
    monkeypatch.setattr(mailer.httpx, "post", post)
    return mailer


def test_brevo_key_alone_is_enough_and_uses_a_confirmed_sender(client, monkeypatch):
    sent = []
    fake_brevo(monkeypatch, [{"email": "old@example.com", "active": False}, {"email": "Station@example.com", "active": True}], sent)
    assert client.post("/api/auth/send-otp", json={"email": "anyone@elsewhere.org"}).status_code == 200
    assert sent == [("xkeysib-test", "station@example.com", "anyone@elsewhere.org")]
    assert 'id="mailNotice"' not in client.get("/file").text


@pytest.mark.parametrize("status,message,expected", [
    (401, "We have detected you are using an unrecognised IP address 1.2.3.4", "Authorized IPs"), (401, "Key not found", "xkeysib-"),
    (400, "Sending has been rejected because the sender you used x@y.z is not valid", "Senders")])
def test_brevo_failures_come_with_instructions(monkeypatch, status, message, expected):
    mailer = fake_brevo(monkeypatch, [{"email": "a@b.co", "active": True}], [], status, message)
    ok, reason = mailer.send("x@example.com", "s", "h")
    assert not ok and expected in mailer.advice(reason)


def test_brevo_without_a_confirmed_sender(monkeypatch):
    mailer = fake_brevo(monkeypatch, [], [])
    ok, reason = mailer.send("x@example.com", "s", "h")
    assert not ok and "confirmation link" in mailer.advice(reason)


def test_reported_type_settles_unclear_wording_and_only_raises_priority(client, admin, file_complaint):
    unclear = "It has been going on for some weeks now and I really do not know whom to turn to about it."
    child = case(client, admin, file_complaint(unclear, email="t1@example.com", incident_type="child"))
    assert (child["crime_category"], child["risk_level"]) == ("Child Safety", "HIGH")
    clear = case(client, admin, file_complaint(FRAUD + " Typed.", email="t2@example.com", incident_type="identity"))
    assert (clear["crime_category"], clear["risk_level"]) == ("Financial Crime", "MEDIUM")
    odd = case(client, admin, file_complaint(FRAUD + " Odd.", email="t3@example.com", incident_type="<script>"))
    assert odd["crime_category"] == "Financial Crime"


def test_codes_are_not_accepted_without_a_mail_service(client):
    assert client.post("/api/auth/send-otp", json={"email": "x@example.com"}).status_code == 503


def test_digilocker_simulation_is_off_in_production(client):
    assert client.get("/api/digilocker/auth-url").status_code == 404
    assert client.get("/api/digilocker/demo-callback?state=x&name=<script>").status_code == 404
    page = client.get("/api/digilocker/callback?error=<script>alert(1)</script>").text
    assert "<script>alert(1)" not in page


def test_csv_export_neutralises_formulas(client, admin, verified):
    client.post("/api/reports/submit", data={"complainant_name": "=HYPERLINK(1)", "incident_description": FRAUD.replace("Rs 45,000", "Rs 3,45,000"), "consent": "true", "otp_session_token": verified("csv@example.com")})
    assert "'=HYPERLINK(1)" in client.get("/api/cases/export/csv", headers=admin).content.decode("utf-8-sig")


def test_search_treats_wildcards_literally(client, admin):
    r = client.get("/api/reports/", headers=admin, params={"q": "%"})
    assert r.status_code == 200 and r.headers["X-Total-Count"] == "0"


def test_processing_failure_goes_to_an_officer(client, admin, file_complaint, monkeypatch):
    from services import pipeline
    monkeypatch.setattr(pipeline.triage_service, "analyze", lambda *a: 1 / 0)
    c = case(client, admin, file_complaint(FRAUD + " Eleven.", email="fail@example.com"))
    assert c["status"] == "TRIAGED" and c["risk_level"] == "MEDIUM" and "failed" in c["fake_flags"][0]


def test_interrupted_complaints_resume(client, admin, file_complaint, monkeypatch):
    from services import pipeline
    real = pipeline.process_report
    monkeypatch.setattr(pipeline, "process_report", lambda *a: None)
    receipt = file_complaint(FRAUD + " Twelve.", email="resume@example.com")
    monkeypatch.setattr(pipeline, "process_report", real)
    assert case(client, admin, receipt)["status"] == "PROCESSING"
    assert pipeline.resume_interrupted() >= 1
    assert case(client, admin, receipt)["status"] == "COMPLAINT_REGISTERED"


def test_assistant_can_raise_but_not_lower_priority(monkeypatch):
    from services import ai_assist
    from services import ai_triage_service
    from services.ai_triage_service import AITriageService
    monkeypatch.setattr(ai_triage_service, "UNSURE_BELOW", 1.01)      # treat every complaint as uncertain
    vague = "Please contact me regarding a cyber matter, it is quite urgent for my family now."
    monkeypatch.setattr(ai_assist, "classify", lambda *a: {"category": "Extortion", "risk_level": "HIGH", "reason": "r"})
    assert AITriageService().analyze(vague).risk_level == "HIGH"
    monkeypatch.setattr(ai_assist, "classify", lambda *a: {"category": "Extortion", "risk_level": "LOW", "reason": "r"})
    assert AITriageService().analyze(vague).risk_level == "MEDIUM"


@pytest.mark.parametrize("path", ["/", "/file", "/account", "/privacy", "/terms", "/accessibility", "/track", "/login", "/dashboard", "/offline.html", "/sw.js", "/static/manifest.json"])
def test_pages(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "Ministry of Home Affairs" not in r.text


def test_dashboard_data(client, admin):
    stats = client.get("/api/dashboard/stats", headers=admin).json()
    assert stats["total_reports"] > 0 and len(stats["daily_submissions"]) == 14 and stats["daily_submissions"][-1]["total"] > 0
    for path in ("audit-log", "system-health", "forensics-summary", "reporter-trust-summary"):
        assert client.get(f"/api/dashboard/{path}", headers=admin).status_code == 200


def test_rate_limiter(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from middleware import rate_limiter
    monkeypatch.setattr(rate_limiter.settings, "rate_limit_enabled", True)
    app = FastAPI()
    app.add_middleware(rate_limiter.RateLimiterMiddleware)
    app.post("/api/auth/login")(lambda: {})
    with TestClient(app) as c:
        codes = [c.post("/api/auth/login", headers={"X-Forwarded-For": f"1.1.1.{i}"}).status_code for i in range(11)]
    assert codes == [200] * 10 + [429]        # a forged header does not get around the limit
