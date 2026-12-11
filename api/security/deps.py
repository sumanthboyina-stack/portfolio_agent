"""
Request-scoped authentication and authorization dependencies.

get_ctx() is the ONLY place in the API that mints an Identity (identity_from_verified_login). The owner always comes from the
server-side session row -- never from a path, query, body, header or model output (requirement 8). Admin endpoints depend on
require_admin_dep(), which calls investor_service.require_admin(ctx); the React <RequireAdmin> only hides UI.
"""

from __future__ import annotations

from typing import Callable

from fastapi import Depends, Request

from api.security.request_id import request_id_from_scope
from api.security.sessions import Session, session_cookie_name
from portfolio_agent.services.context import (
    AuthenticationError,
    RequestContext,
    identity_from_verified_login,
)


def get_session(request: Request) -> Session:
    """The live session for this request, or AuthenticationError (-> 401). Cached per request; sets request.state.owner
    so owner-keyed rate limits can read it."""
    cached = getattr(request.state, "session", None)
    if cached is not None:
        return cached
    session = request.app.state.sessions.validate(request.cookies.get(session_cookie_name()))
    request.state.session = session
    request.state.owner = session.owner
    return session


def make_ctx_dep(source: str) -> Callable[..., RequestContext]:
    """A dependency that yields the RequestContext for `source` (shown in audit rows, e.g. "api:portfolio")."""

    def _dep(request: Request, session: Session = Depends(get_session)) -> RequestContext:
        return RequestContext(
            identity=identity_from_verified_login(session.owner),
            source=source,
            request_id=request_id_from_scope(request.scope),
        )

    return _dep


get_ctx = make_ctx_dep("api")


def make_admin_dep(source: str) -> Callable[..., RequestContext]:
    """Like make_ctx_dep, but only an enabled administrator gets through (NotAdmin -> 403 problem+json). A non-admin learns nothing else."""
    base = make_ctx_dep(source)

    def _dep(ctx: RequestContext = Depends(base)) -> RequestContext:
        from portfolio_agent.services.investor_service import require_admin

        require_admin(ctx)
        return ctx

    return _dep


def require_admin_dep(ctx: RequestContext = Depends(get_ctx)) -> RequestContext:
    from portfolio_agent.services.investor_service import require_admin

    require_admin(ctx)  # raises NotAdmin -> 403 problem+json
    return ctx


__all__ = ["AuthenticationError", "get_ctx", "make_admin_dep", "get_session", "make_ctx_dep", "require_admin_dep"]
