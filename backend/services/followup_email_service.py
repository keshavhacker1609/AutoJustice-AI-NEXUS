"""Notifications to complainants: acknowledgement, status change, closure."""
from html import escape
from typing import Optional

from config import settings
from services import mailer, site

STATUS_TEXT = {
    "PENDING": "Received", "PROCESSING": "Received", "TRIAGED": "Under review", "COMPLAINT_REGISTERED": "Report prepared, awaiting officer",
    "UNDER_INVESTIGATION": "Under investigation", "CLOSED": "Closed", "ARCHIVED": "Transferred",
}


def layout(title: str, body: str) -> str:
    return f"""<!DOCTYPE html><html><body style="margin:0;padding:24px 12px;background:#f3f4f6;font-family:Segoe UI,Arial,sans-serif;color:#1f2937">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;background:#fff;border:1px solid #d9dde3">
<tr><td style="padding:16px 24px;border-bottom:1px solid #d9dde3;font-size:15px;font-weight:600;color:#16324f">{escape(settings.app_name)}<br>
<span style="font-size:12px;font-weight:400;color:#5b6675">{escape(settings.station_name)}</span></td></tr>
<tr><td style="padding:24px"><h1 style="margin:0 0 16px;font-size:18px;color:#16324f">{escape(title)}</h1>{body}</td></tr>
<tr><td style="padding:14px 24px;border-top:1px solid #d9dde3;font-size:12px;color:#5b6675">Automated message; please do not reply.
To report a financial cyber fraud immediately call {site.get('helpline_number')}. In an emergency call {site.get('emergency_number')}.</td></tr>
</table></td></tr></table></body></html>"""


def _p(text: str) -> str:
    return f'<p style="margin:0 0 14px;font-size:14px;line-height:1.6">{text}</p>'


def _row(label: str, value: str) -> str:
    return (f'<tr><td style="padding:6px 16px 6px 0;font-size:13px;color:#5b6675">{escape(label)}</td>'
            f'<td style="padding:6px 0;font-size:14px;font-weight:600">{escape(value)}</td></tr>')


def _table(*rows) -> str:
    return f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 16px">{"".join(_row(*r) for r in rows)}</table>'


def _track(case_number: str) -> str:
    if settings.public_url:
        url = f"{settings.public_url.rstrip('/')}/track/{case_number}"
        return _p(f'Check progress at <a href="{escape(url)}">{escape(url)}</a>.')
    return _p("Use this case number on the Track case page to check progress.")


class FollowUpEmailService:
    @staticmethod
    def _send(to: str, subject: str, html: str) -> bool:
        return settings.followup_emails_enabled and mailer.send(to, subject, html)[0]

    def send_acknowledgement(self, to_email: str, name: str, case_number: str, registered: bool = False) -> bool:
        body = (_p(f"Dear {escape(name)},") + _p("Your complaint has been received." + ("" if registered else " To register it, sign in with this email address and confirm your identity."))
                + _table(("Case number", case_number)) + _track(case_number)
                + _p(f"If money was taken in the last few hours, call {site.get('helpline_number')} now; quick reporting improves the chance of blocking the transfer. "
                     "Keep the original messages, screenshots and bank statements."))
        return self._send(to_email, f"Complaint received: {case_number}", layout("Complaint received", body))

    def send_status_update(self, to_email: str, name: str, case_number: str, status: str, assigned_officer: Optional[str] = None, note: str = "") -> bool:
        rows = [("Case number", case_number), ("Status", STATUS_TEXT.get(status, status))]
        if assigned_officer:
            rows.append(("Officer", assigned_officer))
        body = _p(f"Dear {escape(name)},") + _p("The status of your complaint has changed.") + _table(*rows) + (_p(escape(note)) if note else "") + _track(case_number)
        return self._send(to_email, f"Case {case_number}: status update", layout("Status update", body))

    def send_closure_update(self, to_email: str, name: str, case_number: str, closure_reason: str) -> bool:
        body = (_p(f"Dear {escape(name)},") + _p("Your complaint has been closed.") + _table(("Case number", case_number), ("Reason", closure_reason))
                + _p("If you disagree or have new information, contact the police station and quote the case number."))
        return self._send(to_email, f"Case {case_number}: closed", layout("Complaint closed", body))

    def send_identity_result(self, to_email: str, name: str, approved: bool, note: str, cases: list) -> bool:
        if approved:
            text = "Your identity has been confirmed." + (f" Your complaint is now registered: {', '.join(cases)}." if cases else "")
            body = _p(f"Dear {escape(name)},") + _p(escape(text)) + _p("The image of your document has been deleted from our system.")
        else:
            body = (_p(f"Dear {escape(name)},") + _p("We could not confirm your identity from the document you sent.") + _p(f"Reason: {escape(note)}")
                    + _p("Please sign in to your account and send it again. Your complaint is saved and will be registered once this is done."))
        return self._send(to_email, "Your identity has been confirmed" if approved else "Please send your identity document again",
                          layout("Identity confirmed" if approved else "Identity not confirmed", body))

    def send_message_notice(self, to_email: str, name: str, case_number: str) -> bool:
        """Says there is a message, not what it says: email is not private enough for case details."""
        link = f"{settings.public_url.rstrip('/')}/account" if settings.public_url else ""
        body = _p(f"Dear {escape(name)},") + _p(f"An officer has sent you a message about case {escape(case_number)}.") + _p(
            f'Sign in to read and answer it: <a href="{escape(link)}">{escape(link)}</a>.' if link else "Sign in to your account on the complaint site to read and answer it.")
        return self._send(to_email, f"Case {case_number}: message from the officer", layout("You have a message", body))

    def send_officer_alert(self, to_email: str, case_number: str, category: str) -> bool:
        body = _p("A high priority complaint needs attention.") + _table(("Case number", case_number), ("Category", category or "Not classified")) + _p("Sign in to review it.")
        return self._send(to_email, f"High priority: {case_number}", layout("High priority complaint", body))


followup_service = FollowUpEmailService()
