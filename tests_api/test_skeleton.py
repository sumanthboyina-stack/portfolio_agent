"""Phase 1: headers, problem+json shape, docs only in dev, request-id validation, host allow-list, settings, layering."""
from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from api.errors import Conflict, PreconditionFailed, PreconditionRequired
from api.main import create_app
from api.schemas.base import ApiModel
from api.security.headers import CSP
from api.settings import Settings
from tests_api.conftest import ORIGIN, csrf_headers, make_settings

HEX32 = re.compile(r"[0-9a-f]{32}")


# ── health + headers ─────────────────────────────────────────────────────────
def test_health_is_public_and_minimal(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": r.json()["version"]}
    assert set(r.json()) == {"status", "version"}


def test_security_headers_exact(client):
    h = client.get("/api/v1/health").headers
    assert h["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert h["content-security-policy"] == CSP
    assert CSP == ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                   "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "same-origin"
    assert h["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert h["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in h  # CORS stays off


def test_cors_preflight_is_not_honoured(client):
    r = client.options("/api/v1/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers


# ── problem+json ─────────────────────────────────────────────────────────────
def _assert_problem(r, status):
    assert r.status_code == status
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["status"] == status
    assert {"type", "title", "status", "instance", "request_id"} <= set(body)
    assert HEX32.fullmatch(body["request_id"])
    assert body["request_id"] == r.headers["x-request-id"]
    assert body["instance"] == f"urn:apex:request:{body['request_id']}"
    return body


def test_404_is_problem_json_with_headers(client):
    r = client.get("/api/v1/nope")
    _assert_problem(r, 404)
    assert r.headers["content-security-policy"] == CSP


def test_405_is_problem_json_and_keeps_allow(client):
    r = client.post("/api/v1/health", headers=csrf_headers(client))
    _assert_problem(r, 405)
    assert "GET" in r.headers["allow"]


@pytest.fixture
def probe_app():
    app = create_app(make_settings())
    router = APIRouter()

    class Body(ApiModel):
        qty: int
        note: str

    @router.post("/api/v1/_probe/validate")
    def validate(b: Body):
        return {"ok": True}

    @router.get("/api/v1/_probe/boom")
    def boom():
        raise RuntimeError("SELECT * FROM auth_users WHERE email='a@b.com' /etc/passwd /Users/x/secret.db")

    @router.get("/api/v1/_probe/value")
    def value():
        raise ValueError("column auth_users.email_hash violates constraint at /Users/x/data/portfolio.db")

    @router.get("/api/v1/_probe/model-bug")
    def model_bug():
        class M(BaseModel):
            a: int
        M(a="not-an-int")

    @router.get("/api/v1/_probe/conflict")
    def conflict():
        raise Conflict("Account name already exists.")

    @router.get("/api/v1/_probe/412")
    def f412():
        raise PreconditionFailed("Row changed.")

    @router.get("/api/v1/_probe/428")
    def f428():
        raise PreconditionRequired("If-Match required.")

    @router.get("/api/v1/_probe/authn")
    def authn():
        from portfolio_agent.services.context import AuthenticationError
        raise AuthenticationError("raw detail with sub=abc123")

    @router.get("/api/v1/_probe/admin")
    def admin():
        from portfolio_agent.services.investor_service import NotAdmin
        raise NotAdmin("raw detail")

    @router.get("/api/v1/_probe/big")
    def big():
        return {"data": "x" * 5000}

    app.include_router(router)
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as c:
        yield c


def test_422_validation_has_no_echoed_input(probe_app):
    r = probe_app.post("/api/v1/_probe/validate", json={"qty": "SECRET-TOKEN-VALUE", "note": "x", "extra": 1}, headers=csrf_headers(probe_app))
    body = _assert_problem(r, 422)
    assert body["title"] == "Validation failed"
    assert body["errors"] and all(set(e) == {"loc", "msg", "type"} for e in body["errors"])
    assert "SECRET-TOKEN-VALUE" not in r.text  # pydantic's `input` is stripped


def test_unexpected_error_is_generic_500_with_headers(probe_app):
    r = probe_app.get("/api/v1/_probe/boom")
    body = _assert_problem(r, 500)
    for leak in ("SELECT", "passwd", "/Users", "auth_users", "a@b.com", "RuntimeError", "Traceback"):
        assert leak not in r.text
    assert body["detail"] == "An internal error occurred."
    assert r.headers["content-security-policy"] == CSP  # headers survive a 500
    assert r.headers["strict-transport-security"]


def test_service_value_error_maps_to_422_without_message(probe_app):
    r = probe_app.get("/api/v1/_probe/value")
    _assert_problem(r, 422)
    assert "auth_users" not in r.text and "/Users" not in r.text


def test_internal_pydantic_error_is_500_not_422(probe_app):
    _assert_problem(probe_app.get("/api/v1/_probe/model-bug"), 500)


@pytest.mark.parametrize("path,status", [("conflict", 409), ("412", 412), ("428", 428)])
def test_version_conflict_statuses(probe_app, path, status):
    _assert_problem(probe_app.get(f"/api/v1/_probe/{path}"), status)


def test_authentication_error_is_401_and_not_admin_is_403(probe_app):
    r401 = probe_app.get("/api/v1/_probe/authn")
    _assert_problem(r401, 401)
    assert "abc123" not in r401.text
    _assert_problem(probe_app.get("/api/v1/_probe/admin"), 403)


def test_gzip_applies_to_large_responses(probe_app):
    r = probe_app.get("/api/v1/_probe/big", headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip"
    assert r.json()["data"] == "x" * 5000


# ── docs only in dev ─────────────────────────────────────────────────────────
DOC_PATHS = ["/docs", "/redoc", "/openapi.json", "/api/v1/docs", "/api/v1/redoc", "/api/v1/openapi.json"]


@pytest.mark.parametrize("env", ["prod", "test"])
@pytest.mark.parametrize("path", DOC_PATHS)
def test_no_docs_outside_dev(env, path):
    with TestClient(create_app(make_settings(env=env)), base_url=ORIGIN, raise_server_exceptions=False) as c:
        assert c.get(path).status_code == 404


def test_docs_served_in_dev_with_relaxed_csp_only_on_docs_pages():
    with TestClient(create_app(make_settings(env="dev")), base_url=ORIGIN, raise_server_exceptions=False) as c:
        assert c.get("/api/v1/openapi.json").status_code == 200
        docs = c.get("/api/v1/docs")
        assert docs.status_code == 200 and "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
        assert c.get("/api/v1/health").headers["content-security-policy"] == CSP


def test_default_env_is_prod(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    assert Settings().env == "prod" and not Settings().docs_enabled


# ── request id ───────────────────────────────────────────────────────────────
def test_request_id_generated_when_absent(client):
    r = client.get("/api/v1/health")
    assert HEX32.fullmatch(r.headers["x-request-id"])


def test_valid_request_id_is_echoed(client):
    rid = "0123456789abcdef0123456789abcdef"
    assert client.get("/api/v1/health", headers={"X-Request-ID": rid}).headers["x-request-id"] == rid


@pytest.mark.parametrize("bad", [
    "0123456789ABCDEF0123456789ABCDEF",        # uppercase
    "0123456789abcdef0123456789abcde",         # 31 chars
    "0123456789abcdef0123456789abcdef0",       # 33 chars
    "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",        # not hex
    "0123456789abcdef0123456789abcdef\x7f",    # trailing control char
    "<script>alert(1)</script>",
    "",
])
def test_invalid_request_id_is_replaced(client, bad):
    try:
        r = client.get("/api/v1/health", headers={"X-Request-ID": bad})
    except Exception:  # the HTTP client itself may refuse some values
        pytest.skip("client refused to send header")
    assert HEX32.fullmatch(r.headers["x-request-id"]) and r.headers["x-request-id"] != bad


def test_problem_body_request_id_matches_incoming_valid_id(client):
    rid = "f" * 32
    r = client.get("/api/v1/missing", headers={"X-Request-ID": rid})
    assert r.json()["request_id"] == rid == r.headers["x-request-id"]


# ── trusted host ─────────────────────────────────────────────────────────────
def test_unknown_host_is_rejected_but_still_gets_request_id(client):
    r = client.get("/api/v1/health", headers={"Host": "evil.example"})
    assert r.status_code == 400
    assert HEX32.fullmatch(r.headers["x-request-id"])


# ── settings ─────────────────────────────────────────────────────────────────
def test_settings_parse_csv_env(monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example, https://b.example/")
    monkeypatch.setenv("ALLOWED_HOSTS", "a.example,b.example")
    s = Settings()
    assert s.allowed_origins == ["https://a.example", "https://b.example"] and s.allowed_hosts == ["a.example", "b.example"]


@pytest.mark.parametrize("kw", [
    dict(env="prod", allowed_hosts=["*"]),
    dict(env="prod", allowed_hosts=["*.example.com"]),
    dict(env="prod", allowed_origins=["http://app.example.com"]),
    dict(allowed_origins=["https://a.example/path"]),
    dict(allowed_origins=["javascript:alert(1)"]),
    dict(env="staging"),
])
def test_bad_settings_are_rejected(kw):
    with pytest.raises(ValidationError):
        Settings(**kw)


def test_secrets_are_not_printed():
    s = Settings(env="test", entra_client_secret="s3cr3t-value", session_secret="another-secret-value-that-is-long-enough-123")
    assert "s3cr3t-value" not in repr(s) and "another-secret-value" not in repr(s) and "s3cr3t-value" not in str(s.model_dump())


# ── models + layering ────────────────────────────────────────────────────────
def test_api_models_forbid_extra_fields():
    class M(ApiModel):
        a: int
    with pytest.raises(ValidationError):
        M(a=1, b=2)
    assert M(a=1).a == 1


def test_every_declared_route_has_a_response_model(app):
    for r in app.routes:
        if getattr(r, "path", "").startswith("/api/v1/") and getattr(r, "methods", None):
            if getattr(r, "response_class", None) is RedirectResponse or getattr(getattr(r, "response_class", None), "__name__", "") == "EventSourceResponse":   # 302 / SSE: no body model
                continue
            assert r.response_model is not None, r.path


def test_api_package_does_not_pull_in_streamlit():
    code = "import sys; import api.main; sys.exit(1 if 'streamlit' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", code], cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1])).returncode == 0
