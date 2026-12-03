"""
Public routes: no session, no personal data in any response.

  POST /public/access-requests   always 202 with one fixed body (new / duplicate / already-invited / queue-full are indistinguishable)
  GET  /public/unsubscribe?token=  {valid}  - checks only; a GET never opts anyone out (mail scanners fetch links)
  POST /public/unsubscribe        performs it. RFC 8058 one-click (form body `List-Unsubscribe=One-Click`, token in the URL) or JSON {token}.

Every bad-token case (missing, malformed, forged, unknown contact, wrong body) gets the same answer. Rate limited per IP.
The POST is exempt from CSRF (api/security/csrf.py): mail clients send it with no cookies; the signed token is its authentication.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Request, status
from slowapi import Limiter

from api.schemas.public import Accepted, AccessRequestIn, UnsubscribeCheck, UnsubscribeResult
from api.security.rate_limit import ACCESS_REQUEST_LIMIT, UNSUBSCRIBE_LIMIT, key_ip
from portfolio_agent.services import access_request_service as access
from portfolio_agent.services import notification_service as notif

MAX_TOKEN = 1024
MAX_BODY = 4096


def _clean(token: object) -> str:
    return token if isinstance(token, str) and 0 < len(token) <= MAX_TOKEN else ""


def create_public_router(limiter: Limiter) -> APIRouter:
    router = APIRouter(prefix="/public", tags=["public"])

    @router.post("/access-requests", response_model=Accepted, status_code=status.HTTP_202_ACCEPTED)
    @limiter.limit(ACCESS_REQUEST_LIMIT, key_func=key_ip)
    async def access_request(request: Request, body: AccessRequestIn):
        await asyncio.to_thread(access.request_access, body.name, body.email, body.message)
        return Accepted()

    @router.get("/unsubscribe", response_model=UnsubscribeCheck)
    @limiter.limit(UNSUBSCRIBE_LIMIT, key_func=key_ip)
    async def unsubscribe_check(request: Request, token: str = ""):
        t = _clean(token)
        return UnsubscribeCheck(valid=bool(t) and await asyncio.to_thread(notif.unsubscribe_token_is_valid, t))

    @router.post("/unsubscribe", response_model=UnsubscribeResult)
    @limiter.limit(UNSUBSCRIBE_LIMIT, key_func=key_ip)
    async def unsubscribe(request: Request):
        token = _clean(request.query_params.get("token", ""))
        raw = (await request.body())[:MAX_BODY]
        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        one_click = False
        try:
            if ctype == "application/x-www-form-urlencoded":
                form = parse_qs(raw.decode("utf-8", "strict"), keep_blank_values=True)
                one_click = form.get("List-Unsubscribe") == ["One-Click"]
                token = token or _clean((form.get("token") or [""])[0])
            elif ctype == "application/json":
                data = json.loads(raw or b"{}")
                token = token or _clean(data.get("token") if isinstance(data, dict) else "")
                one_click = True                                   # the SPA's confirm button: an explicit user action
        except Exception:
            return UnsubscribeResult(ok=False)
        if not (one_click and token):
            return UnsubscribeResult(ok=False)
        res = await asyncio.to_thread(notif.unsubscribe_with_token, token)
        return UnsubscribeResult(ok=bool(res.get("ok")))

    return router
