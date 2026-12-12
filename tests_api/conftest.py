from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

import portfolio_agent.tools.db as db_module
from api.main import create_app
from api.settings import Settings
from tests_api import idp as idp_mod
# Re-use the core suite's autouse guards so no API test can reach yfinance / OpenFIGI / SEC / an LLM while seeding data.
from tests.conftest import (  # noqa: F401  (imported for their autouse side effect)
    _clear_apex_model_marks,
    _no_live_atr_history,
    _no_live_fund_lookups,
    _no_live_identifier_or_sec_calls,
    _no_live_instrument_lookups,
    _no_live_llm_extraction,
    _no_live_market_data,
    _no_real_network,
    _reset_shared_price_cache,
)

TEST_HOST = "testserver"
ORIGIN = f"https://{TEST_HOST}"
SESSION_SECRET = "s" * 40


def make_settings(**kw) -> Settings:
    base = dict(env="test", allowed_hosts=[TEST_HOST], allowed_origins=[ORIGIN],
                entra_client_id=idp_mod.CLIENT_ID, entra_client_secret="client-secret-value-xyz",
                entra_metadata_url=idp_mod.METADATA_URL, auth_redirect_uri=idp_mod.REDIRECT_URI, session_secret=SESSION_SECRET)
    base.update(kw)
    return Settings(**base)


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    """Every API test runs against its own throw-away SQLite file, never data/portfolio.db."""
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "api_test.db")


@pytest.fixture
def idp():
    return idp_mod.FakeIdp()


@pytest.fixture
def app(idp):
    return create_app(make_settings(), oidc_transport=idp.transport)


def _client(app):
    # https base_url: the __Host- cookies are Secure, so the cookie jar only sends them over https.
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False, follow_redirects=False)


@pytest.fixture
def client(app):
    with _client(app) as c:
        yield c


def csrf_headers(client, *, origin: str = ORIGIN) -> dict[str, str]:
    """Do what the SPA does: GET /auth/me (sets the __Host-csrf cookie, even on its 401) and echo the cookie in X-CSRF-Token."""
    client.get("/api/v1/auth/me")
    token = client.cookies.get("__Host-csrf")
    assert token, "server did not issue a CSRF cookie"
    return {"Origin": origin, "X-CSRF-Token": token}
