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


def _trend_fixture():
    for t, r, s in (("AAA", "BUY", 5.0), ("OLD", "BUY", 6.0)):
        _opp_on("2026-12-07", t, r, s)
    _opp_on("2026-12-08", "AAA", "BUY", 5.0)
    for t, r, s in (("BBB", "BUY", 6.0), ("DROP1", "BUY", 5.5), ("LOWR", "BUY", 5.0)):
        _opp_on("2026-12-09", t, r, s)
    for t, r, s in (("AAA", "BUY", 7.0), ("BBB", "BUY", 6.0), ("NEW1", "BUY", 5.8), ("DROP1", "SELL", 5.5), ("LOWR", "BUY", 4.0)):
        _opp_on("2026-12-10", t, r, s)


def test_each_pick_says_how_it_relates_to_earlier_batches(two):
    a, _ = two
    _trend_fixture()
    j = a.get(P + "/opportunities?top_n=3").json()
    assert j["previous"] == "2026-12-09"
    by = {i["ticker"]: i for i in j["items"]}
    assert [i["ticker"] for i in j["items"]] == ["AAA", "BBB", "NEW1"]
    # AAA qualified on 12-07 and 12-08, skipped 12-09 → returning, last seen 12-08, streak restarts at 1.
    assert (by["AAA"]["trend"], by["AAA"]["streak"], by["AAA"]["last_seen"], by["AAA"]["prev_rank"]) == ("returning", 1, "2026-12-08", None)
    # BBB was #1 yesterday, #2 today (AAA's score jumped past it); two batches in a row.
    assert (by["BBB"]["trend"], by["BBB"]["streak"], by["BBB"]["prev_rank"], by["BBB"]["rank_change"]) == ("continuing", 2, 1, -1)
    assert (by["NEW1"]["trend"], by["NEW1"]["streak"], by["NEW1"]["last_seen"]) == ("new", 1, None)


def test_streak_counts_consecutive_batches(two):
    a, _ = two
    for d in ("2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"):
        _opp_on(d, "STK")
    i = a.get(P + "/opportunities").json()["items"][0]
    assert (i["trend"], i["streak"]) == ("continuing", 4)
    old = a.get(P + "/opportunities?date=2026-12-08").json()["items"][0]      # as of that day, not today
    assert (old["trend"], old["streak"]) == ("continuing", 2)


def test_dropped_lists_what_left_the_list_and_why(two):
    a, _ = two
    _trend_fixture()
    j = a.get(P + "/opportunities?top_n=3").json()
    d = {x["ticker"]: x for x in j["dropped"]}
    assert set(d) == {"DROP1", "LOWR"}
    assert (d["DROP1"]["now"], d["DROP1"]["recommendation"], d["DROP1"]["prev_rank"]) == ("no_longer_qualifies", "SELL", 2)
    assert (d["LOWR"]["now"], d["LOWR"]["prev_rank"]) == ("ranked_lower", 3)
    assert "BBB" not in d


def test_the_first_batch_has_nothing_to_compare_with(two):
    a, _ = two
    _opp_on("2026-12-10", "ONLY")
    j = a.get(P + "/opportunities").json()
    i = j["items"][0]
    assert j["previous"] is None and j["dropped"] == [] and i["trend"] is None and i["streak"] == 0 and i["rank_change"] is None


def test_a_restricted_name_is_withheld_not_reported_as_dropped(two):
    a, b = two
    _trend_fixture()
    add_restricted("DROP1", "alice insider", "owner-alice")
    ja, jb = a.get(P + "/opportunities?top_n=3").json(), b.get(P + "/opportunities?top_n=3").json()
    assert "DROP1" not in {x["ticker"] for x in ja["dropped"]} and "alice insider" not in a.get(P + "/opportunities?top_n=3").text
    assert "DROP1" in {x["ticker"] for x in jb["dropped"]}


# ── what a pick rests on ─────────────────────────────────────────────────────
PANEL = {"chen_verdict": "BULLISH (8/10) — Revenue growth is strong.", "malhotra_verdict": "NEUTRAL (5/10) — No valuation data in DB.",
         "webb_verdict": "BULLISH (8/10) — Consensus is buy with 29% upside.", "varga_verdict": "NEUTRAL (6/10) — Policy is a mild headwind.",
         "park_verdict": "BEARISH (3/10) — Headlines are negative."}


def _opp_with_panel(ticker, score=6.0):
    import json
    with _db() as c:
        c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                     composite_score, conviction_score, trigger_type, prediction_role, reasoning, panel_summary)
                     VALUES (?, datetime('now'), 'x', 'BUY', 21, date('now'), 'shared_market', 8, ?, 8, 'trending_opportunity', 'champion', 'why', ?)""",
                  (ticker, score, json.dumps(PANEL)))
        c.commit()


def _seed_backing(ticker, *, valuation=True, research=True, technical=True, fundamentals=True, news=True):
    from portfolio_agent.tools import fundamentals_db, news_db, research_db, risk_flags_db, valuation_db
    if valuation:
        with valuation_db._db() as c:
            c.execute("INSERT INTO valuation (ticker, as_of_date, current_price, intrinsic_base, expected_value, margin_of_safety_pct, valuation_label) "
                      "VALUES (?, date('now'), 100, 140, 135, 26.0, 'UNDERVALUED')", (ticker,))
            c.commit()
    if research:
        with research_db._db() as c:
            c.execute("INSERT INTO research (ticker, as_of_date, consensus, num_analysts, price_target_avg, upside_to_mean_pct) VALUES (?, date('now'), 'buy', 31, 130, 30.0)", (ticker,))
            c.commit()
    if technical:
        with risk_flags_db._db() as c:
            c.execute("INSERT INTO risk_flags (ticker, as_of_date, source, owner, flag, score, summary, raw_json) VALUES (?, date('now'), 'technical', '', 1, 3, 'Downtrend.', "
                      "'{\"primary_trend\": \"DOWNTREND\", \"momentum\": \"BEARISH\"}')", (ticker,))
            c.commit()
    if fundamentals:
        with fundamentals_db._db() as c:
            c.execute("INSERT INTO fundamentals (ticker, as_of_date) VALUES (?, date('now'))", (ticker,))
            c.commit()
    if news:
        with news_db._db() as c:
            c.execute("INSERT INTO news_daily_update (as_of_date, ticker, row_type) VALUES (date('now'), ?, 'ticker')", (ticker,))
            c.commit()


def test_each_pick_carries_its_panel_valuation_analysts_and_flags(two):
    a, _ = two
    _opp_with_panel("FULL")
    _seed_backing("FULL")
    i = a.get(P + "/opportunities").json()["items"][0]
    assert [p["key"] for p in i["panel"]] == ["fundamentals", "valuation", "research", "macro", "news"]
    assert (i["panel"][0]["stance"], i["panel"][0]["score"]) == ("BULLISH", 8.0) and i["panel"][4]["stance"] == "BEARISH"
    assert i["panel"][2]["text"].startswith("Consensus is buy")
    assert (i["valuation"]["label"], i["valuation"]["margin_of_safety_pct"]) == ("UNDERVALUED", 26.0)
    assert (i["analyst"]["consensus"], i["analyst"]["num_analysts"], i["analyst"]["upside_to_mean_pct"]) == ("buy", 31, 30.0)
    t = next(f for f in i["flags"] if f["source"] == "technical")
    assert t["flag"] is True and t["trend"] == "DOWNTREND" and t["momentum"] == "BEARISH"
    assert i["data_gaps"] == [] and i["limited_data"] is False


def test_a_pick_judged_on_thin_data_says_so(two):
    a, _ = two
    _opp_with_panel("THIN")                                  # nothing stored for it at all
    _opp_with_panel("NODCF", score=5.0)
    _seed_backing("NODCF", valuation=False)                  # only the DCF is missing
    by = {i["ticker"]: i for i in a.get(P + "/opportunities").json()["items"]}
    assert by["THIN"]["limited_data"] is True and set(by["THIN"]["data_gaps"]) == {"fundamentals", "research", "valuation", "news"}
    assert by["THIN"]["valuation"] is None and by["THIN"]["analyst"] is None and by["THIN"]["flags"] == []
    assert by["NODCF"]["data_gaps"] == ["valuation"] and by["NODCF"]["limited_data"] is False


def test_the_viewers_own_risk_flag_is_theirs_alone(two):
    from portfolio_agent.tools import risk_flags_db
    a, b = two
    _opp_with_panel("AAPL")
    with risk_flags_db._db() as c:
        c.execute("INSERT INTO risk_flags (ticker, as_of_date, source, owner, flag, score, summary) VALUES ('AAPL', date('now'), 'risk', 'owner-alice', 1, 2, 'alice concentration')")
        c.commit()
    src = lambda cl: {f["source"] for f in cl.get(P + "/opportunities").json()["items"][0]["flags"]}
    assert "risk" in src(a) and "risk" not in src(b)
    assert "alice concentration" not in b.get(P + "/opportunities").text


def test_picks_and_screener_signals_carry_the_company_name(two, monkeypatch):
    from portfolio_agent.tools import company_names, universe_db
    monkeypatch.setattr(company_names, "get_company_names", lambda ts: {t.upper(): f"{t.upper()} CORP" for t in ts if t.upper() != "NONAME"})
    a, _ = two
    _opp("NVDA")
    _opp("NONAME", score=4.0)
    with universe_db._db() as c:
        c.execute("INSERT INTO screening_signals (ticker, signal_date, tier, signals_json, score) VALUES ('AMD', '2026-12-01', 't', '[\"x\"]', 5)")
        c.commit()
    by = {i["ticker"]: i["company_name"] for i in a.get(P + "/opportunities").json()["items"]}
    assert by["NVDA"] == "NVDA CORP" and by["NONAME"] is None
    assert a.get(P + "/screener").json()["items"][0]["company_name"] == "AMD CORP"
