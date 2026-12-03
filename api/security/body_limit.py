"""Request-body size limits (requirements 13/18). Pure ASGI: a declared Content-Length over the limit is refused before a byte is read,
and a chunked/lying body is cut off as soon as it exceeds it. JSON endpoints get 1 MiB; the upload endpoints get 10 MiB of file + overhead."""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.errors import problem_response
from api.security.request_id import request_id_from_scope

DEFAULT_LIMIT = 1 * 1024 * 1024
UPLOAD_LIMIT = 10 * 1024 * 1024 + 64 * 1024          # a 10 MiB file plus multipart framing
UPLOAD_PREFIX = "/api/v1/imports/"


class BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, default: int = DEFAULT_LIMIT, upload: int = UPLOAD_LIMIT, upload_prefix: str = UPLOAD_PREFIX) -> None:
        self.app, self.default, self.upload, self.upload_prefix = app, default, upload, upload_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        limit = self.upload if scope["path"].startswith(self.upload_prefix) else self.default
        declared = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if declared is not None:
            try:
                if int(declared) > limit:
                    await self._refuse(scope, receive, send)
                    return
            except ValueError:
                await self._refuse(scope, receive, send, 400)
                return
        seen = 0
        started = False

        async def counting_receive() -> Message:
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise BodyTooLarge
            return msg

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLarge:
            if started:
                raise
            await self._refuse(scope, receive, send)

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send, status: int = 413) -> None:
        resp = problem_response(status, title="Payload Too Large" if status == 413 else "Bad Request",
                                detail="The request body is too large." if status == 413 else "Invalid Content-Length.",
                                rid=request_id_from_scope(scope), type_="urn:apex:problem:payload-too-large")
        await resp(scope, receive, send)
