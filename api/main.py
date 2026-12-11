"""
APEX API / BFF. create_app() is a factory (uvicorn --factory api.main:create_app) so tests can build isolated apps.

Middleware order, outermost first: RequestId -> SecurityHeaders -> TrustedHost -> GZip -> ErrorBoundary -> router.
CORS is deliberately NOT installed: the SPA and the API share one origin (Vite proxy locally, Caddy in production).
"""

from __future__ import annotations

import logging
import secrets
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.errors import ErrorBoundaryMiddleware, register_exception_handlers
from api.routers import admin_data, admin_ops, chat_context, dashboard, health, imports, ledger, opportunities, portfolio, portfolio_trend, portfolio_writes, predictions, profile, profile_page, user_writes
from api.routers import dashboard_page, predictions_page, validation_page
from api.routers.admin_jobs import create_admin_jobs_router
from api.routers.auth import create_auth_router
from api.routers.chat import create_chat_router
from api.routers.public import create_public_router
from api.security.body_limit import BodyLimitMiddleware
from api.security.csrf import CsrfMiddleware
from api.security.headers import SecurityHeadersMiddleware
from api.security.logging_filter import configure_logging
from api.security import cookie_mode
from api.security.oidc import OidcClient
from api.security.rate_limit import build_limiter, register_rate_limit_handler
from api.security.request_id import RequestIdMiddleware
from api.security.sessions import SessionStore
from api.settings import API_VERSION, Settings, get_settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None, *, oidc_transport: httpx.BaseTransport | None = None) -> FastAPI:
    """oidc_transport lets tests stand in for the identity provider (httpx.MockTransport); production leaves it None."""
    settings = settings or get_settings()
    configure_logging()
    if settings.env == "prod":
        settings.require_auth_config()  # fail fast: never boot a half-configured login
    # CSRF tokens are signed with SESSION_SECRET. Outside prod a missing secret gets an ephemeral one (tokens die on restart).
    csrf_secret = settings.session_secret.get_secret_value().encode() if settings.session_secret else secrets.token_bytes(32)
    docs = settings.docs_enabled
    cookie_mode.configure(env=settings.env, redirect_uri=settings.auth_redirect_uri)   # plain-http localhost dev only (Safari)
    docs_url, redoc_url, openapi_url = f"{API_PREFIX}/docs", f"{API_PREFIX}/redoc", f"{API_PREFIX}/openapi.json"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if app.state.oidc is not None:
            app.state.oidc.close()

    app = FastAPI(
        lifespan=lifespan,
        title="APEX API",
        version=API_VERSION,
        docs_url=docs_url if docs else None,
        redoc_url=redoc_url if docs else None,
        openapi_url=openapi_url if docs else None,
        middleware=[
            Middleware(RequestIdMiddleware),
            Middleware(SecurityHeadersMiddleware, dev_docs_paths=(docs_url, redoc_url) if docs else ()),
            Middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts),
            Middleware(GZipMiddleware, minimum_size=1024),
            Middleware(ErrorBoundaryMiddleware),
            Middleware(BodyLimitMiddleware),
            Middleware(CsrfMiddleware, allowed_origins=settings.allowed_origins, secret=csrf_secret),
        ],
    )
    app.state.settings = settings
    app.state.clock = time.time  # tests replace this to move time without sleeping
    app.state.csrf_secret = csrf_secret
    app.state.sessions = SessionStore(clock=lambda: app.state.clock())
    app.state.oidc = OidcClient(settings, transport=oidc_transport, clock=lambda: app.state.clock()) if settings.auth_configured else None
    app.state.limiter = build_limiter()
    register_exception_handlers(app)
    register_rate_limit_handler(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(create_auth_router(app.state.limiter), prefix=API_PREFIX)
    app.include_router(portfolio.router, prefix=API_PREFIX)
    app.include_router(dashboard.router, prefix=API_PREFIX)
    app.include_router(portfolio_writes.router, prefix=API_PREFIX)
    app.include_router(portfolio_trend.router, prefix=API_PREFIX)
    app.include_router(predictions.router, prefix=API_PREFIX)
    app.include_router(opportunities.router, prefix=API_PREFIX)
    app.include_router(profile.router, prefix=API_PREFIX)
    app.include_router(user_writes.router, prefix=API_PREFIX)
    app.include_router(profile_page.router, prefix=API_PREFIX)
    app.include_router(imports.router, prefix=API_PREFIX)
    app.include_router(ledger.router, prefix=API_PREFIX)
    app.include_router(create_admin_jobs_router(app.state.limiter), prefix=API_PREFIX)
    app.include_router(admin_data.router, prefix=API_PREFIX)
    app.include_router(admin_ops.router, prefix=API_PREFIX)
    for _r in (dashboard_page.router, predictions_page.router, validation_page.router):
        app.include_router(_r, prefix=API_PREFIX)
    app.include_router(create_chat_router(app.state.limiter), prefix=API_PREFIX)
    app.include_router(chat_context.router, prefix=API_PREFIX)
    app.include_router(create_public_router(app.state.limiter), prefix=API_PREFIX)
    return app
