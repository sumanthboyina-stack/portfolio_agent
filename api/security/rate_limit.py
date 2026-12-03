"""
Rate limits (requirement 26) with slowapi. One Limiter per app (in-memory storage: correct for a single API process; a
multi-replica deployment needs a shared store such as Redis -- recorded in docs/security-debt.md).

Public routes are keyed by client IP, authenticated routes by the session owner (set on request.state by get_session).
Limits: login + callback 10/min/IP, access requests 3/hour/IP, unsubscribe 10/min/IP, chat 20/min/owner, job triggers 5/hour/admin.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from api.errors import problem_response
from api.security.request_id import request_id_from_scope

LOGIN_LIMIT = "10/minute"
CALLBACK_LIMIT = "10/minute"
ACCESS_REQUEST_LIMIT = "3/hour"
UNSUBSCRIBE_LIMIT = "10/minute"
CHAT_LIMIT = "20/minute"
JOB_TRIGGER_LIMIT = "5/hour"


def key_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def key_owner(request: Request) -> str:
    owner = getattr(request.state, "owner", None)
    return f"owner:{owner}" if owner else f"ip:{key_ip(request)}"


def build_limiter() -> Limiter:
    return Limiter(key_func=key_ip, storage_uri="memory://", headers_enabled=False)


def register_rate_limit_handler(app: FastAPI) -> None:
    @app.exception_handler(RateLimitExceeded)
    async def _too_many(request: Request, exc: RateLimitExceeded):
        try:
            retry = str(max(1, int(exc.limit.limit.get_expiry())))
        except Exception:
            retry = "60"
        return problem_response(429, detail="Too many requests. Try again later.", rid=request_id_from_scope(request.scope),
                                type_="urn:apex:problem:rate-limited", headers={"Retry-After": retry})
