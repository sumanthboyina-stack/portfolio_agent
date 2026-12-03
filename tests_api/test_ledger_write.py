"""Phase 4 slice E: ledger entries (append-only), void, lot method; cross-owner 404; validation; audit request id."""
from __future__ import annotations

import pytest

from portfolio_agent.tools.db import db_conn
from tests_api.conftest import _client, csrf_headers
from tests_api.seed import login_as, seed_position

P = "/api/v1"


@pytest.fixture
def two(app):
    a_pos = seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    seed_position("owner-bob", "TSLA", 3, number="B99998888", name="Bob Brokerage")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b, a_pos["account_id"]


def test_trade_then_read_back_with_audit_request_id(two):
    a, _, acct = two
    h = csrf_headers(a)
    r = a.post(f"{P}/accounts/{acct}/ledger/trades", json={"ticker": "aapl", "side": "BUY", "quantity": 2, "price": 100, "trade_date": "2026-01-05",
                                                           "external_id": "e1"}, headers=h)
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["txn"]["type"] == "BUY" and j["txn"]["ticker"] == "AAPL" and j["txn"]["amount"] == -200 and j["duplicate"] is False
    again = a.post(f"{P}/accounts/{acct}/ledger/trades", json={"ticker": "AAPL", "side": "BUY", "quantity": 2, "price": 100, "trade_date": "2026-01-05",
                                                              "external_id": "e1"}, headers=h)
    assert again.json()["duplicate"] is True
    txns = a.get(f"{P}/accounts/{acct}/ledger/transactions").json()
    assert txns["total"] == 1 and txns["items"][0]["txn_id"] == j["txn"]["txn_id"]
    with db_conn() as c:
        row = c.execute("SELECT actor, source FROM audit_events WHERE request_id = ?", [r.headers["x-request-id"]]).fetchone()
    assert row["actor"] == "owner-alice" and row["source"] == "api:ledger"


def test_cash_income_fee_and_void(two):
    a, _, acct = two
    h = csrf_headers(a)
    d = a.post(f"{P}/accounts/{acct}/ledger/cash", json={"direction": "DEPOSIT", "amount": 500, "trade_date": "2026-01-06",
                                                         "contribution_source": "employee"}, headers=h)
    assert d.status_code == 201 and d.json()["txn"]["amount"] == 500
    assert a.post(f"{P}/accounts/{acct}/ledger/income", json={"kind": "DIVIDEND", "amount": 5, "trade_date": "2026-01-07", "ticker": "AAPL"}, headers=h).status_code == 201
    assert a.post(f"{P}/accounts/{acct}/ledger/fees", json={"amount": 1, "trade_date": "2026-01-08"}, headers=h).status_code == 201
    tid = d.json()["txn"]["txn_id"]
    assert a.post(f"{P}/ledger/transactions/{tid}/void", json={"reason": "typo"}, headers=h).status_code == 200
    assert a.post(f"{P}/ledger/transactions/{tid}/void", json={"reason": "again"}, headers=h).status_code == 422       # already voided
    assert a.get(f"{P}/accounts/{acct}/ledger/transactions?include_voided=false").json()["total"] == 2


def test_cross_owner_everything_is_404_and_writes_nothing(two):
    a, b, acct = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    t = a.post(f"{P}/accounts/{acct}/ledger/cash", json={"direction": "DEPOSIT", "amount": 1, "trade_date": "2026-01-06"}, headers=ha).json()["txn"]["txn_id"]
    ver = a.get(f"{P}/accounts/{acct}").headers["etag"]
    reqs = [("post", f"/accounts/{acct}/ledger/trades", {"ticker": "X", "side": "BUY", "quantity": 1, "price": 1, "trade_date": "2026-01-01"}),
            ("post", f"/accounts/{acct}/ledger/cash", {"direction": "DEPOSIT", "amount": 1, "trade_date": "2026-01-01"}),
            ("post", f"/accounts/{acct}/ledger/income", {"kind": "INTEREST", "amount": 1, "trade_date": "2026-01-01"}),
            ("post", f"/accounts/{acct}/ledger/fees", {"amount": 1, "trade_date": "2026-01-01"}),
            ("post", f"/ledger/transactions/{t}/void", {"reason": "pwn"}),
            ("patch", f"/accounts/{acct}/lot-method", {"method": "HIFO"}),
            ("get", f"/accounts/{acct}/ledger/transactions", None), ("get", f"/accounts/{acct}/ledger/lots", None)]
    for m, path, body in reqs:
        kw = {"headers": {**hb, "If-Match": ver}}
        if body is not None:
            kw["json"] = body
        r = getattr(b, m)(P + path, **kw)
        assert r.status_code == 404, (m, path, r.status_code)
    assert a.get(f"{P}/accounts/{acct}/ledger/transactions").json()["total"] == 1


def test_lot_method_if_match(two):
    a, _, acct = two
    h = csrf_headers(a)
    assert a.patch(f"{P}/accounts/{acct}/lot-method", json={"method": "HIFO"}, headers=h).status_code == 428
    tag = a.get(f"{P}/accounts/{acct}").headers["etag"]
    ok = a.patch(f"{P}/accounts/{acct}/lot-method", json={"method": "HIFO"}, headers={**h, "If-Match": tag})
    assert ok.status_code == 200 and ok.json()["lot_method"] == "HIFO"
    assert a.patch(f"{P}/accounts/{acct}/lot-method", json={"method": "LIFO"}, headers={**h, "If-Match": tag}).status_code == 412
    assert a.patch(f"{P}/accounts/{acct}/lot-method", json={"method": "SPECIFIC"}, headers={**h, "If-Match": ok.headers["etag"]}).status_code == 422


def test_validation(two):
    a, _, acct = two
    h = csrf_headers(a)
    base = {"ticker": "AAPL", "side": "BUY", "quantity": 1, "price": 1, "trade_date": "2026-01-01"}
    for patch in ({"side": "HOLD"}, {"quantity": 0}, {"quantity": -1}, {"price": -1}, {"price": "NaN"}, {"trade_date": "yesterday"},
                  {"ticker": "A B"}, {"owner": "owner-bob"}, {"memo": "x" * 201}, {"lot_selection": [{"lot": 1}]}):
        assert a.post(f"{P}/accounts/{acct}/ledger/trades", json={**base, **patch}, headers=h).status_code == 422, patch
    assert a.post(f"{P}/accounts/{acct}/ledger/cash", json={"direction": "SIDEWAYS", "amount": 1, "trade_date": "2026-01-01"}, headers=h).status_code == 422
