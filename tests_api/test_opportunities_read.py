"""Phase 3 slice D1: opportunities + screener. Ranking and compliance are per viewer; owner B never sees owner A's restrictions or book."""
from __future__ import annotations

import pytest

from portfolio_agent.tools.prediction_db import _db
from portfolio_agent.tools.restricted_list_db import add_restricted
from tests_api.conftest import _client
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"


def _opp(ticker, rec="BUY", conf=8, score=5.0):
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                     composite_score, conviction_score, trigger_type, prediction_role, reasoning)
                     VALUES (?, datetime('now'), 'x', ?, 21, date('now'), 'shared_market', ?, ?, 8, 'trending_opportunity', 'champion', 'why')""",
                  (ticker, rec, conf, score))
        c.commit()


@pytest.fixture
def two(app):
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 10, number="A11112222")
    seed_position("owner-bob", "TSLA", 3, number="B99998888")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def test_requires_login(client):
    assert client.get(P + "/opportunities").status_code == 401
    assert client.get(P + "/screener").status_code == 401


def test_empty_engine_is_an_empty_list(two):
    a, _ = two
    j = a.get(P + "/opportunities").json()
    assert j["items"] == [] and j["withheld"] == []


def test_restricted_list_is_per_owner(two):
    a, b = two
    _opp("NVDA")
    _opp("AMD", score=4.0)
    add_restricted("NVDA", "alice insider", "owner-alice")
    ja, jb = a.get(P + "/opportunities").json(), b.get(P + "/opportunities").json()
    assert "NVDA" not in [i["ticker"] for i in ja["items"]] and [w["ticker"] for w in ja["withheld"]] == ["NVDA"]
    assert {"NVDA", "AMD"} <= {i["ticker"] for i in jb["items"]} and jb["withheld"] == []
    assert "alice insider" not in b.get(P + "/opportunities").text


def test_already_held_reflects_viewers_own_book(two):
    a, b = two
    _opp("AAPL")
    held = lambda cl: {i["ticker"]: i["already_held"] for i in cl.get(P + "/opportunities").json()["items"]}
    assert held(a).get("AAPL") is True
    assert held(b).get("AAPL") is False


def test_top_n_bounds(two):
    a, _ = two
    assert a.get(P + "/opportunities?top_n=0").status_code == 422
    assert a.get(P + "/opportunities?top_n=16").status_code == 422


def test_screener_watchlist_flag_is_own_and_paginated(two):
    from portfolio_agent.tools import universe_db, watchlist_db
    a, b = two
    with universe_db._db() as c:
        for t in ("AAA", "BBB", "CCC"):
            c.execute("INSERT INTO screening_signals (ticker, signal_date, tier, signals_json, score) VALUES (?, '2026-12-01', 't', '[\"x\"]', 5)", (t,))
        c.commit()
    with watchlist_db._db() as c:
        c.execute("INSERT INTO watchlist (ticker, added_at, owner) VALUES ('AAA', 'x', 'owner-alice')")
        c.commit()
    ja = a.get(P + "/screener?limit=2").json()
    assert ja["total"] == 3 and len(ja["items"]) == 2 and ja["next_cursor"]
    assert {i["ticker"]: i["on_my_watchlist"] for i in a.get(P + "/screener").json()["items"]}["AAA"] is True
    assert all(not i["on_my_watchlist"] for i in b.get(P + "/screener").json()["items"])


def _opp_on(day, ticker, rec="BUY", score=5.0):
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                     composite_score, conviction_score, trigger_type, prediction_role, reasoning)
                     VALUES (?, datetime('now'), 'x', ?, 21, ?, 'shared_market', 8, ?, 8, 'trending_opportunity', 'champion', 'why')""",
                  (ticker, rec, day, score))
        c.commit()


def test_date_picker_shows_that_days_batch_and_lists_the_available_days(two):
    a, _ = two
    _opp_on("2026-12-08", "NVDA")
    _opp_on("2026-12-09", "AMD")
    _opp_on("2026-12-10", "MSFT")
    latest = a.get(P + "/opportunities").json()
    assert latest["as_of"] == latest["latest"] == "2026-12-10"
    assert [i["ticker"] for i in latest["items"]] == ["MSFT"]
    assert latest["available_dates"] == ["2026-12-10", "2026-12-09", "2026-12-08"]
    old = a.get(P + "/opportunities?date=2026-12-08").json()
    assert old["as_of"] == "2026-12-08" and old["latest"] == "2026-12-10"
    assert [i["ticker"] for i in old["items"]] == ["NVDA"]


def test_a_date_with_no_batch_is_an_empty_list_not_the_latest(two):
    a, _ = two
    _opp_on("2026-12-10", "MSFT")
    j = a.get(P + "/opportunities?date=2026-12-05").json()
    assert j["as_of"] == "2026-12-05" and j["items"] == [] and j["latest"] == "2026-12-10"


def test_bad_dates_are_422_and_context_follows_the_date(two):
    a, _ = two
    assert a.get(P + "/opportunities?date=yesterday").status_code == 422
    assert a.get(P + "/opportunities?date=2026-13-45").status_code == 422
    _opp_on("2026-12-08", "NVDA")
    _opp_on("2026-12-10", "MSFT")
    assert {i["ticker"] for i in a.get(P + "/opportunities/context?date=2026-12-08").json()["items"]} == {"NVDA"}
    assert {i["ticker"] for i in a.get(P + "/opportunities/context").json()["items"]} == {"MSFT"}


def test_past_days_still_apply_the_viewers_own_compliance_rules(two):
    a, b = two
    _opp_on("2026-12-08", "NVDA")
    add_restricted("NVDA", "alice insider", "owner-alice")
    ja, jb = a.get(P + "/opportunities?date=2026-12-08").json(), b.get(P + "/opportunities?date=2026-12-08").json()
    assert ja["items"] == [] and [w["ticker"] for w in ja["withheld"]] == ["NVDA"]
    assert [i["ticker"] for i in jb["items"]] == ["NVDA"] and "alice insider" not in b.get(P + "/opportunities?date=2026-12-08").text
