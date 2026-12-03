"""
RFC 9457 problem+json for every error (requirement 17): no stack traces, SQL, file paths or echoed input.

Mapping: AuthenticationError -> 401, NotAdmin -> 403, version conflicts -> 409 / 412 / 428, service ValueError -> 422,
anything unexpected -> a generic 500 (the detail goes to the redacted server log only).
"""

from __future__ import annotations

import http
import json
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError as PydanticValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.security.request_id import request_id_from_scope

PROBLEM_MEDIA_TYPE = "application/problem+json"
log = logging.getLogger("api.errors")


def problem_response(status: int, *, title: str | None = None, detail: str | None = None, rid: str = "-",
                     type_: str = "about:blank", headers: dict[str, str] | None = None,
                     errors: list[dict] | None = None) -> Response:
    phrase = http.HTTPStatus(status).phrase
    body: dict = {"type": type_, "title": title or phrase, "status": status}
    if detail:
        body["detail"] = detail
    body["instance"] = f"urn:apex:request:{rid}"
    body["request_id"] = rid
    if errors:
        body["errors"] = errors
    return Response(json.dumps(body), status_code=status, media_type=PROBLEM_MEDIA_TYPE, headers=headers)


class ProblemException(Exception):
    """Raise from a route/dependency for an intentional, client-safe error."""

    status = 400
    title: str | None = None
    type_ = "about:blank"

    def __init__(self, detail: str | None = None, *, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail or "")
        self.detail = detail
        self.headers = headers


class BadRequest(ProblemException):
    status = 400
    type_ = "urn:apex:problem:bad-request"


class NotFoundProblem(ProblemException):
    """Missing OR not yours: both look identical to the caller."""

    status = 404
    type_ = "urn:apex:problem:not-found"


class ServiceUnavailable(ProblemException):
    status = 503
    type_ = "urn:apex:problem:unavailable"


class Conflict(ProblemException):
    status = 409
    type_ = "urn:apex:problem:conflict"


class PreconditionFailed(ProblemException):
    """If-Match did not match the current row version (412)."""
    status = 412
    type_ = "urn:apex:problem:version-mismatch"


class PreconditionRequired(ProblemException):
    """A versioned write arrived without If-Match (428)."""
    status = 428
    type_ = "urn:apex:problem:if-match-required"


def _rid(request: Request) -> str:
    return request_id_from_scope(request.scope)


def register_exception_handlers(app: FastAPI) -> None:
    from portfolio_agent.services.account_service import NotAuthorized, NotFound
    from portfolio_agent.services.context import AuthenticationError
    from portfolio_agent.services.investor_service import NotAdmin

    @app.exception_handler(ProblemException)
    async def _problem(request: Request, exc: ProblemException):
        return problem_response(exc.status, title=exc.title, detail=exc.detail, rid=_rid(request), type_=exc.type_, headers=exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) and exc.detail != http.HTTPStatus(exc.status_code).phrase else None
        return problem_response(exc.status_code, detail=detail, rid=_rid(request), headers=dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # loc / msg / type only: `input` and `ctx` can echo secrets the client sent.
        errs = [{"loc": [str(p) for p in e.get("loc", ())], "msg": str(e.get("msg", "")), "type": str(e.get("type", ""))} for e in exc.errors()]
        return problem_response(422, title="Validation failed", rid=_rid(request), type_="urn:apex:problem:validation", errors=errs)

    @app.exception_handler(AuthenticationError)
    async def _authn(request: Request, exc: AuthenticationError):
        return problem_response(401, detail="Authentication required.", rid=_rid(request))

    @app.exception_handler(NotAdmin)
    async def _not_admin(request: Request, exc: NotAdmin):
        return problem_response(403, detail="Administrator access required.", rid=_rid(request))

    @app.exception_handler(NotFound)
    @app.exception_handler(NotAuthorized)
    async def _hidden(request: Request, exc: Exception):
        # Requirement 10: a resource that is missing OR belongs to someone else is the same 404; never a 403 that confirms it exists.
        return problem_response(404, detail="Not found.", rid=_rid(request))

    _register_conflicts(app)

    @app.exception_handler(PydanticValidationError)
    async def _internal_model_error(request: Request, exc: PydanticValidationError):
        # pydantic's ValidationError subclasses ValueError, but one raised while the SERVER builds a model is our bug, not a 422.
        log.error("internal model validation error (%d errors)", exc.error_count())
        return problem_response(500, detail="An internal error occurred.", rid=_rid(request))

    @app.exception_handler(ValueError)
    async def _value(request: Request, exc: ValueError):
        # Service-level validation failure. The message is not echoed (it may name columns or paths);
        # Phase 4 introduces a client-safe DomainError for messages the UI must show.
        log.info("service ValueError mapped to 422")
        return problem_response(422, title="Unprocessable request", detail="The request could not be processed.", rid=_rid(request), type_="urn:apex:problem:unprocessable")


class ErrorBoundaryMiddleware:
    """
    Catches anything the exception handlers did not. Starlette's own 500 handler sits OUTSIDE user middleware, so without this
    an unexpected error would lose X-Request-ID and the security headers.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("unhandled error")
            if started:
                raise
            resp = problem_response(500, detail="An internal error occurred.", rid=request_id_from_scope(scope))
            await resp(scope, receive, send)


def _register_conflicts(app: FastAPI) -> None:
    """Requirement 14/17: a stale If-Match -> 412; a domain conflict -> 409. Fixed client-safe wording (service messages can carry an
    account number or a ticker the caller did not send)."""
    from portfolio_agent.services import account_service as acct
    from portfolio_agent.services import ledger_service as led
    from portfolio_agent.tools.investor_settings_db import SettingsVersionConflict

    @app.exception_handler(acct.VersionConflict)
    @app.exception_handler(SettingsVersionConflict)
    async def _stale(request: Request, exc: Exception):
        return problem_response(412, title="Precondition Failed", detail="This changed since you loaded it. Reload and try again.",
                                rid=_rid(request), type_="urn:apex:problem:stale-version")

    conflicts = {
        acct.DuplicateAccount: "An account with that broker and number already exists.",
        acct.DuplicatePosition: "That account already holds this ticker.",
        acct.DuplicateInstrument: "Another instrument already uses that ticker.",
        acct.LedgerManaged: "This account is managed by its transaction ledger; record a trade instead.",
        led.DuplicateTransaction: "That transaction was already recorded.",
    }
    from portfolio_agent.services.investor_service import AcknowledgmentRequired
    from portfolio_agent.tools.notification_contacts_db import ContactNotFound

    @app.exception_handler(ContactNotFound)
    async def _contact_missing(request: Request, exc: Exception):
        return problem_response(404, detail="Not found.", rid=_rid(request))

    conflicts[AcknowledgmentRequired] = "Choosing a profile riskier than your quiz result needs your acknowledgment."
    for cls, msg in conflicts.items():
        def _make(m):
            async def _h(request: Request, exc: Exception):
                return problem_response(409, title="Conflict", detail=m, rid=_rid(request), type_="urn:apex:problem:conflict")
            return _h
        app.add_exception_handler(cls, _make(msg))
