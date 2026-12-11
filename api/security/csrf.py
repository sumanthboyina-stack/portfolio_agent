"""
CSRF + Origin protection (requirement 12), pure ASGI.

Every POST/PUT/PATCH/DELETE (anything that is not GET/HEAD/OPTIONS) must carry
  1. an Origin header that is exactly one of ALLOWED_ORIGINS, and
  2. an X-CSRF-Token header equal to the readable __Host-csrf cookie (double submit).
The token is `<nonce>.<HMAC-SHA256(SESSION_SECRET, nonce)>`: the signature proves the server issued it, so a forged
cookie/header pair is rejected even before login (the Register dialog posts without a session).

Exempt: only the RFC 8058 one-click unsubscribe POST (mail clients send it without our cookies; its signed token is its
authentication). Nothing else is ever exempt.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from api.errors import problem_response
from api.security import cookie_mode
from api.security.request_id import request_id_from_scope

CSRF_COOKIE = "__Host-csrf"


def csrf_cookie_name() -> str:
    return cookie_mode.name(CSRF_COOKIE)
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
EXEMPT_PATHS = frozenset({"/api/v1/public/unsubscribe"})


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _sig(secret: bytes, nonce: str) -> str:
    return _b64(hmac.new(secret, nonce.encode(), hashlib.sha256).digest())


def new_token(secret: bytes) -> str:
    nonce = _b64(secrets.token_bytes(16))
    return f"{nonce}.{_sig(secret, nonce)}"


def token_is_valid(secret: bytes, token: str | None) -> bool:
    if not token or len(token) > 128 or token.count(".") != 1:
        return False
    nonce, sig = token.split(".")
    return bool(nonce) and hmac.compare_digest(sig, _sig(secret, nonce))


def set_csrf_cookie(response: Response, token: str, max_age: int) -> None:
    # Readable by the SPA on purpose (it copies the value into X-CSRF-Token): NOT HttpOnly. __Host- => Secure, Path=/, no Domain.
    response.set_cookie(csrf_cookie_name(), token, max_age=max_age, path="/", secure=cookie_mode.secure(), httponly=False, samesite="strict")


class CsrfMiddleware:
    def __init__(self, app: ASGIApp, *, allowed_origins: list[str], secret: bytes) -> None:
        self.app = app
        self.allowed_origins = frozenset(allowed_origins)
        self.secret = secret

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS or scope["path"] in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        origin = request.headers.get("origin")
        if origin is None or origin not in self.allowed_origins:
            await self._deny(scope, receive, send, "Origin not allowed.")
            return
        header = request.headers.get(CSRF_HEADER)
        cookie = request.cookies.get(csrf_cookie_name())
        if not header or not cookie or not hmac.compare_digest(header, cookie) or not token_is_valid(self.secret, header):
            await self._deny(scope, receive, send, "CSRF token missing or invalid.")
            return
        await self.app(scope, receive, send)

    @staticmethod
    async def _deny(scope: Scope, receive: Receive, send: Send, detail: str) -> None:
        resp = problem_response(403, detail=detail, rid=request_id_from_scope(scope), type_="urn:apex:problem:csrf")
        await resp(scope, receive, send)
