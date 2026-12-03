"""
APEX API / BFF. create_app() is a factory (uvicorn --factory api.main:create_app) so tests can build isolated apps.

Middleware order, outermost first: RequestId -> SecurityHeaders -> TrustedHost -> GZip -> ErrorBoundary -> router.
CORS is deliberately NOT installed: the SPA and the API share one origin (Vite proxy locally, Caddy in production).
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.errors import ErrorBoundaryMiddleware, register_exception_handlers
from api.routers import health
from api.security.headers import SecurityHeadersMiddleware
from api.security.logging_filter import configure_logging
from api.security.request_id import RequestIdMiddleware
from api.settings import API_VERSION, Settings, get_settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()
    docs = settings.docs_enabled
    docs_url, redoc_url, openapi_url = f"{API_PREFIX}/docs", f"{API_PREFIX}/redoc", f"{API_PREFIX}/openapi.json"

    app = FastAPI(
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
        ],
    )
    app.state.settings = settings
    register_exception_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    return app
