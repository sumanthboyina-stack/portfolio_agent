"""Phase 3 slice C: predictions + validation. Private forecasts never cross owners (drill-down gap), empty-table case, finding 10/11."""
from __future__ import annotations

import pytest

from portfolio_agent.tools.prediction_db import _db
from tests_api.conftest import _client
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"


def _pred(ticker, scope="shared_market", owner_scope=None, rec="BUY", day="2026-12-01", evaluated=False, reasoning="r"):
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope,
                     owner_scope, confidence, composite_score, conviction_score, reasoning, evaluation_status, outcome, model_name,
                     prediction_role)
                     VALUES (?, datetime('now'), 'x', ?, 5, ?, ?, ?, 8, 1.0, 8, ?, ?, ?, 'm', 'champion')""",
                  (ticker, rec, day, scope, owner_scope, reasoning, "evaluated" if evaluated else "pending",
                   "strong_correct" if evaluated else None))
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
    assert client.get(P + "/predictions").status_code == 401
    assert client.get(P + "/predictions/AAPL").status_code == 401
    assert client.get(P + "/validation").status_code == 401


def test_empty_predictions_table_is_an_empty_page_not_a_crash(two):
    a, _ = two
    r = a.get(P + "/predictions")
    assert r.status_code == 200 and r.json() == {"items": [], "next_cursor": None, "total": 0}


def test_private_forecast_visible_to_owner_only_list_and_detail(two):
    a, b = two
    _pred("MSFT")                                              # shared
    _pred("MSFT", scope="private", owner_scope="user:owner-alice", rec="SELL", reasoning="ALICE-SECRET")
    la = a.get(P + "/predictions").json()["items"]
    lb = b.get(P + "/predictions").json()["items"]
    assert {(i["recommendation"], i["is_own_private"]) for i in la} == {("BUY", False), ("SELL", True)}
    assert [(i["recommendation"], i["is_own_private"]) for i in lb] == [("BUY", False)]
    db = b.get(P + "/predictions/MSFT")
    assert db.status_code == 200 and "ALICE-SECRET" not in db.text and all(not x["is_own_private"] for x in db.json()["latest"])
    assert "ALICE-SECRET" in a.get(P + "/predictions/MSFT").text


def test_detail_unknown_or_other_owner_only_ticker_is_404(two):
    a, b = two
    _pred("ZZZZ", scope="private", owner_scope="user:owner-alice")
    assert a.get(P + "/predictions/ZZZZ").status_code == 200
    assert b.get(P + "/predictions/ZZZZ").status_code == 404
    assert b.get(P + "/predictions/NOPE").status_code == 404
    assert b.get(P + "/predictions/bad%20ticker!").status_code == 400


def test_score_change_breakdown_ignores_other_owners_private_rows(two):
    from portfolio_agent.tools.prediction_db import get_score_change_breakdown
    _pred("QQQ", day="2026-11-30")
    _pred("QQQ", day="2026-12-01")
    _pred("QQQ", scope="private", owner_scope="user:owner-alice", day="2026-12-02", rec="STRONG_SELL")
    assert get_score_change_breakdown("QQQ", owner="owner-bob")["today"]["as_of_date"] == "2026-12-01"
    assert get_score_change_breakdown("QQQ")["today"]["as_of_date"] == "2026-12-01"
    assert get_score_change_breakdown("QQQ", owner="owner-alice")["today"]["as_of_date"] == "2026-12-02"


def test_list_paginates_and_validates_params(two):
    a, _ = two
    for i in range(5):
        _pred(f"T{i}")
    j = a.get(P + "/predictions?limit=2").json()
    assert len(j["items"]) == 2 and j["total"] == 5 and j["next_cursor"]
    assert a.get(P + "/predictions?limit=500").status_code in (400, 422)
    assert a.get(P + "/predictions?min_conviction=99").status_code == 422
    assert a.get(P + "/predictions?as_of=notadate").status_code == 422


def test_validation_empty_book_is_empty_not_everyone(app, two):
    a, b = two
    for i in range(3):
        _pred(f"V{i}", evaluated=True, day="2026-11-25")
    assert len(a.get(P + "/validation?segment=All").json()["rows"]) == 1          # shared book, aggregated
    carol = _client(app)
    login_as(app, carol, "owner-carol")                         # owns nothing
    # no tickers of my own -> "Portfolio" is empty, not the whole shared book (finding 10)
    assert carol.get(P + "/validation?segment=Portfolio").json()["rows"] == []
    assert carol.get(P + "/validation?segment=My%20Tickers").json()["rows"] == []
    assert carol.get(P + "/validation?segment=All").json()["rows"] != []


def test_validation_lookback_is_a_bounded_int_and_segment_enumerated(two):
    a, _ = two
    for q in ("lookback_days=0", "lookback_days=99999", "lookback_days=1%3BDROP", "segment=x%27--"):
        assert a.get(P + "/validation?" + q).status_code == 422, q
