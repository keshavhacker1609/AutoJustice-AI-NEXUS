"""
DigiLocker identity verification (optional).

Offered only when client credentials are configured. With DEBUG=true and no
credentials a simulated flow is available for development; it is labelled as
such and never marks a complaint as identity-verified.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config import BASE_DIR, settings
from database import get_db
from middleware.rate_limiter import client_ip
from services.digilocker_service import DigiLockerService

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

service = DigiLockerService(
    client_id=settings.digilocker_client_id, client_secret=settings.digilocker_client_secret,
    redirect_uri=settings.digilocker_redirect_uri, use_sandbox=settings.digilocker_use_sandbox)


class SessionVerifyRequest(BaseModel):
    session_token: str


def available() -> bool:
    return not service.demo_mode or settings.debug


@router.get("/status")
def digilocker_status():
    return {"available": available(), "simulated": service.demo_mode}


@router.get("/auth-url")
def get_auth_url():
    if not available():
        raise HTTPException(404, "DigiLocker verification is not available.")
    return service.get_auth_url()


def _page(request: Request, profile: dict = None, error: str = "") -> HTMLResponse:
    # The page tells the opener only that it succeeded and passes the session token.
    message = {"type": "digilocker", "ok": bool(profile), "session_token": (profile or {}).get("session_token", ""), "name": (profile or {}).get("name", ""),
               "simulated": (profile or {}).get("verification_method") == "DigiLocker-Demo"}
    response = templates.TemplateResponse(request=request, name="digilocker_result.html", context={"message": message, "error": error},
                                          status_code=400 if error else 200)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/callback", response_class=HTMLResponse)
async def digilocker_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    if error or not code or not state:
        logger.warning("DigiLocker returned an error or incomplete response")
        return _page(request, error="DigiLocker did not complete the verification.")
    try:
        return _page(request, await service.handle_callback(code=code, state=state, db=db, ip_address=client_ip(request),
                                                            user_agent=request.headers.get("user-agent", "")))
    except ValueError as exc:
        return _page(request, error=str(exc))
    except Exception:
        logger.exception("DigiLocker callback failed")
        return _page(request, error="Something went wrong. Please try again.")


@router.get("/demo-callback", response_class=HTMLResponse)
def demo_callback(request: Request, state: str = "", db: Session = Depends(get_db)):
    if not (settings.debug and service.demo_mode):
        raise HTTPException(404, "Not found.")
    try:
        return _page(request, service.handle_demo_callback(state=state, db=db, ip_address=client_ip(request), user_agent=request.headers.get("user-agent", "")))
    except ValueError as exc:
        return _page(request, error=str(exc))


@router.post("/verify-session")
def verify_session(body: SessionVerifyRequest, db: Session = Depends(get_db)):
    profile = service.verify_session(body.session_token, db=db)
    if not profile:
        raise HTTPException(401, "This verification has expired. Please verify again.")
    return {"valid": True, "name": profile["name"], "simulated": profile["is_demo"]}
