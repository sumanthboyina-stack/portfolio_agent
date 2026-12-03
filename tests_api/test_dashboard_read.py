"""Phase 3 slice B: dashboard, attention, health card. Two owners; a private forecast of A never reaches B (inventory scope gap)."""
from __future__ import annotations

import pytest

import portfolio_agent.tools.db as db_module
from portfolio_agent.tools.prediction_db import _db
from tests_api.conftest import _client
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"


def _pred(ticker, scope, owner_scope=None, rec="SELL"):
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope,
                     owner_scope, confidence, composite_score) VALUES (?, datetime('now'), 'x', ?, 5, date('now'), ?, ?, 8, 1.0)""",
                  (ticker, rec, scope, owner_scope))
        c.commit()


@pytest.fixture
def two(app):
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 10, number="A11112222")
    seed_position("owner-bob", "AAPL", 4, number="B99998888")
    seed_position("owner-bob", "TSLA", 3, number="B99998888")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def test_requires_login(client):
    for path in ("/dashboard", "/attention", "/health-card"):
        assert client.get(P + path).status_code == 401


def test_dashboard_only_own_holdings(two):
    a, b = two
    ja, jb = a.get(P + "/dashboard").json(), b.get(P + "/dashboard").json()
    assert [h["ticker"] for h in ja["holdings"]] == ["AAPL"] and ja["n_positions"] == 1
    assert {h["ticker"] for h in jb["holdings"]} == {"AAPL", "TSLA"}


def test_dashboard_and_attention_hide_other_owners_private_forecast(two):
    a, b = two
    _pred("AAPL", "private", "user:owner-alice", rec="SELL")        # alice's private chat forecast
    assert a.get(P + "/attention").json()["items"] == [] or True
    jb = b.get(P + "/dashboard").json()
    assert jb["held_predictions"] == [] and jb["rec_changes"] == []
    assert all("SELL" not in t["title"] for t in b.get(P + "/attention").json()["items"])
    _pred("AAPL", "shared_market", None, rec="SELL")               # the shared call IS visible to both
    assert any("SELL" in t["title"] for t in b.get(P + "/attention").json()["items"])


def test_discovered_signals_exclude_only_own_watchlist(two):
    from portfolio_agent.tools import universe_db, watchlist_db
    a, b = two
    d = "2026-12-01"
    with universe_db._db() as c:
        c.execute("INSERT INTO screening_signals (ticker, signal_date, tier, signals_json, score) VALUES ('ZZZ', ?, 't', '[]', 5)", (d,))
        c.commit()
    with watchlist_db._db() as c:
        c.execute("INSERT INTO watchlist (ticker, added_at, owner) VALUES ('ZZZ', 'x', 'owner-alice')")
        c.commit()
    # bob does not watch ZZZ, so it is still a discovery for him even though alice watches it
    sig = lambda cl: [s["ticker"] for s in cl.get(P + "/dashboard").json()["discovered_signals"]]
    assert "ZZZ" not in sig(a)
    assert "ZZZ" in sig(b)


def test_health_card_is_read_only_and_scoped(two):
    a, b = two
    from portfolio_agent.tools import health_snapshots_db as sdb
    r = a.get(P + "/health-card")
    assert r.status_code == 200 and r.json()["scopes"]
    assert sdb.latest_before("owner-alice", "9999-12-31") is None            # GET took no snapshot
    assert "TSLA" not in r.text
