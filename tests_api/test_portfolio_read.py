"""Phase 3 slice A: portfolio read endpoints. Two real owners; B must never see A's data."""
from __future__ import annotations

import pytest

from tests_api.conftest import _client
from tests_api.seed import login_as, seed_position

P = "/api/v1"


@pytest.fixture
def two(app):
    a_id = seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    seed_position("owner-alice", "MSFT", 5, number="A11112222", name="Alice Brokerage")
    b_id = seed_position("owner-bob", "TSLA", 3, number="B99998888", name="Bob Brokerage")
    alice, bob = _client(app), _client(app)
    login_as(app, alice, "owner-alice")
    login_as(app, bob, "owner-bob")
    return alice, bob, a_id["account_id"], b_id["account_id"]


def test_requires_login(client):
    for path in ("/wealth", "/accounts", "/holdings", "/watchlist", "/accounts/1"):
        assert client.get(P + path).status_code == 401


def test_accounts_list_is_owner_scoped_and_masked(two):
    alice, bob, a_acct, b_acct = two
    ra = alice.get(P + "/accounts")
    assert ra.status_code == 200
    body = ra.json()
    assert [a["id"] for a in body["items"]] == [a_acct]
    assert "A11112222" not in ra.text and "account_number" not in ra.text
    assert body["items"][0]["account_masked"].endswith("2222")
    rb = bob.get(P + "/accounts")
    assert [a["id"] for a in rb.json()["items"]] == [b_acct]
    assert "A11112222" not in rb.text


def test_account_detail_cross_owner_is_404_with_etag_for_owner(two):
    alice, bob, a_acct, _ = two
    ok = alice.get(f"{P}/accounts/{a_acct}")
    assert ok.status_code == 200 and ok.headers["etag"].startswith('"')
    assert ok.json()["position_count"] == 2
    for sub in ("", "/positions", "/cash"):
        r = bob.get(f"{P}/accounts/{a_acct}{sub}")
        assert r.status_code == 404, sub
        assert "Alice" not in r.text and "AAPL" not in r.text


def test_positions_paginated_and_scoped(two):
    alice, bob, a_acct, _ = two
    r1 = alice.get(f"{P}/accounts/{a_acct}/positions?limit=1")
    j1 = r1.json()
    assert len(j1["items"]) == 1 and j1["next_cursor"] and j1["total"] == 2
    r2 = alice.get(f"{P}/accounts/{a_acct}/positions?limit=1&cursor={j1['next_cursor']}").json()
    assert {j1["items"][0]["ticker"], r2["items"][0]["ticker"]} == {"AAPL", "MSFT"}
    assert alice.get(f"{P}/accounts/{a_acct}/positions?limit=201").status_code in (400, 422)
    assert alice.get(f"{P}/accounts/{a_acct}/positions?cursor=garbage").status_code == 400


def test_holdings_scope_and_isolation(two):
    alice, bob, a_acct, b_acct = two
    ja = alice.get(P + "/holdings").json()
    assert {h["ticker"] for h in ja["items"]} == {"AAPL", "MSFT"}
    jb = bob.get(P + "/holdings").json()
    assert {h["ticker"] for h in jb["items"]} == {"TSLA"}
    assert bob.get(f"{P}/holdings?scope={a_acct}").status_code == 404      # alice's account id as bob's scope
    assert alice.get(f"{P}/holdings?scope=abc").status_code == 422
    assert alice.get(f"{P}/holdings?scope={a_acct}").status_code == 200


def test_wealth_isolated(two):
    alice, bob, *_ = two
    assert alice.get(P + "/wealth").json()["position_count"] == 2
    jb = bob.get(P + "/wealth")
    assert jb.json()["position_count"] == 1 and "A11112222" not in jb.text


def test_watchlist_is_per_owner(two):
    from portfolio_agent.tools import watchlist_db
    alice, bob, *_ = two
    with watchlist_db._db() as conn:
        conn.execute("INSERT INTO watchlist (ticker, added_at, owner) VALUES ('NVDA', 'x', 'owner-alice')")
        conn.commit()
    assert [i["ticker"] for i in alice.get(P + "/watchlist").json()["items"]] == ["NVDA"]
    jb = bob.get(P + "/watchlist")
    assert jb.json()["items"] == [] and "NVDA" not in jb.text
    assert jb.json()["cap"] == 70
