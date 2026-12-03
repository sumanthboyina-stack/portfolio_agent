"""Profile / Opportunity Engine extras: investor options, custom allocation, disclaimer stamp, opportunity context. Two-owner isolation throughout."""
from __future__ import annotations

import pytest

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"
ALLOC = {"US_EQUITY": {"target": 60, "min": 50, "max": 70}, "FIXED_INCOME": {"target": 30, "min": 20, "max": 40},
         "CASH": {"target": 10, "min": 0, "max": 20}}


@pytest.fixture
def two(app):
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 1)
    seed_position("owner-bob", "TSLA", 1, number="B99998888")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def test_options_shape(two):
    a, _ = two
    r = a.get(P + "/investor/options")
    assert r.status_code == 200 and r.headers["ETag"] == f'"{r.json()["profile_version"]}"'
    j = r.json()
    assert [p["key"] for p in j["profiles"]] == ["CONSERVATIVE", "MODERATE", "AGGRESSIVE"]
    assert len(j["quiz"]) == 3 and j["quiz"][0]["options"]
    assert j["allocation_source"] == "PROFILE" and sum(b["target"] for b in j["effective_allocation"]) == pytest.approx(100)


def test_custom_allocation_is_per_owner_and_validated(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    assert a.put(P + "/investor/allocation", json={"bands": ALLOC}, headers=ha).status_code == 200
    ja, jb = a.get(P + "/investor/options").json(), b.get(P + "/investor/options").json()
    assert ja["allocation_source"] == "CUSTOM" and {x["asset_class"] for x in ja["effective_allocation"]} == set(ALLOC)
    assert jb["allocation_source"] == "PROFILE"                                   # bob is untouched
    bad = {"US_EQUITY": {"target": 50, "min": 40, "max": 60}}
    assert a.put(P + "/investor/allocation", json={"bands": bad}, headers=ha).status_code == 400
    assert a.put(P + "/investor/allocation", json={"bands": ALLOC, "owner": "owner-bob"}, headers=ha).status_code == 422
    assert b.delete(P + "/investor/allocation", headers=hb).json()["status"] == "unchanged"
    assert a.delete(P + "/investor/allocation", headers=ha).json()["status"] == "cleared"
    assert a.get(P + "/investor/options").json()["allocation_source"] == "PROFILE"


def test_disclaimer_needs_if_match_and_is_per_owner(two):
    a, b = two
    ha = csrf_headers(a)
    v = a.get(P + "/investor/options").json()["profile_version"]
    assert a.post(P + "/profile/disclaimer", json={"accepted": True}, headers=ha).status_code == 428
    assert a.post(P + "/profile/disclaimer", json={"accepted": True}, headers={**ha, "If-Match": f'"{v}"'}).status_code == 200
    assert a.get(P + "/investor/options").json()["disclaimer_accepted_at"]
    assert b.get(P + "/investor/options").json()["disclaimer_accepted_at"] is None
    stale = a.post(P + "/profile/disclaimer", json={"accepted": False}, headers={**ha, "If-Match": f'"{v}"'})
    assert stale.status_code == 412


def test_opportunity_context_is_per_owner(two):
    from portfolio_agent.tools.prediction_db import _db

    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                     composite_score, conviction_score, trigger_type, prediction_role, reasoning)
                     VALUES ('NVDA', datetime('now'), 'x', 'BUY', 21, date('now'), 'shared_market', 8, 5.0, 8, 'trending_opportunity', 'champion', 'why')""")
        c.commit()
    a, b = two
    assert a.post(P + "/watchlist", json={"tickers": ["AMD"]}, headers=csrf_headers(a)).status_code == 200
    ja, jb = a.get(P + "/opportunities/context").json(), b.get(P + "/opportunities/context").json()
    assert ja["watchlist"] == ["AMD"] and jb["watchlist"] == []
    assert [i["ticker"] for i in ja["items"]] == ["NVDA"] and ja["items"][0]["times_identified"] == 1
