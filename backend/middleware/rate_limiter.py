"""
Per-IP sliding-window limits on endpoints that can be abused.
State is in memory, so run one worker or put a shared limiter in front.
"""
import threading
import time
from collections import deque
from typing import Deque, Dict, Tuple

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from config import settings

# (method, path prefix) -> (bucket, maximum, window seconds)
RULES = [
    ("POST", "/api/reports/submit", "submit", settings.rate_limit_submissions_per_hour, settings.rate_limit_window_seconds),
    ("POST", "/api/auth/login", "login", 10, 900),
    ("POST", "/api/auth/change-password", "login", 10, 900),
    ("POST", "/api/auth/send-otp", "send_otp", 6, 900),
    ("POST", "/api/auth/verify-otp", "verify_otp", 15, 900),
    ("POST", "/api/auth/two-step", "two_step", 10, 900),
    ("POST", "/api/citizen/identity", "identity", 6, 3600),
    ("POST", "/api/citizen/complaints", "correspond", 30, 900),
    ("POST", "/api/reports/validate-evidence", "validate", 60, 900),
    ("GET", "/api/reports/track/", "track", 40, 300),       # case numbers must not be enumerable
]


def client_ip(request: Request) -> str:
    """
    Address of the client. X-Forwarded-For is honoured only when TRUST_PROXY is
    set, because a direct client can put anything in it.
    """
    if settings.trust_proxy:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:45]
    return request.client.host if request.client else "unknown"


class RateLimiterMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._hits: Dict[Tuple[str, str], Deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.time()

    async def dispatch(self, request: Request, call_next):
        if not settings.rate_limit_enabled:
            return await call_next(request)
        rule = next((r for r in RULES if r[0] == request.method and request.url.path.startswith(r[1])), None)
        if not rule:
            return await call_next(request)

        _, _, bucket, maximum, window = rule
        now = time.time()
        with self._lock:
            self._sweep(now)
            hits = self._hits.setdefault((client_ip(request), bucket), deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= maximum:
                wait = int(hits[0] + window - now) + 1
                minutes = max(1, round(wait / 60))
                return JSONResponse(
                    {"detail": f"Too many attempts. Please try again in {minutes} minute{'s' if minutes != 1 else ''}."},
                    status_code=429, headers={"Retry-After": str(wait)})
            hits.append(now)
        return await call_next(request)

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < 600:
            return
        self._last_sweep = now
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] < now - 3600]:
            del self._hits[key]
