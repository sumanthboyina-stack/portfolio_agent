"""Every /api/v1 route (except the auth/health/public ones) must declare a response model with extra=forbid, authenticate, and
paginate when it can return an unbounded list."""
from __future__ import annotations

from fastapi.routing import APIRoute
from sse_starlette.sse import EventSourceResponse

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
        if r.response_class is EventSourceResponse:   # an SSE stream has no JSON body model; its events are fixed strings
            continue
        assert r.response_model is not None, r.path
        for m in _models(r.response_model):
            assert m.model_config.get("extra") == "forbid" or m.__name__.startswith("Page"), (r.path, m)


def _concrete(path):
    for k, v in (("{account_id}", "1"), ("{ticker}", "AAPL"), ("{position_id}", "1"), ("{goal_id}", "1"), ("{contact_id}", "1")):
        path = path.replace(k, v)
    return path


def test_every_route_requires_a_session(app, client):
    from tests_api.conftest import csrf_headers
    h = csrf_headers(client)                     # a valid CSRF pair, so the 401 is about the missing SESSION, not the missing token
    for r in _routes(app):
        if r.path.startswith(PUBLIC_PREFIXES):
            continue
        for m in r.methods - {"HEAD", "OPTIONS"}:
            resp = client.request(m, _concrete(r.path), headers=h, json={} if m != "GET" else None)
            assert resp.status_code == 401, (m, r.path, resp.status_code)


SECRET_RESPONSES = {"/api/v1/notifications/push/setup", "/api/v1/notifications/push/regenerate"}   # the ONLY places the ntfy topic is returned


def test_no_response_model_carries_a_raw_account_number_field(app):
    for r in _routes(app):
        if r.path in SECRET_RESPONSES:
            continue
        for m in _models(r.response_model) if r.response_model else []:
            assert not {"account_number", "number", "address", "topic"} & set(m.model_fields), (r.path, m)
