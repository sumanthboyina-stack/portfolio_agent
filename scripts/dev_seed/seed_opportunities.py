"""Five days of Opportunity Engine batches, so the Opportunities page shows its trend chips (NEW / returning / streak / rank change / dropped)."""

from __future__ import annotations

from datetime import date, timedelta

# day offset (0 = today) -> [(ticker, recommendation, composite_score)]
BATCHES = {
    4: [("NVDA", "BUY", 7.0), ("MSFT", "BUY", 6.5), ("KO", "BUY", 6.0)],
    3: [("NVDA", "BUY", 7.0), ("MSFT", "BUY", 6.4), ("AMD", "BUY", 5.5)],
    2: [("NVDA", "BUY", 7.1), ("AMD", "BUY", 5.8), ("MSFT", "BUY", 6.2), ("XOM", "BUY", 5.0)],
    1: [("NVDA", "BUY", 7.0), ("PLTR", "BUY", 6.5), ("AMD", "BUY", 5.9), ("XOM", "BUY", 5.0), ("META", "BUY", 4.8)],
    0: [("NVDA", "BUY", 7.2), ("AMD", "BUY", 7.0), ("PLTR", "BUY", 6.1), ("SNOW", "BUY", 5.6), ("KO", "BUY", 5.2), ("XOM", "SELL", 5.0)],
}


def seed(owners: dict[str, str]) -> None:
    from portfolio_agent.tools import prediction_db

    with prediction_db._db() as c:
        for back, rows in BATCHES.items():
            day = (date.today() - timedelta(days=back)).isoformat()
            for t, rec, score in rows:
                c.execute(
                    """INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                       composite_score, conviction_score, trigger_type, prediction_role, reasoning)
                       VALUES (?, datetime('now'), 'x', ?, 21, ?, 'shared_market', 8, ?, 8, 'trending_opportunity', 'champion',
                               'Dev seed: a trending name the panel rated.')""",
                    (t, rec, day, score))
        c.commit()
