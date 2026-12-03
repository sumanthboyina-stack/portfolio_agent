"""Phase 10: the authorization matrix over EVERY route in app.routes (a new route is covered automatically).

  * anonymous                      -> 401   (except /health, /auth/*, /public/*)
  * member on an /admin route      -> 403
  * authenticated non-GET, no CSRF -> 403   (except the one RFC 8058 exempt route, POST /public/unsubscribe)
  * a user disabled after login    -> 401 on every authenticated route
"""
from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as

P = "/api/v1"
CSRF_EXEMPT = {("POST", P + "/public/unsubscribe")}
OPEN_PREFIXES = (P + "/auth/", P + "/public/")
OPEN_EXACT = {P + "/health"}
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def _is_open(path: str) -> bool:
    return path in OPEN_EXACT or path.startswith(OPEN_PREFIXES)


def _concrete(path: str) -> str:
    # Any path parameter gets a syntactically plausible value; auth must answer before the value is ever looked at.
    return re.sub(r"\{[^}]+\}", "1", path)


def _routes(app):
    return sorted((m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods if m != "HEAD")


@pytest.fixture
def clients(app):
    init_shared_schema()
    anon, member, admin = _client(app), _client(app), _client(app)
    login_as(app, member, "owner-mem")
    login_as(app, admin, "owner-adm", role="admin")
    return anon, member, admin


def test_the_matrix_actually_covers_the_api(app):
    routes = _routes(app)
    assert len(routes) >= 100
    assert any(p.startswith(P + "/admin") for _, p in routes)
    assert any(not _is_open(p) for _, p in routes)


def test_anonymous_is_401_everywhere_except_the_open_routes(app, clients):
    anon, _, _ = clients
    h = csrf_headers(anon)
    bad = []
    for m, path in _routes(app):
        if _is_open(path):
            continue
        r = anon.request(m, _concrete(path), json={} if m in UNSAFE else None, headers=h)
        if r.status_code != 401:
            bad.append((m, path, r.status_code))
    assert not bad, bad


def test_member_is_403_on_every_admin_route(app, clients):
    _, member, _ = clients
    h = csrf_headers(member)
    bad = []
    for m, path in _routes(app):
        if not path.startswith(P + "/admin"):
            continue
        r = member.request(m, _concrete(path), json={} if m in UNSAFE else None, headers=h)
        if r.status_code != 403:
            bad.append((m, path, r.status_code))
    assert not bad, bad


def test_admin_is_not_refused_by_the_role_gate(app, clients):
    """Sanity inverse: an admin is never 401/403 on a GET admin route (the matrix is not passing because everything is closed)."""
    _, _, admin = clients
    for m, path in _routes(app):
        if m == "GET" and path.startswith(P + "/admin") and "{" not in path and not path.endswith("/log"):
            assert admin.get(path).status_code not in (401, 403), path


def test_every_unsafe_method_without_csrf_is_403(app, clients):
    _, member, admin = clients
    bad = []
    for who in (member, admin):
        for m, path in _routes(app):
            if m not in UNSAFE or (m, path) in CSRF_EXEMPT:
                continue
            r = who.request(m, _concrete(path), json={})        # session cookie, but no Origin / X-CSRF-Token
            if r.status_code != 403:
                bad.append((m, path, r.status_code))
    assert not bad, bad


def test_unsafe_method_with_a_foreign_origin_is_403(app, clients):
    _, member, _ = clients
    h = csrf_headers(member, origin="https://evil.example")
    for m, path in _routes(app):
        if m in UNSAFE and (m, path) not in CSRF_EXEMPT:
            assert member.request(m, _concrete(path), json={}, headers=h).status_code == 403, (m, path)


def test_a_user_disabled_after_login_is_401_on_every_authenticated_route(app, clients):
    from portfolio_agent.tools import auth_users_db

    _, member, _ = clients
    h = csrf_headers(member)
    assert auth_users_db.disable_user("owner-mem@example.test")
    assert member.get(P + "/auth/me").status_code == 401        # /auth/me re-checks at once and deletes the session row
    bad = []
    for m, path in _routes(app):
        if _is_open(path):
            continue
        r = member.request(m, _concrete(path), json={} if m in UNSAFE else None, headers=h)
        if r.status_code != 401:
            bad.append((m, path, r.status_code))
    assert not bad, bad[:10]
