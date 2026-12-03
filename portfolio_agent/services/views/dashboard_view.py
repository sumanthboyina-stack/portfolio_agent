"""
Daily Command Center data load (single pass). Everything the dashboard reads from the DB for one
owner: held positions + latest predictions, fired events, freshness, last pipeline run, newly
promoted screener signals. The Streamlit page wraps this in st.cache_data; a future API endpoint
calls it directly. No Streamlit imports here.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from portfolio_agent.tools import db as _dbmod
from portfolio_agent.tools.prediction_db import (
    LATEST_EDGES_ONLY as _LATEST_EDGES,
    SHARED_SCOPES as _SHARED_SCOPES,
    not_challenger_sql as _not_challenger_sql,
    scope_clause as _scope_clause,
)

# The dashboard shows the shared forecast only: another owner's private chat forecast must never surface here.
_SC, _SP = _scope_clause(_SHARED_SCOPES)


def load_dashboard(owner: str) -> dict:
    if not _dbmod.DB_PATH.exists():
        return {"no_db": True}
    from portfolio_agent.tools.db import db_conn
    from portfolio_agent.tools.holdings_db import get_portfolio_by_owner

    ago2d   = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    ago3d   = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
    stale10 = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")

    portfolio = get_portfolio_by_owner(owner)
    portfolio_id = portfolio["portfolio_id"] if portfolio else None
    # A real logged-in owner with no portfolio yet gets an empty dashboard,
    # never someone else's — see the holdings query's WHERE clause below.

    d: dict = {}
    with db_conn() as c:

        # ── Holdings ────────────────────────────────────────────────────────
        # SUM() skips NULL current_value on its own — an unpriced position stays
        # unknown (counted in n_unvalued) instead of silently becoming $0.
        # Cash is not in the holdings table at all, so this is securities only.
        cols = {r[1] for r in c.execute("PRAGMA table_info(holdings)").fetchall()}
        price_col = "MIN(price_as_of)" if "price_as_of" in cols else "NULL"
        rows = [] if portfolio_id is None else c.execute(f"""
            SELECT ticker,
                   SUM(shares) shares,
                   SUM(current_value) value,
                   SUM(CASE WHEN current_value IS NULL THEN 1 ELSE 0 END) n_unvalued,
                   COUNT(*) n_rows,
                   SUM(COALESCE(cost_basis_total, shares*avg_cost, 0)) cost_basis,
                   MIN(synced_at) oldest_sync,
                   MAX(synced_at) newest_sync,
                   {price_col} oldest_price
            FROM holdings WHERE portfolio_id = ? GROUP BY ticker ORDER BY value DESC
        """, [portfolio_id]).fetchall()
        holdings = [dict(r) for r in rows]
        tv = sum(h["value"] or 0 for h in holdings)
        tc = sum(h["cost_basis"] for h in holdings)
        for h in holdings:
            h["weight_pct"] = (h["value"] or 0) / tv * 100 if tv else 0
        d["holdings"]      = holdings
        d["total_value"]   = tv                      # securities only, valued rows only
        d["total_cost"]    = tc
        d["n_positions"]   = sum(h["n_rows"] for h in holdings)
        d["n_unvalued"]    = sum(h["n_unvalued"] for h in holdings)
        d["unreal_pct"]    = (tv - tc) / tc * 100 if tc else None
        d["holding_set"]   = {h["ticker"] for h in holdings}
        d["holding_map"]   = {h["ticker"]: h for h in holdings}
        # Freshness: "imported at" (newest import) and "prices as of" (oldest
        # price observation) are different questions — keep both.
        newest_import = max((h["newest_sync"] or "") for h in holdings) if holdings else ""
        oldest_price  = min((h["oldest_price"] or "") for h in holdings) if holdings else ""
        d["imported_at"]   = newest_import[:16].replace("T", " ") if newest_import else None
        d["price_as_of"]   = oldest_price[:10] if oldest_price else None
        stale_basis        = oldest_price or newest_import
        d["data_stale"]    = stale_basis < stale10 if stale_basis else True
        d["sync_date"]     = newest_import[:10] if newest_import else None

        # ── Risk/Technical flags (latest available) ─────────────────────────
        try:
            from portfolio_agent.tools.risk_flags_db import get_active_flags
            # Latest available date, not strictly "today" — the dashboard may be
            # opened before the morning batch finishes; yesterday's flags are
            # still meaningfully current for something that changes this slowly.
            d["risk_flags"] = [
                f for f in get_active_flags(owner, None) if f["ticker"] in d["holding_set"]
            ]
        except Exception:
            d["risk_flags"] = []

        # ── Trigger events last 48 h ────────────────────────────────────────
        rows = c.execute("""
            SELECT ticker, event_type, severity, summary, detected_at, processed
            FROM trigger_events
            WHERE detected_at >= datetime('now', '-48 hours')
            ORDER BY severity DESC, detected_at DESC LIMIT 25
        """).fetchall()
        d["events"] = [dict(r) for r in rows]

        # ── Latest prediction per holding ───────────────────────────────────
        ht = list(d["holding_set"])
        ph = ",".join("?" * len(ht)) if ht else "NULL"
        if ht:
            rows = c.execute(f"""
                SELECT p.ticker, p.recommendation, p.previous_prediction,
                       p.changed_from_previous, p.confidence, p.composite_score,
                       p.created_at, p.horizon_days, p.reasoning,
                       p.fundamental_score, p.research_score, p.macro_score, p.news_score
                FROM predictions p
                JOIN (
                    SELECT ticker, MAX(created_at) dt
                    FROM predictions WHERE ticker IN ({ph}) AND {_not_challenger_sql()} AND {_SC} GROUP BY ticker
                ) x ON p.ticker=x.ticker AND p.created_at=x.dt AND {_not_challenger_sql("p")} AND p.{_SC}
            """, [*ht, *_SP, *_SP]).fetchall()
            d["hpreds"] = {r[0]: dict(r) for r in rows}
        else:
            d["hpreds"] = {}

        # ── Rec changes on holdings last 3 d ───────────────────────────────
        if ht:
            rows = c.execute(f"""
                SELECT ticker, recommendation, previous_prediction, confidence,
                       composite_score, created_at, reasoning
                FROM predictions
                WHERE changed_from_previous=1 AND created_at>=? AND ticker IN ({ph}) AND {_not_challenger_sql()} AND {_SC}
                ORDER BY created_at DESC LIMIT 10
            """, [ago3d] + ht + list(_SP)).fetchall()
            d["rec_changes"] = [dict(r) for r in rows]
        else:
            d["rec_changes"] = []

        # ── Validation latest per horizon (90-day window; fall back to any) ──
        rows = c.execute("""
            SELECT horizon_days, directional_accuracy, brier_score,
                   num_predictions, high_conviction_accuracy
            FROM metrics_rolling
            WHERE metric_date=(SELECT MAX(metric_date) FROM metrics_rolling)
              AND lookback_days=90 AND {_LATEST}
            ORDER BY horizon_days
        """.replace("{_LATEST}", _LATEST_EDGES)).fetchall()
        if not rows:
            rows = c.execute("""
                SELECT horizon_days, directional_accuracy, brier_score,
                       num_predictions, high_conviction_accuracy
                FROM metrics_rolling
                WHERE metric_date=(SELECT MAX(metric_date) FROM metrics_rolling) AND {_LATEST}
                GROUP BY horizon_days ORDER BY horizon_days
            """.replace("{_LATEST}", _LATEST_EDGES)).fetchall()
        d["validation"] = {r[0]: dict(r) for r in rows}

        # ── Watchlist opportunities (not holdings) ──────────────────────────
        if ht:
            rows = c.execute(f"""
                SELECT p.ticker, p.recommendation, p.confidence, p.composite_score, p.created_at
                FROM predictions p
                JOIN (SELECT ticker, MAX(created_at) dt FROM predictions WHERE {_not_challenger_sql()} AND {_SC} GROUP BY ticker) x
                  ON p.ticker=x.ticker AND p.created_at=x.dt AND {_not_challenger_sql("p")} AND p.{_SC}
                WHERE p.ticker NOT IN ({ph})
                  AND p.recommendation IN ('BUY','STRONG_BUY') AND p.confidence>=7
                  AND (p.trigger_type IS NULL OR p.trigger_type != 'trending_opportunity')
                ORDER BY p.composite_score DESC NULLS LAST LIMIT 5
            """, [*_SP, *_SP, *ht]).fetchall()
            d["wl_opps"] = [dict(r) for r in rows]
        else:
            d["wl_opps"] = []

        # ── Freshness ────────────────────────────────────────────────────────
        def _latest(tbl, col="updated_at"):
            try:
                return (c.execute(f"SELECT MAX({col}) FROM {tbl}").fetchone()[0] or "")[:10]
            except Exception:
                return ""

        d["news_latest"]   = _latest("news_daily_update", "as_of_date")
        d["res_latest"]    = _latest("research")
        d["fund_latest"]   = _latest("fundamentals")
        d["val_latest"]    = _latest("metrics_rolling", "metric_date")

        # ── Last pipeline run ────────────────────────────────────────────────
        row = c.execute("""
            SELECT job_type, started_at, finished_at, status, trigger_source
            FROM pipeline_runs ORDER BY started_at DESC LIMIT 1
        """).fetchone()
        d["last_run"] = dict(row) if row else None

    # ── Newly promoted screener candidates (today's Discovered signals) ────────
    try:
        from portfolio_agent.tools.universe_db import get_latest_signal_date, get_signals
        from portfolio_agent.tools.watchlist_db import list_tickers_by_owner
        wl_tickers = set(list_tickers_by_owner(owner))      # this owner's own watchlist, not every owner's
        latest_sig_date = get_latest_signal_date()
        if latest_sig_date:
            sigs = get_signals(latest_sig_date, min_score=2)
            d["discovered_signals"] = [s for s in sigs if s["ticker"] not in wl_tickers][:10]
        else:
            d["discovered_signals"] = []
    except Exception:
        d["discovered_signals"] = []

    return d
