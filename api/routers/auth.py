"""
/api/v1/auth/*: login (redirect to Entra), callback, logout, me.

Failure policy: every PROTOCOL failure (bad/missing state, IdP error, bad signature / iss / aud / nonce / exp, token request
failure) redirects to /login?error=signin_failed; every ALLOW-LIST failure (never invited, disabled, already bound to another
identity) redirects to /login?error=not_invited. Neither reveals which specific reason applied, and no session is created.
"""

from __future__ import annotations

import hmac
import logging
import secrets
from urllib.parse import unquote

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import RedirectResponse
from slowapi import Limiter

from api.errors import BadRequest, ServiceUnavailable, problem_response
from api.schemas.auth import LogoutResponse, MeResponse
from api.security import csrf as csrf_mod
from api.security.deps import get_session
from api.security.oidc import OidcError, pkce_pair
from api.security.rate_limit import CALLBACK_LIMIT, LOGIN_LIMIT
from api.security.request_id import request_id_from_scope
from api.security.sessions import (
    ABSOLUTE_TIMEOUT,
    OIDC_COOKIE,
    SESSION_COOKIE,
    oidc_cookie_name,
    session_cookie_name,
    clear_cookie,
    set_oidc_cookie,
    set_session_cookie,
    short_hash,
)
from portfolio_agent.services.context import AuthenticationError

log = logging.getLogger("api.auth")


def safe_next(value: str | None) -> str:
    """`next` must be a same-origin relative path starting with exactly one '/'. Anything else is rejected (no open redirect)."""
    if value is None or value == "":
        return "/"
    decoded = unquote(value)
    for candidate in (value, decoded):
        if (len(candidate) > 512 or not candidate.startswith("/") or candidate.startswith("//") or candidate.startswith("/\\")
                or "\\" in candidate or any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate)):
            raise BadRequest("Invalid 'next' parameter.")
    return value


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    masked = local[:1] + "***" + (local[-1] if len(local) > 2 else "")
    return f"{masked}@{domain}"


def _fail(reason: str) -> RedirectResponse:
    resp = RedirectResponse(f"/login?error={reason}", status_code=302)
    clear_cookie(resp, OIDC_COOKIE)
    return resp


def _ensure_csrf(request: Request, response: Response, *, rotate: bool = False) -> None:
    secret: bytes = request.app.state.csrf_secret
    current = request.cookies.get(csrf_mod.csrf_cookie_name())
    token = current if (current and not rotate and csrf_mod.token_is_valid(secret, current)) else csrf_mod.new_token(secret)
    csrf_mod.set_csrf_cookie(response, token, ABSOLUTE_TIMEOUT)


def create_auth_router(limiter: Limiter) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth"])

    @router.get("/login", response_class=RedirectResponse, status_code=302)
    @limiter.limit(LOGIN_LIMIT)
    def login(request: Request, next: str | None = Query(None)):  # length is enforced by safe_next so every bad value gets the same 400
        dest = safe_next(next)
        oidc = request.app.state.oidc
        if oidc is None:
            raise ServiceUnavailable("Sign-in is not configured.")
        verifier, challenge = pkce_pair()
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        try:
            url = oidc.authorization_url(state=state, nonce=nonce, code_challenge=challenge)
        except OidcError as e:
            log.warning("login unavailable: %s", e)
            raise ServiceUnavailable("Sign-in is temporarily unavailable.") from e
        raw = request.app.state.sessions.begin_login(state=state, nonce=nonce, code_verifier=verifier, next_path=dest)
        resp = RedirectResponse(url, status_code=302)
        set_oidc_cookie(resp, raw)
        return resp

    @router.get("/callback", response_class=RedirectResponse, status_code=302)
    @limiter.limit(CALLBACK_LIMIT)
    def callback(request: Request, code: str | None = Query(None, max_length=4096), state: str | None = Query(None, max_length=512),
                 error: str | None = Query(None, max_length=256)):
        from portfolio_agent.tools.auth_users_db import resolve_login

        store, oidc = request.app.state.sessions, request.app.state.oidc
        txn = store.consume_login(request.cookies.get(oidc_cookie_name()))  # single use, even on failure
        if oidc is None or txn is None or error or not code or not state:
            log.info("login callback rejected: no transaction / idp error / missing params")
            return _fail("signin_failed")
        if not hmac.compare_digest(txn.state, state):
            log.warning("login callback rejected: state mismatch")
            return _fail("signin_failed")
        try:
            claims = oidc.validate_id_token(oidc.exchange_code(code, txn.code_verifier), nonce=txn.nonce)
        except OidcError as e:
            log.warning("login callback rejected: %s", e)
            return _fail("signin_failed")

        user = resolve_login(claims.iss, claims.sub, claims.email)
        if user is None:
            log.info("login denied sub=%s", short_hash(claims.sub))  # identical outcome for unknown / disabled / bound elsewhere
            return _fail("not_invited")

        display = claims.name or (claims.email or "").split("@")[0] or "User"
        raw = store.create(user, subject=claims.sub, display_name=display, user_agent=request.headers.get("user-agent"),
                           replacing=request.cookies.get(session_cookie_name()))
        try:
            dest = safe_next(txn.next_path)
        except BadRequest:
            dest = "/"
        resp = RedirectResponse(dest, status_code=302)
        set_session_cookie(resp, raw)
        _ensure_csrf(request, resp, rotate=True)
        clear_cookie(resp, OIDC_COOKIE)
        log.info("login ok owner=%s sub=%s", user.owner, short_hash(claims.sub))
        return resp

    @router.post("/logout", response_model=LogoutResponse)
    def logout(request: Request, response: Response):
        request.app.state.sessions.delete(request.cookies.get(session_cookie_name()))
        clear_cookie(response, SESSION_COOKIE)
        clear_cookie(response, csrf_mod.CSRF_COOKIE, httponly=False, samesite="strict")
        oidc = request.app.state.oidc
        return LogoutResponse(end_session_url=oidc.end_session_url() if oidc else None)

    @router.get("/me", response_model=MeResponse)
    def me(request: Request, response: Response):
        """Who am I. Also (re)issues the CSRF cookie -- on the 401 too, because the login page's Register dialog needs a token
        before anyone has a session."""
        from portfolio_agent.tools.auth_users_db import get_user_by_id

        try:
            session = get_session(request)
            user = get_user_by_id(session.auth_user_id)
            if user is None or not user.enabled:
                request.app.state.sessions.delete(request.cookies.get(session_cookie_name()))
                raise AuthenticationError("access revoked")
        except AuthenticationError:
            denied = problem_response(401, detail="Authentication required.", rid=request_id_from_scope(request.scope))
            _ensure_csrf(request, denied)
            return denied
        _ensure_csrf(request, response)
        return MeResponse(email_masked=mask_email(user.email), role="admin" if user.role == "admin" else "member",
                          display_name=session.display_name or "User")

    return router
