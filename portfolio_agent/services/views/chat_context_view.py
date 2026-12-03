"""
Read helpers the chat surface needs that aren't owned by a service: the set of tickers the pipeline
has fundamentals for (ticker-extraction allow-list) and a ticker's recent news rows (analysis plan).
Both read shared market data -- nothing here is owner-scoped.
"""

from __future__ import annotations

from datetime import date, timedelta

from portfolio_agent.tools import db as _dbmod
from portfolio_agent.tools.db import db_conn


def fundamentals_tickers() -> set[str]:
    """Upper-cased tickers that have a fundamentals row. Empty if the DB is missing or unreadable."""
    if not _dbmod.DB_PATH.exists():
        return set()
    try:
        with db_conn() as conn:
            rows = conn.execute("SELECT DISTINCT ticker FROM fundamentals").fetchall()
        return {r[0].upper() for r in rows if r[0]}
    except Exception:
        return set()


def recent_ticker_news(ticker: str, days: int = 7) -> list[dict]:
    """News rows for *ticker* in the last *days* days, newest first. Raises on DB failure (caller reports 'DB unavailable')."""
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    with db_conn() as conn:
        rows = conn.execute(
            """SELECT date, headline_1, headline_2, sentiment, sentiment_score, top_themes, trending
               FROM news_daily_update WHERE ticker=? AND date>=? AND row_type='ticker'
               ORDER BY date DESC""",
            [ticker, cutoff],
        ).fetchall()
    return [dict(r) for r in rows]
