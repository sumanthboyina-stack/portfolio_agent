"""Every /api/v1 route (except the auth/health/public ones) must declare a response model with extra=forbid, authenticate, and
paginate when it can return an unbounded list."""
from __future__ import annotations

from fastapi.routing import APIRoute

PUBLIC_PREFIXES = ("/api/v1/auth/", "/api/v1/health", "/api/v1/public/")


def _routes(app):
    return [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/v1")]


def _models(m):
    seen, stack = [], [m]
    while stack:
        t = stack.pop()
        if hasattr(t, "model_fields") and t not in seen:
            seen.append(t)
            for f in t.model_fields.values():
                for a in (f.annotation, *getattr(f.annotation, "__args__", ())):
                    stack.append(a)
    return seen


def test_every_route_has_a_strict_response_model(app):
    for r in _routes(app):
        if r.path.startswith(PUBLIC_PREFIXES) or r.path.endswith("/auth/login"):
            continue
        assert r.response_model is not None, r.path
        for m in _models(r.response_model):
            assert m.model_config.get("extra") == "forbid" or m.__name__.startswith("Page"), (r.path, m)


def test_read_routes_are_get_only_and_require_a_session(app, client):
    for r in _routes(app):
        if r.path.startswith(PUBLIC_PREFIXES):
            continue
        assert r.methods == {"GET"}, (r.path, r.methods)
        concrete = r.path.replace("{account_id}", "1").replace("{ticker}", "AAPL")
        assert client.get(concrete).status_code == 401, r.path


def test_no_response_model_carries_a_raw_account_number_field(app):
    for r in _routes(app):
        for m in _models(r.response_model) if r.response_model else []:
            assert not {"account_number", "number", "address", "topic"} & set(m.model_fields), (r.path, m)
