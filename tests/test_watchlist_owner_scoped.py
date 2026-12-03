"""Watchlist writes are per owner: two owners can watch the same ticker, each cap and removal is their own, and a legacy single-key table migrates."""
from __future__ import annotations

import sqlite3

import pytest

import portfolio_agent.tools.db as db_module
from portfolio_agent.services.context import RequestContext, _mint_identity_for_tests
from portfolio_agent.tools import watchlist_db as w


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "t.db")


def _ctx(owner):
    return RequestContext(identity=_mint_identity_for_tests(owner), source="test")


def test_two_owners_can_watch_the_same_ticker():
    a, b = _ctx("alice"), _ctx("bob")
    assert w.add_tickers_for(a, ["NVDA", "AMD"])[0] == ["NVDA", "AMD"]
    assert w.add_tickers_for(b, ["NVDA"])[0] == ["NVDA"]
    assert w.load_watchlist_tickers_for(a) == ["AMD", "NVDA"] and w.load_watchlist_tickers_for(b) == ["NVDA"]
    assert w.list_owners_watching("NVDA") == ["alice", "bob"]


def test_remove_only_touches_own_rows_and_cap_is_per_owner():
    a, b = _ctx("alice"), _ctx("bob")
    w.add_tickers_for(a, ["NVDA"])
    w.add_tickers_for(b, ["NVDA"])
    w.remove_tickers_for(a, ["NVDA", "nvda"])
    assert w.load_watchlist_tickers_for(a) == [] and w.load_watchlist_tickers_for(b) == ["NVDA"]
    added, warn = w.add_tickers_for(a, ["A1", "A2", "A3"], cap=2)
    assert added == ["A1", "A2"] and warn
    assert w.add_tickers_for(b, ["B1"], cap=2)[0] == ["B1"]          # bob's cap is not eaten by alice's rows


def test_legacy_single_key_table_is_migrated_without_losing_rows():
    path = db_module.DB_PATH
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE watchlist (ticker TEXT PRIMARY KEY, added_at TEXT NOT NULL, owner TEXT)")
        c.execute("INSERT INTO watchlist VALUES ('OLD', 'x', 'alice'), ('NULLOWN', 'x', NULL)")
    a = _ctx("alice")
    assert w.load_watchlist_tickers_for(a) == ["OLD"]
    w.add_tickers_for(_ctx("bob"), ["OLD"])                           # impossible under the old single-column key
    assert w.list_owners_watching("OLD") == ["alice", "bob"]
