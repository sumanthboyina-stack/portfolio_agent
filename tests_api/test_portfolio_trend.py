"""Portfolio trend read: owner-scoped, 404 on another owner's account id, bounded parameters, no raw account number."""
from __future__ import annotations

import pytest

from portfolio_agent.tools import holdings_db as repo
from tests_api.conftest import _client
from tests_api.seed import login_as, seed_position

P = "/api/v1"


def _history(broker: str, number: str, ticker: str, name: str, days: list[tuple[str, float]]) -> None:
    rows = [repo.history_row(d, {"broker": broker, "account_number": number, "ticker": ticker, "account_name": name, "shares": 10,
                                 "cost_basis_total": 1000.0}, close, "snapshot") for d, close in days]
    repo.insert_price_history(rows, replace=True)


@pytest.fixture
def two(app):
    a = seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    b = seed_position("owner-bob", "TSLA", 3, number="B99998888", name="Bob Brokerage")
    _history("fidelity", "A11112222", "AAPL", "Alice Brokerage", [("2026-11-28", 100.0), ("2026-11-29", 110.0), ("2026-12-01", 120.0)])
    _history("fidelity", "B99998888", "TSLA", "Bob Brokerage", [("2026-11-28", 50.0), ("2026-12-01", 55.0)])
    alice, bob = _client(app), _client(app)
    login_as(app, alice, "owner-alice")
    login_as(app, bob, "owner-bob")
    return alice, bob, a["account_id"], b["account_id"]


def test_requires_login(client):
    assert client.get(P + "/portfolio/trend").status_code == 401


def test_trend_is_owner_scoped(two):
    alice, bob, a_acct, b_acct = two
    ja = alice.get(P + "/portfolio/trend?period=All").json()
    assert ja["has_history"] and ja["value"][-1] == 1200.0 and ja["dates"][-1] == "2026-12-01"
    jb = bob.get(P + "/portfolio/trend?period=All").json()
    assert jb["value"][-1] == 550.0
    assert "A11112222" not in alice.get(P + "/portfolio/trend").text


def test_cross_owner_scope_is_404_and_params_are_bounded(two):
    alice, bob, a_acct, b_acct = two
    assert bob.get(f"{P}/portfolio/trend?scope={a_acct}").status_code == 404
    assert alice.get(f"{P}/portfolio/trend?scope={a_acct}&period=All").json()["value"][-1] == 1200.0
    assert alice.get(P + "/portfolio/trend?scope=abc").status_code == 422
    assert alice.get(P + "/portfolio/trend?period=5Y").status_code == 422
    assert alice.get(P + "/portfolio/trend?security_type=bonds").status_code == 422


def test_empty_history_is_not_an_error(app):
    seed_position("owner-carol", "AAPL", 1, number="C1")
    c = _client(app)
    login_as(app, c, "owner-carol")
    j = c.get(P + "/portfolio/trend").json()
    assert j["has_history"] is False and j["dates"] == []
