"""
Pipeline-output browser (admin Database page): FIXED, NAMED, read-only queries. Nothing here accepts
SQL, a table name or a column name from a caller -- only dates, a row limit and a model-tier choice
that is validated against a closed set. These read pipeline output across ALL owners by design;
callers must gate them behind an admin check (Phase 5 puts the same gate on the API routes).
"""

from __future__ import annotations

from datetime import date

from portfolio_agent.tools import db as _dbmod
from portfolio_agent.tools.prediction_db import SHARED_SCOPES, scope_clause
from portfolio_agent.tools.db import db_conn

MODEL_TIERS = ("All models", "Higher reasoning", "Lower reasoning")

_HIGHER_MODELS = ('Claude-Sonnet', 'GPT-4o', 'Claude-Sonnet + GPT-4o', 'DeepSeek-Chat', 'Mistral-Large', 'Magistral-Medium', 'OR-Grok-4.3', 'OR-Qwen3.7-Max')
_HIGHER_PROVIDERS = ('anthropic', 'openai', 'deepseek')

# name -> (table, date column, extra fixed WHERE). The only tables count_rows() will touch.
_COUNT_SPECS: dict[str, tuple[str, str, str]] = {
    "fundamentals": ("fundamentals", "as_of_date", ""),
    "news": ("news_daily_update", "as_of_date", "row_type = 'ticker'"),
    "research": ("research", "as_of_date", ""),
    "predictions": ("predictions", "as_of_date", ""),
    "holdings": ("holdings", "as_of_date", ""),
    "validation_metrics": ("metrics_rolling", "metric_date", ""),
}


def db_exists() -> bool:
    return _dbmod.DB_PATH.exists()


def available_dates() -> list[str]:
    """All distinct dates that have data across the main tables, newest first ([today] if none)."""
    today = date.today().isoformat()
    if not db_exists():
        return [today]
    queries = [
        "SELECT DISTINCT DATE(as_of_date)   FROM fundamentals",
        "SELECT DISTINCT DATE(as_of_date)     FROM news_daily_update",
        "SELECT DISTINCT DATE(as_of_date)     FROM research",
        "SELECT DISTINCT DATE(as_of_date)    FROM predictions",
        "SELECT DISTINCT DATE(as_of_date)    FROM holdings",
        "SELECT DISTINCT DATE(metric_date)   FROM metrics_rolling",
    ]
    dates: set[str] = set()
    try:
        with db_conn() as c:
            for q in queries:
                try:
                    for row in c.execute(q).fetchall():
                        if row[0]:
                            dates.add(row[0])
                except Exception:
                    pass
    except Exception:
        pass
    return sorted(dates, reverse=True) if dates else [today]


def count_rows(view: str, date_from: str, date_to: str) -> int:
    """Row count for one of the named views (see _COUNT_SPECS) between two dates, inclusive. 0 on any error."""
    spec = _COUNT_SPECS.get(view)
    if spec is None:
        raise ValueError(f"unknown view: {view!r}")
    table, date_col, extra = spec
    try:
        where = f"DATE({date_col}) BETWEEN ? AND ?" + (f" AND {extra}" if extra else "")
        with db_conn() as c:
            return c.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", [date_from, date_to]).fetchone()[0]
    except Exception:
        return 0


def _tier_sql(tier: str) -> tuple[str, list]:
    if tier not in MODEL_TIERS:
        raise ValueError(f"unknown model tier: {tier!r}")
    if tier == "All models":
        return "1=1", []
    ph = ",".join("?" * len(_HIGHER_MODELS))
    neg = "NOT " if tier == "Lower reasoning" else ""
    return (f"{neg}(model_name IN ({ph}) OR model_provider IN (?,?,?))",
            list(_HIGHER_MODELS) + list(_HIGHER_PROVIDERS))


def fundamentals_rows(date_from: str, date_to: str) -> list[dict]:
    with db_conn() as c:
        rows = c.execute(
            """SELECT ticker, as_of_date, filing_type, filing_date,
                       revenue_growth_yoy_pct, net_margin, fcf, debt_to_equity,
                       fundamental_score, summary, key_strengths, key_risks,
                       model_name, model_provider
               FROM fundamentals
               WHERE DATE(as_of_date) BETWEEN ? AND ?
               ORDER BY ticker""",
            [date_from, date_to],
        ).fetchall()
    return [dict(r) for r in rows]


def news_rows(date_from: str, date_to: str) -> list[dict]:
    with db_conn() as c:
        news_cols = {r[1] for r in c.execute("PRAGMA table_info(news_daily_update)").fetchall()}
        model_sel = ", model_name, model_provider" if "model_name" in news_cols else ", NULL as model_name, NULL as model_provider"
        rows = c.execute(
            f"""SELECT as_of_date, ticker, sentiment, sentiment_score,
                       headline_1, headline_2, top_themes, trending,
                       source, impacted_tickers
                       {model_sel}
               FROM news_daily_update
               WHERE row_type = 'ticker' AND DATE(as_of_date) BETWEEN ? AND ?
               ORDER BY ticker""",
            [date_from, date_to],
        ).fetchall()
    return [dict(r) for r in rows]


def research_rows(date_from: str, date_to: str) -> list[dict]:
    with db_conn() as c:
        rows = c.execute(
            """SELECT ticker, as_of_date, consensus, rec_trend, consensus_mean,
                       num_analysts, price_target_avg, price_target_median,
                       price_target_high, price_target_low,
                       current_price, upside_to_mean_pct,
                       latest_upgrade_date, research_score,
                       highlights, summary, last_llm_run_date,
                       model_name, model_provider
               FROM research
               WHERE DATE(as_of_date) BETWEEN ? AND ?
               ORDER BY research_score DESC NULLS LAST, ticker""",
            [date_from, date_to],
        ).fetchall()
    return [dict(r) for r in rows]


def prediction_rows(date_from: str, date_to: str) -> list[dict]:
    """Shared forecasts only: an owner's private chat forecast is never part of the pipeline-data viewer."""
    sc, sp = scope_clause(SHARED_SCOPES)
    with db_conn() as c:
        rows = c.execute(
            f"""SELECT as_of_date, ticker, created_at, prediction, recommendation,
                       confidence, composite_score,
                       fundamental_score, research_score, macro_score, news_score,
                       horizon_days, trigger_type, trigger_event_id,
                       reasoning, panel_summary,
                       changed_from_previous, previous_prediction, model_name
               FROM predictions
               WHERE DATE(as_of_date) BETWEEN ? AND ? AND {sc}
               ORDER BY composite_score DESC NULLS LAST, ticker""",
            [date_from, date_to, *sp],
        ).fetchall()
    return [dict(r) for r in rows]


def holdings_rows(date_from: str, date_to: str) -> list[dict]:
    """Every owner's holdings rows (admin view of raw pipeline snapshots)."""
    with db_conn() as c:
        rows = c.execute(
            """SELECT ticker, description, shares, avg_cost, cost_basis_total,
                      current_price, current_value, account_name, account_type,
                      broker, sector, as_of_date, synced_at
               FROM holdings
               WHERE DATE(as_of_date) BETWEEN ? AND ?
               ORDER BY current_value DESC NULLS LAST""",
            [date_from, date_to],
        ).fetchall()
    return [dict(r) for r in rows]


def evaluated_prediction_rows(date_from: str, date_to: str, tier: str = "All models") -> list[dict]:
    tier_sql, tier_params = _tier_sql(tier)
    sc, sp = scope_clause(SHARED_SCOPES)
    with db_conn() as c:
        rows = c.execute(
            f"""SELECT DATE(evaluated_at) as validated_at,
                       ticker, DATE(as_of_date) as pred_date, horizon_days,
                       model_name, model_provider,
                       predicted_direction, actual_direction, outcome,
                       ROUND(brier_score, 4)   as brier_score,
                       ROUND(log_loss, 4)       as log_loss,
                       ROUND(excess_return * 100, 2) as excess_return_pct,
                       conviction_score,
                       CASE WHEN in_predicted_range = 1 THEN 'Yes' ELSE 'No' END as in_range,
                       ROUND(predicted_return_low, 2)  as pred_low,
                       ROUND(predicted_return_high, 2) as pred_high,
                       ROUND(actual_return * 100, 2)   as actual_return_pct,
                       evaluated_at
               FROM predictions
               WHERE evaluation_status = 'evaluated'
                 AND DATE(as_of_date) BETWEEN ? AND ?
                 AND {tier_sql} AND {sc}
               ORDER BY as_of_date DESC, ticker""",
            [date_from, date_to] + tier_params + list(sp),
        ).fetchall()
    return [dict(r) for r in rows]


def trigger_events(limit: int = 500) -> list[dict] | None:
    """Newest trigger events; None when the trigger_events table doesn't exist yet."""
    limit = max(1, min(int(limit), 500))
    with db_conn() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(trigger_events)").fetchall()}
        if "id" not in cols:
            return None
        rows = c.execute(
            """SELECT id, detected_at, ticker, event_type, severity, source,
                      summary, processed, processed_at, prediction_id
               FROM trigger_events
               ORDER BY detected_at DESC
               LIMIT ?""",
            [limit],
        ).fetchall()
    return [dict(r) for r in rows]


def trigger_breakdown_7d() -> list[dict]:
    with db_conn() as c:
        rows = c.execute(
            """SELECT COALESCE(trigger_type, 'none') as trigger_type, COUNT(*) AS cnt
               FROM predictions
               WHERE as_of_date >= date('now', '-7 days')
               GROUP BY trigger_type
               ORDER BY cnt DESC"""
        ).fetchall()
    return [dict(r) for r in rows]
