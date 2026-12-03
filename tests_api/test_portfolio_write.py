"""Phase 4 slice B: account / position / cash writes. CSRF, If-Match (428/412), cross-owner 404, audit request id, validation, conflicts."""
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


def _etag(c, path):
    r = c.get(P + path)
    assert r.status_code == 200, r.text
    return r.headers["etag"]


def _pos_id(c, acct):
    return c.get(f"{P}/accounts/{acct}/positions").json()["items"][0]["id"]


def test_every_write_route_rejects_a_missing_csrf_token(app, two):
    a, _, acct = two
    from fastapi.routing import APIRoute
    n = 0
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith(P) or r.methods <= {"GET", "HEAD"} or r.path.startswith((P + "/auth/", P + "/public/unsubscribe")):  # the one-click POST is the only CSRF-exempt write
            continue
        n += 1
        path = r.path.replace("{account_id}", str(acct)).replace("{position_id}", "1")
        for m in r.methods:
            assert a.request(m, path, json={}).status_code == 403, (m, r.path)
    assert n >= 9


def test_create_account_then_duplicate_is_409(two):
    a, b, _ = two
    h = csrf_headers(a)
    r = a.post(P + "/accounts", json={"broker": "schwab", "account_number": "S5550001", "display_name": "Roth"}, headers=h)
    assert r.status_code == 201 and r.headers["etag"] and "S5550001" not in r.text
    assert a.post(P + "/accounts", json={"broker": "schwab", "account_number": "S5550001"}, headers=h).status_code == 409
    assert len(b.get(P + "/accounts").json()["items"]) == 1                       # bob unaffected


def test_create_validation_is_422_and_unknown_fields_rejected(two):
    a, *_ = two
    h = csrf_headers(a)
    for body in ({}, {"broker": "x"}, {"broker": "x", "display_name": "n", "owner": "owner-bob"},
                 {"broker": "x", "display_name": "n", "account_type": "BOGUS"}, {"broker": "<script>", "display_name": "n"}):
        assert a.post(P + "/accounts", json=body, headers=h).status_code == 422, body


def test_patch_requires_if_match_and_detects_stale(two):
    a, _, acct = two
    h = csrf_headers(a)
    assert a.patch(f"{P}/accounts/{acct}", json={"display_name": "New"}, headers=h).status_code == 428
    assert a.patch(f"{P}/accounts/{acct}", json={"display_name": "New"}, headers={**h, "If-Match": "*"}).status_code == 400
    tag = _etag(a, f"/accounts/{acct}")
    ok = a.patch(f"{P}/accounts/{acct}", json={"display_name": "New"}, headers={**h, "If-Match": tag})
    assert ok.status_code == 200 and ok.json()["display_name"] == "New" and ok.headers["etag"] != tag
    stale = a.patch(f"{P}/accounts/{acct}", json={"display_name": "Again"}, headers={**h, "If-Match": tag})
    assert stale.status_code == 412 and stale.headers["content-type"].startswith("application/problem+json")
    assert a.get(f"{P}/accounts/{acct}").json()["display_name"] == "New"


def test_patch_multiple_fields_chains_versions(two):
    a, _, acct = two
    h = csrf_headers(a)
    r = a.patch(f"{P}/accounts/{acct}", json={"display_name": "Combo", "account_type": "ROTH_IRA", "plan_name": "Plan"},
                headers={**h, "If-Match": _etag(a, f"/accounts/{acct}")})
    assert r.status_code == 200
    j = r.json()
    assert (j["display_name"], j["account_type"], j["plan_name"]) == ("Combo", "ROTH_IRA", "Plan")


def test_cross_owner_writes_are_404_and_change_nothing(two):
    a, b, acct = two
    hb = csrf_headers(b)
    pid = _pos_id(a, acct)
    ver = _etag(a, f"/accounts/{acct}")
    pver = _etag(a, f"/positions/{pid}")
    calls = [("patch", f"/accounts/{acct}", {"display_name": "pwn"}, ver), ("post", f"/accounts/{acct}/archive", None, ver),
             ("post", f"/accounts/{acct}/restore", None, ver), ("delete", f"/accounts/{acct}", None, ver),
             ("post", f"/accounts/{acct}/cash", {"amount": 1, "as_of_date": "2026-12-01"}, None),
             ("post", f"/accounts/{acct}/positions", {"ticker": "ZZZ", "shares": 1}, None),
             ("patch", f"/positions/{pid}", {"shares": 999}, pver), ("patch", f"/positions/{pid}/price", {"price": 1}, pver),
             ("delete", f"/positions/{pid}", None, pver), ("get", f"/positions/{pid}", None, None)]
    for m, path, body, tag in calls:
        kw = {"headers": {**hb, **({"If-Match": tag} if tag else {})}}
        if body is not None:
            kw["json"] = body
        r = getattr(b, m)(P + path, **kw)
        assert r.status_code == 404, (m, path, r.status_code)
        assert "Alice" not in r.text and "AAPL" not in r.text
    d = a.get(f"{P}/accounts/{acct}").json()
    assert d["display_name"] == "Alice Brokerage" and d["status"] == "active" and d["position_count"] == 1
    assert a.get(f"{P}/positions/{pid}").json()["shares"] == 10


def test_position_lifecycle_with_etag_and_audit_request_id(two):
    a, _, acct = two
    h = csrf_headers(a)
    r = a.post(f"{P}/accounts/{acct}/positions", json={"ticker": "msft", "shares": 5, "avg_cost": 100}, headers=h)
    assert r.status_code == 201, r.text
    pid, tag = r.json()["id"], r.headers["etag"]
    assert r.json()["ticker"] == "MSFT" and r.json()["cost_basis_total"] == 500
    assert a.post(f"{P}/accounts/{acct}/positions", json={"ticker": "MSFT", "shares": 1}, headers=h).status_code == 409
    assert a.patch(f"{P}/positions/{pid}", json={"shares": 8}, headers=h).status_code == 428
    u = a.patch(f"{P}/positions/{pid}", json={"shares": 8}, headers={**h, "If-Match": tag})
    assert u.status_code == 200 and u.json()["shares"] == 8 and u.json()["cost_basis_total"] == 800
    assert a.patch(f"{P}/positions/{pid}", json={"shares": 9}, headers={**h, "If-Match": tag}).status_code == 412
    tag2 = u.headers["etag"]
    p = a.patch(f"{P}/positions/{pid}/price", json={"price": 120.5, "as_of_date": "2026-12-01"}, headers={**h, "If-Match": tag2})
    assert p.status_code == 200 and p.json()["current_price"] == 120.5
    rid = p.headers["x-request-id"]
    with db_conn() as c:
        row = c.execute("SELECT actor, source, operation FROM audit_events WHERE request_id = ?", [rid]).fetchone()
    assert row is not None and row["actor"] == "owner-alice" and row["source"] == "api:portfolio-write"
    assert a.delete(f"{P}/positions/{pid}", headers=h).status_code == 428
    assert a.delete(f"{P}/positions/{pid}", headers={**h, "If-Match": p.headers["etag"]}).status_code == 200
    assert a.get(f"{P}/positions/{pid}").status_code == 404


def test_position_validation(two):
    a, _, acct = two
    h = csrf_headers(a)
    for body in ({"ticker": "A B", "shares": 1}, {"ticker": "X", "shares": 0}, {"ticker": "X", "shares": -1},
                 {"ticker": "X", "shares": 1e99}, {"ticker": "X", "shares": "NaN"}, {"ticker": "X", "shares": 1, "avg_cost": -5}):
        assert a.post(f"{P}/accounts/{acct}/positions", json=body, headers=h).status_code == 422, body


def test_cash_set_and_forget(two):
    a, _, acct = two
    h = csrf_headers(a)
    r = a.post(f"{P}/accounts/{acct}/cash", json={"amount": 250.5, "as_of_date": "2026-12-01", "detail": "sweep"}, headers=h)
    assert r.status_code == 200 and r.json()["amount"] == 250.5
    assert a.get(f"{P}/accounts/{acct}/cash").json()["amount"] == 250.5
    assert a.post(f"{P}/accounts/{acct}/cash", json={"amount": None, "as_of_date": "2026-12-02"}, headers=h).json()["amount"] is None


def test_archive_restore_delete_flow(two):
    a, _, acct = two
    h = csrf_headers(a)
    t = _etag(a, f"/accounts/{acct}")
    r = a.post(f"{P}/accounts/{acct}/archive", headers={**h, "If-Match": t})
    assert r.status_code == 200 and r.json()["status"] != "active"
    assert a.post(f"{P}/accounts/{acct}/restore", headers={**h, "If-Match": t}).status_code == 412      # stale tag
    t2 = r.headers["etag"]
    assert a.delete(f"{P}/accounts/{acct}", headers=h).status_code == 428
    d = a.delete(f"{P}/accounts/{acct}", headers={**h, "If-Match": t2})
    assert d.status_code == 200 and d.json()["positions_removed"] == 1
    assert a.get(f"{P}/accounts/{acct}").status_code == 404
