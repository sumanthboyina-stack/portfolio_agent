"""
Request ids (requirement 30): an incoming X-Request-ID is accepted only if it is exactly 32 lowercase hex chars,
otherwise a fresh one is generated. It is echoed in the response, kept on scope["state"]["request_id"] (and a
contextvar, so log records carry it) and later passed into RequestContext.request_id.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_RID_RE = re.compile(r"[0-9a-f]{32}")
request_id_var: ContextVar[str] = ContextVar("apex_request_id", default="-")
_access_log = logging.getLogger("api.access")


def request_id_from_scope(scope: Scope) -> str:
    return (scope.get("state") or {}).get("request_id") or request_id_var.get()


class RequestIdMiddleware:
    """Outermost layer: every response (including TrustedHost rejections and 500s) carries X-Request-ID."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = None
        for k, v in scope["headers"]:
            if k == b"x-request-id":
                cand = v.decode("latin-1")
                if _RID_RE.fullmatch(cand):
                    rid = cand
                break  # first header wins; anything malformed is replaced, never trusted
        rid = rid or uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        token = request_id_var.set(rid)
        status = 500
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = rid
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Path only: query strings carry OIDC code/state and must never reach a log line.
            _access_log.info("%s %s -> %s (%.0f ms)", scope["method"], scope["path"], status, (time.perf_counter() - start) * 1000)
            request_id_var.reset(token)
