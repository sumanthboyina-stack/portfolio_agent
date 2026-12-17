"""Phase 9 slice: the Today / Predictions / Validation page endpoints. Two owners; another owner's holdings, watchlist and private forecasts
never reach the other; empty state is an empty answer, never a crash."""
from __future__ import annotations

import pytest

from portfolio_agent.tools import watchlist_db
from portfolio_agent.tools.prediction_db import _db
from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"


def _pred(ticker, scope="shared_market", owner_scope=None, rec="BUY", day="2026-12-01", h=5, conv=8, reasoning="r", trigger="scheduled",
          evaluated=False, outcome=None, excess=None, actual=None):
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, owner_scope,
                     confidence, composite_score, conviction_score, reasoning, evaluation_status, outcome, model_name, prediction_role,
                     trigger_type, predicted_direction, predicted_return_low, predicted_return_high, actual_return, excess_return,
                     p_flat, p_moderate_up, p_strong_up, p_moderate_down, p_strong_down, start_price)
                     VALUES (?, datetime('now'), 'BULLISH', ?, ?, ?, ?, ?, 8, 7.5, ?, ?, ?, ?, 'm', 'champion', ?, 'UP', 1.0, 4.0, ?, ?,
                             20, 40, 20, 15, 5, 100)""",
                  (ticker, rec, h, day, scope, owner_scope, conv, reasoning, "evaluated" if evaluated else "pending", outcome, trigger, actual, excess))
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
    for path in ("/dashboard/queue", "/dashboard/macro", "/predictions-board", "/predictions-board/AAPL", "/predictions-board/AAPL/prices",
                 "/validation-board", "/validation-board/history", "/validation-board/plans", "/validation-board/cap-banner"):
        assert client.get(P + path).status_code == 401, path
    assert client.post(P + "/validation-board/cap-mode", headers=csrf_headers(client)).status_code == 401


# ── Today ────────────────────────────────────────────────────────────────────

def test_queue_is_scoped_to_the_viewers_book(two):
    a, b = two
    _pred("AAPL", rec="SELL")                                          # shared SELL on alice's holding only
    qa, qb = a.get(P + "/dashboard/queue").json(), b.get(P + "/dashboard/queue").json()
    assert any(i["ticker"] == "AAPL" and i["priority"] == "critical" and "SELL" in i["title"] for i in qa["queue"])
    assert all(i["ticker"] != "AAPL" for i in qb["queue"] + qb["fired"])
    assert any(i["ticker"] == "TSLA" for i in qb["queue"])             # 100% concentration of bob's only name


def test_queue_empty_for_a_member_without_a_book(app):
    init_shared_schema()
    c = _client(app)
    login_as(app, c, "owner-nobody")
    r = c.get(P + "/dashboard/queue")
    assert r.status_code == 200 and r.json()["fired"] == []
    assert all(i["ticker"] is None and i["priority"] == "watch" for i in r.json()["queue"])      # only the "no holdings synced" notice


def test_private_forecast_never_enters_another_owners_queue(two):
    a, b = two
    _pred("TSLA", scope="private", owner_scope="user:owner-alice", rec="SELL")
    assert all("SELL" not in i["title"] for i in b.get("/api/v1/dashboard/queue").json()["queue"])


def test_macro_endpoint_degrades_to_unavailable(two, monkeypatch):
    from portfolio_agent.services.views import dashboard_queue_view as qv
    monkeypatch.setattr(qv, "_MACRO_CACHE", {"at": 0.0, "data": None})
    monkeypatch.setitem(__import__("sys").modules, "yfinance", None)         # import fails -> {}
    a, _ = two
    r = a.get(P + "/dashboard/macro")
    assert r.status_code == 200 and r.json()["available"] is False and r.json()["vix"] is None


# ── Predictions ──────────────────────────────────────────────────────────────

def test_board_lists_only_my_holdings_and_watchlist_and_own_private(two):
    a, b = two
    with watchlist_db._db() as c:
        c.execute("INSERT INTO watchlist (ticker, added_at, owner) VALUES ('NVDA', 'x', 'owner-bob')")
        c.commit()
    for t in ("AAPL", "TSLA", "NVDA", "MSFT"):
        _pred(t)
    _pred("MSFT", scope="private", owner_scope="user:owner-alice", rec="SELL", reasoning="ALICE-SECRET")
    _pred("DISC", trigger="trending_opportunity")
    ja, jb = a.get(P + "/predictions-board").json(), b.get(P + "/predictions-board").json()
    assert {(r["ticker"], r["is_own_private"]) for r in ja["rows"]} == {("AAPL", False), ("MSFT", True)}
    assert {r["ticker"] for r in jb["rows"]} == {"TSLA", "NVDA"}
    assert "ALICE-SECRET" not in b.get(P + "/predictions-board").text
    assert ja["opportunity_tickers"] == 1 and ja["strip"]["has_predictions"] is True
    assert [r["held"] for r in ja["rows"] if r["ticker"] == "AAPL"] == [True]


def test_board_filters(two):
    a, _ = two
    _pred("AAPL", h=5, conv=8, trigger="scheduled")
    _pred("AAPL", h=21, conv=3, trigger="event_news")
    assert {r["horizon_days"] for r in a.get(P + "/predictions-board?horizon_days=21").json()["rows"]} == {21}
    assert {r["horizon_days"] for r in a.get(P + "/predictions-board?min_conviction=5").json()["rows"]} == {5}
    assert {r["horizon_days"] for r in a.get(P + "/predictions-board?trigger=event").json()["rows"]} == {21}
    assert a.get(P + "/predictions-board?horizon_days=0").status_code == 422
    assert a.get(P + "/predictions-board?as_of=2025-01-01").json()["rows"] == []


def test_board_empty_table(two):
    a, _ = two
    r = a.get(P + "/predictions-board")
    assert r.status_code == 200 and r.json()["rows"] == [] and r.json()["strip"]["has_predictions"] is False


def test_drill_private_forecast_not_visible_to_other_owner(two):
    a, b = two
    _pred("MSFT")
    _pred("MSFT", scope="private", owner_scope="user:owner-alice", rec="SELL", reasoning="ALICE-SECRET")
    da = a.get(P + "/predictions-board/MSFT")
    assert da.status_code == 200 and da.json()["own_private_horizons"] == [5]
    assert all(r["recommendation"] == "BUY" for r in da.json()["rows"])          # the shared call stays primary
    db = b.get(P + "/predictions-board/MSFT")
    assert db.status_code == 200 and "ALICE-SECRET" not in db.text and db.json()["own_private_horizons"] == []
    _pred("ONLY", scope="private", owner_scope="user:owner-alice")
    assert a.get(P + "/predictions-board/ONLY").status_code == 200
    assert b.get(P + "/predictions-board/ONLY").status_code == 404
    assert b.get(P + "/predictions-board/bad%20ticker!").status_code == 400


def test_prices_degrade_when_unavailable(two, monkeypatch):
    from portfolio_agent.services.views import predictions_view as pv
    monkeypatch.setattr(pv, "_fetch_price_chart_data", lambda t, p="6mo": None)
    a, _ = two
    r = a.get(P + "/predictions-board/AAPL/prices?period=1mo")
    assert r.status_code == 200 and r.json()["available"] is False
    assert a.get(P + "/predictions-board/AAPL/prices?period=9y").status_code == 422


# ── Validation ───────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _fresh_board_cache():
    from portfolio_agent.services.views import validation_board_view as vb
    vb._CACHE.clear()                      # scorecards are cached 10 min per owner: a test must never see another test's
    yield
    vb._CACHE.clear()


def test_validation_board_groups_are_the_viewers_own(two):
    a, b = two
    for i in range(3):
        _pred("AAPL", day=f"2026-11-0{i + 1}", evaluated=True, outcome="strong_correct", excess=0.02, actual=0.03)
    ja, jb = a.get(P + "/validation-board").json(), b.get(P + "/validation-board").json()
    ga = {g["label"]: g for g in ja["groups"]}
    gb = {g["label"]: g for g in jb["groups"]}
    assert ga["Portfolio"]["has_results"] is True and ga["Portfolio"]["tickers"] == 1
    assert gb["Portfolio"]["has_results"] is False                      # bob holds TSLA: alice's AAPL results are not his
    assert ga["Watchlist"]["has_results"] is False
    assert [c["key"] for c in ga["Portfolio"]["horizons"][0]["items"]] == ["ranking", "direction", "probabilities", "ranges"]


def _ago(n: int) -> str:
    from datetime import date, timedelta
    return (date.today() - timedelta(days=n)).isoformat()


def test_validation_lookback_window_is_adjustable_and_bounded(two):
    a, _ = two
    for n in (3, 5, 40, 41, 42):
        _pred("AAPL", day=_ago(n), evaluated=True, outcome="strong_correct", excess=0.02, actual=0.03)
    days = lambda q: {g["label"]: g["n_dates"] for g in a.get(P + "/validation-board" + q).json()["groups"]}["Portfolio"]
    default = a.get(P + "/validation-board").json()
    assert default["lookback_days"] == 90 and default["min_lookback_days"] == 14 and default["max_lookback_days"] == 365
    assert days("") == 5                                   # all five fall in the default 90 days
    assert days("?lookback_days=14") == 2                  # only the two recent ones
    assert days("?lookback_days=45") == 5
    assert a.get(P + "/validation-board?lookback_days=14").json()["lookback_days"] == 14
    hist = lambda q: a.get(P + "/validation-board/history" + q).json()["total"]
    assert hist("") == 5 and hist("?lookback_days=14") == 2
    for bad in (0, 13, 366, "x"):
        assert a.get(P + f"/validation-board?lookback_days={bad}").status_code == 422
        assert a.get(P + f"/validation-board/history?lookback_days={bad}").status_code == 422
    p1 = a.get(P + "/validation-board/history?limit=1&lookback_days=45").json()
    assert a.get(P + "/validation-board/history?limit=1&lookback_days=14&cursor=" + p1["next_cursor"]).status_code == 400   # cursor is bound to its window


def test_validation_history_scoped_and_paged(two):
    a, b = two
    _pred("AAPL", evaluated=True, outcome="wrong_big", excess=-0.05, actual=-0.04)
    _pred("AAPL", day="2026-11-02", evaluated=True, outcome="strong_correct", excess=0.02, actual=0.03)
    ha = a.get(P + "/validation-board/history").json()
    assert ha["total"] == 2 and {r["group"] for r in ha["items"]} == {"Portfolio"}
    assert a.get(P + "/validation-board/history?wrong_only=true").json()["total"] == 1
    assert b.get(P + "/validation-board/history").json()["total"] == 0
    p1 = a.get(P + "/validation-board/history?limit=1").json()
    assert p1["next_cursor"] and len(p1["items"]) == 1
    assert a.get(P + "/validation-board/history?limit=1&wrong_only=true&cursor=" + p1["next_cursor"]).status_code == 400   # cursor is bound to its filter


def test_validation_board_empty(two):
    a, _ = two
    j = a.get(P + "/validation-board").json()
    assert all(not g["has_results"] for g in j["groups"]) and j["chart_horizon"] is None


def test_plans_empty_and_cap_banner_quiet(two):
    a, _ = two
    assert a.get(P + "/validation-board/plans").json() == {"has_plans": False, "best_horizon": None, "n_dates": None, "level": None,
                                                           "established_dates": None, "columns": [], "rows": [], "details": None}
    assert a.get(P + "/validation-board/cap-banner").json()["recommend"] is False


def test_cap_mode_switch_is_admin_only(app, two):
    a, _ = two                                                         # alice is a member
    assert a.post(P + "/validation-board/cap-mode", headers=csrf_headers(a)).status_code == 403
    adm = _client(app)
    login_as(app, adm, "owner-admin", role="admin")
    r = adm.post(P + "/validation-board/cap-mode", headers=csrf_headers(adm))
    assert r.status_code == 200
    from portfolio_agent.tools.engine_settings_db import get_sim_settings
    assert get_sim_settings()["sim_guardrail_mode"] == "cap"
