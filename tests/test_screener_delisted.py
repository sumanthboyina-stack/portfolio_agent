"""Delisted tickers: unscorable screener signals stop being retried every evening and the ticker leaves the screening universe."""
from __future__ import annotations

import logging

import pytest

import portfolio_agent.tools.db as db_module
from portfolio_agent.tools import screener, universe_db as udb


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "t.db")


def _seed():
    udb.upsert_batch([{"ticker": "GONE", "tier": "extended"}, {"ticker": "LIVE", "tier": "extended"}])
    with udb._db() as c:
        for t in ("GONE", "LIVE"):
            for d in ("-10 days", "-9 days"):
                c.execute("INSERT INTO screening_signals (ticker, tier, signal_date, score) VALUES (?, 'extended', date('now', ?), 2)", (t, d))
        c.commit()


def test_delisted_ticker_is_closed_and_excluded(monkeypatch):
    _seed()
    prices = {"LIVE": 10.0}
    monkeypatch.setattr("portfolio_agent.tools.yfinance_tools.get_close", lambda t, d: prices.get(t))
    monkeypatch.setattr(screener, "_stopped_trading", lambda t: t == "GONE")

    r = screener.evaluate_screener_outcomes(log=logging.getLogger("t"))

    assert r["evaluated"] == 2                                   # LIVE's two rows scored
    assert udb.get_signals_needing_outcome() == []               # GONE's rows no longer pending
    assert "GONE" not in udb.get_tickers(tier="extended") and "LIVE" in udb.get_tickers(tier="extended")
    assert "GONE" in udb.get_tickers(tier="extended", include_delisted=True)
    assert udb.get_delisted_tickers() == ["GONE"]
    # a second run does no lookups for it at all
    calls = []
    monkeypatch.setattr("portfolio_agent.tools.yfinance_tools.get_close", lambda t, d: calls.append(t))
    screener.evaluate_screener_outcomes(log=logging.getLogger("t"))
    assert calls == []


def test_transient_failure_is_retried_not_delisted(monkeypatch):
    _seed()
    monkeypatch.setattr("portfolio_agent.tools.yfinance_tools.get_close", lambda t, d: None)
    monkeypatch.setattr(screener, "_stopped_trading", lambda t: False)       # still trading (or a Yahoo outage)
    screener.evaluate_screener_outcomes(log=logging.getLogger("t"))
    assert len(udb.get_signals_needing_outcome()) == 4 and udb.get_delisted_tickers() == []


def test_clear_delisted_restores_screening():
    _seed()
    udb.mark_delisted("GONE")
    udb.clear_delisted("GONE")
    assert "GONE" in udb.get_tickers(tier="extended")
