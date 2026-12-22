"""Application entry point: startup, middleware, pages and API routers."""
import logging
import os
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import inspect, text

from database import engine, Base, SessionLocal
from routers import reports, dashboard
from routers.auth import router as auth_router, ensure_default_admin
from routers.cases import router as cases_router
from routers.digilocker import router as digilocker_router
from middleware.rate_limiter import RateLimiterMiddleware
from config import SECRET_KEY_IS_TEMPORARY, settings
from routers import digilocker
from services import category_model, mailer, pipeline

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ─── Application Lifespan ─────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    add_missing_columns()

    db = SessionLocal()
    try:
        ensure_default_admin(db)
    finally:
        db.close()

    if SECRET_KEY_IS_TEMPORARY:
        logger.warning("SECRET_KEY is not set. Using a temporary key; officers must sign in again after every restart.")
    if settings.debug:
        logger.warning("DEBUG is on. Do not use this setting on a public server.")
    # Load the classifier and finish interrupted work without delaying startup.
    threading.Thread(target=_warm_start, name="warm-start", daemon=True).start()
    logger.info("%s ready", settings.app_name)
    yield


def _warm_start() -> None:
    category_model.warm_up()
    resumed = pipeline.resume_interrupted()
    if resumed:
        logger.info("Resumed %d interrupted complaint(s)", resumed)


def add_missing_columns() -> None:
    """Add columns introduced since the database was created (SQLite and PostgreSQL)."""
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            kind = column.type.compile(dialect=engine.dialect)
            with engine.begin() as connection:
                connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}"))
            logger.info("Added column %s.%s", table.name, column.name)


# ─── FastAPI App ──────────────────────────────────────────────────────────────
# In production the interactive docs and OpenAPI schema are disabled so the full
# API surface is not disclosed publicly. Enable with EXPOSE_DOCS=true (or DEBUG=true).
_docs_enabled = settings.expose_docs or settings.debug

app = FastAPI(
    title=settings.app_name,
    description=(
        "Cybercrime complaint intake, evidence handling and case management."
    ),
    version=settings.app_version,
    lifespan=lifespan,
    docs_url="/api/docs" if _docs_enabled else None,
    redoc_url="/api/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# ─── Middleware ───────────────────────────────────────────────────────────────
app.add_middleware(RateLimiterMiddleware)

_allowed_origins = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,"
    "https://keshavsingla16-autojustice-ai-nexus.hf.space"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

# ─── Static Files & Templates ─────────────────────────────────────────────────
BACKEND_DIR = Path(__file__).parent
STATIC_DIR = BACKEND_DIR / "static"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

CONTENT_POLICY = "; ".join((
    "default-src 'self'", "script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob:",
    "connect-src 'self'", "frame-src 'self' blob:", "object-src 'none'", "base-uri 'self'", "form-action 'self'"))


@app.middleware("http")
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "same-origin")
    if not (_docs_enabled and request.url.path.startswith("/api/docs")):
        headers.setdefault("Content-Security-Policy", CONTENT_POLICY)
    if request.url.path.startswith("/api/"):
        headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/static/"):
        headers["Cache-Control"] = "no-cache"      # revalidate, so updates show at once
    return response


templates = Jinja2Templates(directory=str(BACKEND_DIR / "templates"))

# ─── API Routers ──────────────────────────────────────────────────────────────
app.include_router(auth_router,       prefix="/api/auth",       tags=["Authentication"])
app.include_router(reports.router,    prefix="/api/reports",    tags=["Reports"])
app.include_router(dashboard.router,  prefix="/api/dashboard",  tags=["Dashboard"])
app.include_router(cases_router,      prefix="/api/cases",      tags=["Case Management"])
app.include_router(digilocker_router, prefix="/api/digilocker", tags=["DigiLocker Identity"])


# ─── Frontend Routes ──────────────────────────────────────────────────────────
def page_context(page: str, **extra) -> dict:
    return {"page": page, "station_name": settings.station_name, "station_address": settings.station_address, **extra}


@app.get("/", include_in_schema=False)
async def home(request: Request):
    """Public front page."""
    return templates.TemplateResponse(request=request, name="home.html", context=page_context("home"))


@app.get("/file", include_in_schema=False)
async def citizen_portal(request: Request):
    """Citizen evidence submission portal."""
    return templates.TemplateResponse(
        request=request,
        name="citizen_portal.html",
        context=page_context("file", mail_ok=mailer.working(), digilocker=digilocker.available(), sms=settings.sms_enabled or settings.debug,
                             max_mb=settings.max_upload_size_mb, max_files=settings.max_files_per_report),
    )


@app.get("/dashboard", include_in_schema=False)
async def police_dashboard(request: Request):
    """Police command dashboard."""
    return templates.TemplateResponse(
        request=request,
        name="police_dashboard.html",
        context={"station_name": settings.station_name},
    )


@app.get("/track", include_in_schema=False)
@app.get("/track/{case_number}", include_in_schema=False)
async def track_case(request: Request, case_number: str = ""):
    """Citizen case tracking page."""
    return templates.TemplateResponse(
        request=request,
        name="case_tracking.html",
        context=page_context("track", case_number=case_number),
    )


@app.get("/login", include_in_schema=False)
async def login_page(request: Request):
    """Officer login page."""
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"station_name": settings.station_name},
    )


# ─── PWA Routes ──────────────────────────────────────────────────────────────
@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    """Serve service worker at root scope (required for full PWA offline support)."""
    from fastapi.responses import FileResponse as _FR
    sw_path = STATIC_DIR / "sw.js"
    return _FR(str(sw_path), media_type="application/javascript",
               headers={"Service-Worker-Allowed": "/"})


@app.get("/offline", include_in_schema=False)
@app.get("/offline.html", include_in_schema=False)
async def offline_page():
    """PWA offline fallback page."""
    from fastapi.responses import FileResponse as _FR
    return _FR(str(STATIC_DIR / "offline.html"), media_type="text/html")


# ─── Health Check ─────────────────────────────────────────────────────────────
@app.get("/api/health", tags=["System"])
async def health_check():
    return {
        "status": "operational",
        "system": settings.app_name,
        "version": settings.app_version,
        "station": settings.station_name,
    }


# ─── Global Error Handler ─────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong. Please try again."},
    )
