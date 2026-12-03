"""Today / Predictions / Validation data for the member (e2e/dashboard.spec.ts, predictions.spec.ts, validation.spec.ts).

Adds its own account (D77770000: NVDA + KO, so NVDA is a >20% concentration), a watchlist name (AMD), shared forecasts (a SELL with a rating
change on NVDA, a STRONG_BUY on KO with a full panel, a BUY on the watched AMD), an unprocessed severity-3 event on NVDA, a risk flag, rolling
metrics, a pipeline run, and ~14 days of evaluated 5-day predictions so the Validation page has a scorecard. Dates are relative to today so
"recent" stays recent. One more owner's data (the admin's own AAPL) proves nothing leaks across owners.
"""

from __future__ import annotations

import json
from datetime import date, timedelta


def seed(owners: dict[str, str]) -> None:
    from portfolio_agent.events import db as events_db
    from portfolio_agent.tools import risk_flags_db, watchlist_db
    from portfolio_agent.tools.db import db_conn
    from portfolio_agent.tools.prediction_db import _db
    from tests_api.seed import init_shared_schema, seed_position

    me, admin = owners["member"], owners["admin"]
    init_shared_schema()
    seed_position(me, "NVDA", 40, number="D77770000", name="Seed Trading", cost=400.0, price=500.0)
    seed_position(me, "KO", 30, number="D77770000", name="Seed Trading", cost=55.0, price=60.0)
    seed_position(admin, "ORCL", 10, number="E88880000", name="Admin Brokerage", cost=100.0, price=120.0)
    with watchlist_db._db() as c:
        c.execute("INSERT INTO watchlist (ticker, added_at, owner) VALUES ('AMD', datetime('now'), ?)", (me,))
        c.commit()

    today = date.today()
    panel = json.dumps({"chen_verdict": "Strong margins (8/10) — earnings beat", "malhotra_verdict": "Fairly valued (6/10) — DCF near price",
                        "webb_verdict": "Analysts raising targets (8/10)", "varga_verdict": "Neutral macro (5/10)",
                        "park_verdict": "Positive headlines (7/10)", "key_debate": "Valuation versus growth"})

    def pred(ticker, rec, h, conv, day, *, prev=None, changed=0, panel_json=None, trigger="scheduled", direction="UP", created=None, reasoning="Seeded reasoning for the e2e flow."):
        with _db() as c:
            c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                         composite_score, conviction_score, reasoning, evaluation_status, model_name, model_provider, prediction_role, trigger_type,
                         predicted_direction, predicted_return_low, predicted_return_high, fundamental_score, valuation_score, research_score,
                         macro_score, news_score, p_strong_down, p_moderate_down, p_flat, p_moderate_up, p_strong_up, start_price, pt_mean,
                         changed_from_previous, previous_prediction, panel_summary, system_version, risk_segment)
                         VALUES (?, COALESCE(?, datetime('now')), ?, ?, ?, ?, 'shared_market', ?, ?, ?, ?, 'pending', 'seed-model', 'seed', 'champion', ?, ?,
                                 -1.5, 4.0, 7, 6, 8, 5, 7, 5, 10, 20, 40, 25, 100, 112, ?, ?, ?, 'v1.0', 'large_cap')""",
                      (ticker, created, "BULLISH" if direction == "UP" else "BEARISH", rec, h, day, conv, 7.2 if rec != "SELL" else 3.1, conv, reasoning,
                       trigger, direction, changed, prev, panel_json, ))
            c.commit()

    d0 = today.isoformat()
    pred("NVDA", "SELL", 5, 9, d0, prev="HOLD", changed=1, direction="DOWN", reasoning="Valuation stretched after the run-up.")
    pred("NVDA", "SELL", 21, 8, d0, direction="DOWN")
    pred("KO", "STRONG_BUY", 5, 9, d0, panel_json=panel)
    pred("KO", "STRONG_BUY", 21, 8, d0, panel_json=panel)
    pred("AMD", "BUY", 5, 8, d0)
    pred("KO", "HOLD", 5, 6, (today - timedelta(days=1)).isoformat(), created=f"{(today - timedelta(days=1)).isoformat()} 06:00:00")     # a second day, so "Why did it change?" has history
    pred("DISC", "BUY", 5, 8, d0, trigger="trending_opportunity")

    with events_db._db() as c:
        c.execute("INSERT INTO trigger_events (detected_at, ticker, event_type, severity, source, summary, processed) "
                  "VALUES (datetime('now'), 'NVDA', 'earnings_surprise', 3, 'seed', 'NVDA guidance cut reported', 0)")
        c.commit()
    risk_flags_db.upsert_risk_flag("NVDA", d0, "risk", True, 8, "Single-name concentration", json.dumps(
        {"sector": "Technology", "sector_concentration_pct": 40, "summary": "Heavy tech exposure."}), "seed", owner=me)

    with db_conn() as c:
        c.execute("INSERT OR REPLACE INTO metrics_rolling (metric_date, horizon_days, segment, system_version, lookback_days, directional_accuracy, "
                  "in_range_pct, brier_score, num_predictions, computed_at) VALUES (?, 5, 'large_cap', 'v1.0', 90, 0.58, 0.5, 0.21, 64, datetime('now'))", (d0,))
        c.execute("INSERT OR IGNORE INTO pipeline_runs (run_id, job_type, started_at, finished_at, status, trigger_source) "
                  "VALUES ('seed-run', 'morning', datetime('now', '-3 hours'), datetime('now', '-2 hours'), 'completed', 'cli')")
        c.commit()

    # Evaluated 5-day history on the member's tickers and the discovery name, enough dates for a scorecard and the history table.
    with _db() as c:
        for i in range(14):
            day = (today - timedelta(days=40 - i * 2)).isoformat()
            for t, trig in (("NVDA", "scheduled"), ("KO", "scheduled"), ("AMD", "scheduled"), ("DISC", "trending_opportunity")):
                ok = (i + len(t)) % 3 != 0
                rec = "BUY" if (i + len(t)) % 2 == 0 else "SELL"
                actual = (0.03 if ok else -0.02) * (1 if rec == "BUY" else -1)
                c.execute("""INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, evaluation_date, scope,
                             confidence, composite_score, conviction_score, evaluation_status, outcome, actual_return, excess_return, benchmark_return,
                             model_name, prediction_role, trigger_type, predicted_direction, actual_direction, predicted_return_low,
                             predicted_return_high, in_predicted_range, p_strong_down, p_moderate_down, p_flat, p_moderate_up, p_strong_up,
                             start_price, system_version, brier_score)
                             VALUES (?, ? || ' 06:00:00', 'x', ?, 5, ?, ?, 'shared_market', 7, ?, ?, 'evaluated', ?, ?, ?, 0.005, 'seed-model', 'champion',
                                     ?, ?, ?, -1.0, 4.0, ?, 5, 10, 25, 40, 20, 100, 'v1.0', 0.2)""",
                          (t, day, rec, day, (date.fromisoformat(day) + timedelta(days=7)).isoformat(), 5.0 + i * 0.1, 6 + (i % 4),
                           "correct" if ok else "wrong", actual, actual - 0.005, trig, "UP" if rec == "BUY" else "DOWN",
                           "UP" if actual > 0 else "DOWN", 1 if ok else 0))
        c.commit()
