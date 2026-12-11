"""
Database-backed read helpers for the chat tools (portfolio summary, sector allocation, risk flags,
prediction accuracy, undervalued opportunities, predictions summary). Moved out of portfolio_agent/chat/tools.py
so no web module touches SQLite; the tool wrappers there just call these. Every owner-scoped read
takes the owner from the caller (the chat orchestration passes ctx.actor, never model output).
Read-only.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

# Challenger shadow rows never reach a user-facing read; evaluated per query (it also
# guarantees the prediction_role column exists on this DB).
from portfolio_agent.tools.db import open_connection
from portfolio_agent.tools.prediction_db import not_challenger_sql as _not_challenger_sql


def _db_path() -> Path:
    """The database file, looked up at CALL time from portfolio_agent.tools.db so a test (or any redirect of DB_PATH) isolates every
    chat tool. Before this, seven tools hard-coded <repo>/data/portfolio.db and always read the live file."""
    from portfolio_agent.tools import db as _db_mod
    return Path(_db_mod.DB_PATH)


def _visible_sql(owner: str | None, alias: str = "") -> tuple[str, list]:
    """SQL + params limiting a `predictions` read to rows this viewer may see: shared market forecasts, plus THEIR OWN private / legacy
    rows (owner_scope = user:<owner>). With no owner: shared only. Never another owner's private forecast."""
    a = f"{alias}." if alias else ""
    if owner:
        return (f"({a}scope = 'shared_market' OR ({a}scope IN ('private','legacy_unclassified') AND {a}owner_scope = ?))",
                [f"user:{owner}"])
    return f"{a}scope = 'shared_market'", []


def _resolve_portfolio_id(owner: str | None) -> tuple[int | None, bool]:
    """
    (portfolio_id, scoped). Always scoped: scoped=True with portfolio_id=None
    means "no portfolio for this caller" — a real owner who has none yet, OR
    no owner at all — and callers MUST treat that as EMPTY holdings. There is
    no unscoped read: with several members in one database a missing owner
    must never fall back to the combined book (it used to, for direct test
    calls; those now pass an owner).
    """
    if owner is None:
        return None, True
    from portfolio_agent.tools.holdings_db import get_portfolio_by_owner
    p = get_portfolio_by_owner(owner)
    return (p["portfolio_id"] if p else None), True


def _chat_tool_get_prediction_accuracy(ticker: str, owner: str | None = None) -> dict:
    db_path = _db_path()
    if not db_path.exists():
        return {"ticker": ticker.upper(), "note": "Database not found."}
    try:
        conn = open_connection(db_path)
        _vis, _vp = _visible_sql(owner)
        rows = conn.execute(f"""
            SELECT horizon_days, outcome, outcome_score, brier_score,
                   actual_direction, actual_return, evaluated_at, recommendation
            FROM predictions
            WHERE ticker = ? AND evaluation_status = 'evaluated' AND {_not_challenger_sql()} AND {_vis}
            ORDER BY evaluated_at DESC
        """, [ticker.upper(), *_vp]).fetchall()
        conn.close()
        rows = [dict(r) for r in rows]
        if not rows:
            return {
                "ticker": ticker.upper(), "evaluated_count": 0,
                "note": (
                    "No matured/scored predictions yet for this ticker -- either it's new "
                    "to the system or its predictions haven't reached their evaluation date."
                ),
            }
        _correct_labels = {"strong_correct", "directionally_correct", "flat_correct"}
        by_horizon: dict[int, dict] = {}
        for r in rows:
            h = r.get("horizon_days")
            b = by_horizon.setdefault(h, {"horizon_days": h, "count": 0, "correct": 0, "briers": []})
            b["count"] += 1
            if r.get("outcome") in _correct_labels:
                b["correct"] += 1
            if r.get("brier_score") is not None:
                b["briers"].append(r["brier_score"])
        horizon_summary = []
        for h, b in sorted(by_horizon.items(), key=lambda kv: (kv[0] is None, kv[0])):
            horizon_summary.append({
                "horizon_days": h,
                "evaluated_count": b["count"],
                "directional_accuracy_pct": round(b["correct"] / b["count"] * 100, 2),
                "avg_brier_score": round(sum(b["briers"]) / len(b["briers"]), 2) if b["briers"] else None,
            })
        latest = rows[0]
        return {
            "ticker": ticker.upper(),
            "evaluated_count": len(rows),
            "overall_directional_accuracy_pct": round(
                sum(1 for r in rows if r.get("outcome") in _correct_labels) / len(rows) * 100, 2
            ),
            "by_horizon": horizon_summary,
            "most_recent_outcome": {
                "horizon_days": latest.get("horizon_days"),
                "recommendation_at_time": latest.get("recommendation"),
                "outcome": latest.get("outcome"),
                "actual_direction": latest.get("actual_direction"),
                "actual_return_pct": round((latest.get("actual_return") or 0) * 100, 2),
                "evaluated_at": (latest.get("evaluated_at") or "")[:10],
            },
        }
    except Exception as exc:
        return {"ticker": ticker.upper(), "note": f"DB query failed: {exc}"}


def db_missing() -> bool:
    return not _db_path().exists()


def undervalued_candidates(min_upside_pct: float = 5, owner: str | None = None) -> list[dict]:
    """
    Latest BUY/STRONG_BUY predictions whose analyst-target upside is >= *min_upside_pct*, best first.
    Visibility-scoped to the owner (shared forecasts plus their OWN private ones). Raises on a DB error
    (the tool wrapper reports it). Compliance labelling stays in portfolio_agent/chat/tools.py.
    """
    conn = open_connection(_db_path())
    try:
        _vis_sub, _vp_sub = _visible_sql(owner)
        _vis_out, _vp_out = _visible_sql(owner, "p")
        rows = conn.execute(f"""
            SELECT p.ticker, p.recommendation, p.confidence, p.composite_score,
                   p.pt_mean, p.pt_current_price, p.pt_num_analysts, p.created_at
            FROM predictions p
            JOIN (SELECT ticker, MAX(created_at) dt FROM predictions WHERE {_not_challenger_sql()} AND {_vis_sub} GROUP BY ticker) x
              ON p.ticker = x.ticker AND p.created_at = x.dt AND {_not_challenger_sql("p")}
            WHERE p.recommendation IN ('BUY', 'STRONG_BUY') AND {_vis_out}
              AND p.pt_mean IS NOT NULL AND p.pt_current_price > 0
        """, _vp_sub + _vp_out).fetchall()
    finally:
        conn.close()
    candidates = []
    for r in rows:
        d = dict(r)
        upside = (d["pt_mean"] / d["pt_current_price"] - 1) * 100
        if upside >= min_upside_pct:
            d["upside_to_target_pct"] = round(upside, 2)
            candidates.append(d)
    candidates.sort(key=lambda d: d["upside_to_target_pct"], reverse=True)
    return candidates


def _chat_tool_get_portfolio_summary(owner: str | None = None) -> dict:
    db_path = _db_path()
    if not db_path.exists():
        return {"note": "Database not found. Run the pipeline first."}
    portfolio_id, scoped = _resolve_portfolio_id(owner)
    if scoped and portfolio_id is None:
        return {"source": "db", "total_value": 0, "total_cost": 0, "unrealized_pct": None,
                "day_change_dollar": None, "day_change_pct": None, "holdings": [],
                "note": "No portfolio found for this account yet."}
    try:
        conn = open_connection(db_path)
        where = "WHERE portfolio_id = ?" if portfolio_id is not None else ""
        params = [portfolio_id] if portfolio_id is not None else []
        holdings = [dict(r) for r in conn.execute(f"""
            SELECT ticker,
                   SUM(shares) shares,
                   SUM(COALESCE(current_value,0)) current_value,
                   SUM(COALESCE(cost_basis_total, shares*avg_cost, 0)) cost_basis,
                   MAX(sector) sector
            FROM holdings {where} GROUP BY ticker ORDER BY current_value DESC
        """, params).fetchall()]
        tv = sum(h["current_value"] for h in holdings)
        tc = sum(h["cost_basis"] for h in holdings)
        for h in holdings:
            h["weight_pct"] = round(h["current_value"] / tv * 100, 2) if tv else 0
            h["unrealized_pct"] = (
                round((h["current_value"] - h["cost_basis"]) / h["cost_basis"] * 100, 2)
                if h["cost_basis"] else None
            )
        ht = [h["ticker"] for h in holdings]
        if ht:
            ph = ",".join("?" * len(ht))
            preds = {r[0]: {"recommendation": r[1], "confidence": r[2], "composite_score": r[3]}
                     for r in conn.execute(f"""
                SELECT p.ticker, p.recommendation, p.confidence, p.composite_score
                FROM predictions p
                JOIN (SELECT ticker, MAX(created_at) dt FROM predictions
                      WHERE ticker IN ({ph}) AND {_not_challenger_sql()} GROUP BY ticker) x
                  ON p.ticker=x.ticker AND p.created_at=x.dt AND {_not_challenger_sql("p")}
            """, ht).fetchall()}
            for h in holdings:
                h["apex"] = preds.get(h["ticker"])

        day_perf = _compute_day_performance(conn, holdings)

        conn.close()
        return {
            "source": "db",
            "total_value": round(tv, 2),
            "total_cost": round(tc, 2),
            "unrealized_pct": round((tv - tc) / tc * 100, 2) if tc else None,
            "day_change_dollar": day_perf.get("day_change_dollar"),
            "day_change_pct": day_perf.get("day_change_pct"),
            "day_change_as_of": day_perf.get("as_of"),
            "day_change_source": day_perf.get("source"),
            "holdings": holdings,
        }
    except Exception as exc:
        return {"note": f"DB query failed: {exc}"}


def _compute_day_performance(conn: "sqlite3.Connection", holdings: list[dict]) -> dict:
    """
    Today's $ / % portfolio change vs. the most recent prior trading day.

    Primary source: portfolio_price_history, snapshotted nightly by the evening
    batch pipeline (portfolio_agent.tools.holdings_prices.snapshot_portfolio_prices).
    Falls back to a live yfinance 2-day pull (previous close) if that table has
    no rows yet -- e.g. the evening batch hasn't run since holdings were loaded.
    """
    from datetime import date as _date

    today = _date.today().isoformat()
    tv_today = sum(h["current_value"] for h in holdings)

    try:
        row = conn.execute(
            "SELECT MAX(date) AS d FROM portfolio_price_history WHERE date < ?",
            (today,),
        ).fetchone()
        prev_date = row["d"] if row else None
    except Exception:
        prev_date = None

    if prev_date:
        rows = conn.execute(
            """SELECT ticker, SUM(market_value) mv
               FROM portfolio_price_history WHERE date = ? GROUP BY ticker""",
            (prev_date,),
        ).fetchall()
        prev_by_ticker = {r["ticker"]: r["mv"] for r in rows if r["mv"] is not None}
        # Only compare tickers still held today, so a since-sold position
        # doesn't distort the day-over-day delta.
        held = {h["ticker"] for h in holdings}
        prev_total = sum(v for t, v in prev_by_ticker.items() if t in held)
        if prev_total:
            return {
                "day_change_dollar": round(tv_today - prev_total, 2),
                "day_change_pct": round((tv_today - prev_total) / prev_total * 100, 2),
                "as_of": prev_date,
                "source": "portfolio_price_history",
            }

    # Fallback: no snapshot history yet -- fetch live previous close per ticker.
    try:
        import yfinance as yf
        tickers = [h["ticker"] for h in holdings if h.get("ticker")]
        if not tickers:
            return {}
        prev_total = 0.0
        matched_any = False
        for chunk in [tickers[i:i + 20] for i in range(0, len(tickers), 20)]:
            data = yf.download(
                " ".join(chunk), period="5d", interval="1d",
                auto_adjust=True, progress=False, group_by="ticker",
            )
            for h in holdings:
                t = h["ticker"]
                if t not in chunk or not h.get("shares"):
                    continue
                try:
                    col = data["Close"] if len(chunk) == 1 else data[t]["Close"]
                    closes = col.dropna()
                    if len(closes) >= 2:
                        prev_total += float(closes.iloc[-2]) * h["shares"]
                        matched_any = True
                except Exception:
                    continue
        if matched_any and prev_total:
            return {
                "day_change_dollar": round(tv_today - prev_total, 2),
                "day_change_pct": round((tv_today - prev_total) / prev_total * 100, 2),
                "as_of": "previous close (live fetch)",
                "source": "yfinance_live_fallback",
            }
    except Exception:
        pass

    return {}


def _chat_tool_get_predictions_summary(segment: str = "all",
                                        recommendation: str | None = None,
                                        owner: str | None = None) -> dict:
    db_path = _db_path()
    if not db_path.exists():
        return {"note": "Database not found."}
    try:
        conn = open_connection(db_path)
        seg_clause = ""
        seg_params: list = []
        if segment == "portfolio":
            try:
                from portfolio_agent.tools.holdings_db import get_portfolio_tickers
                portfolio_id, scoped = _resolve_portfolio_id(owner)
                ptickers = [] if (scoped and portfolio_id is None) else get_portfolio_tickers(portfolio_id=portfolio_id)
                if ptickers:
                    ph = ",".join("?" * len(ptickers))
                    seg_clause = f"AND p.ticker IN ({ph})"
                    seg_params = ptickers
            except Exception:
                pass
        elif segment == "opportunities":
            seg_clause = "AND p.trigger_type='trending_opportunity'"

        rec_clause = ""
        rec_params: list = []
        if recommendation:
            rec_clause = "AND p.recommendation=?"
            rec_params = [recommendation.upper()]

        _vis_sub, _vp_sub = _visible_sql(owner)
        _vis_out, _vp_out = _visible_sql(owner, "p")
        rows = conn.execute(f"""
            SELECT p.ticker, p.recommendation, p.confidence, p.composite_score,
                   p.fundamental_score, p.research_score, p.news_score,
                   p.trigger_type, p.created_at
            FROM predictions p
            JOIN (SELECT ticker, MAX(created_at) dt FROM predictions WHERE {_not_challenger_sql()} AND {_vis_sub} GROUP BY ticker) x
              ON p.ticker=x.ticker AND p.created_at=x.dt AND {_not_challenger_sql("p")}
            WHERE {_vis_out} {seg_clause} {rec_clause}
            ORDER BY p.composite_score DESC NULLS LAST
            LIMIT 30
        """, _vp_sub + _vp_out + seg_params + rec_params).fetchall()
        conn.close()
        preds = [dict(r) for r in rows]
        return {"source": "db", "segment": segment, "count": len(preds), "predictions": preds}
    except Exception as exc:
        return {"note": f"DB query failed: {exc}"}


def _chat_tool_get_portfolio_sector_allocation(owner: str | None = None) -> dict:
    db_path = _db_path()
    if not db_path.exists():
        return {"note": "Database not found. Run the pipeline first."}
    portfolio_id, scoped = _resolve_portfolio_id(owner)
    if scoped and portfolio_id is None:
        return {"note": "No portfolio found for this account yet."}
    try:
        conn = open_connection(db_path)
        where = "WHERE portfolio_id = ?" if portfolio_id is not None else ""
        params = [portfolio_id] if portfolio_id is not None else []
        holdings = [dict(r) for r in conn.execute(f"""
            SELECT ticker, SUM(COALESCE(current_value,0)) current_value
            FROM holdings {where} GROUP BY ticker
        """, params).fetchall()]
        conn.close()
        if not holdings:
            return {"note": "No holdings found."}
        tv = sum(h["current_value"] for h in holdings) or 1.0

        from portfolio_agent.tools.universe_db import get_sectors
        sectors = get_sectors([h["ticker"] for h in holdings])

        sector_totals: dict[str, float] = {}
        sector_tickers: dict[str, list[str]] = {}
        for h in holdings:
            s = sectors.get(h["ticker"], "Unknown")
            sector_totals[s] = sector_totals.get(s, 0.0) + h["current_value"]
            sector_tickers.setdefault(s, []).append(h["ticker"])

        allocation = sorted(
            (
                {
                    "sector": s,
                    "weight_pct": round(v / tv * 100, 2),
                    "value": round(v, 2),
                    "tickers": sector_tickers[s],
                }
                for s, v in sector_totals.items()
            ),
            key=lambda x: x["weight_pct"], reverse=True,
        )
        return {"source": "db", "total_value": round(tv, 2), "allocation": allocation}
    except Exception as exc:
        return {"note": f"DB query failed: {exc}"}


def _chat_tool_get_portfolio_risk_flags(ticker: str = "", owner: str | None = None) -> dict:
    try:
        from portfolio_agent.tools.risk_flags_db import SHARED_OWNER, get_active_flags, get_flags_for_ticker

        flags_owner = owner or SHARED_OWNER   # no owner -> shared technical rows only, never someone else's risk row

        if ticker:
            flags = get_flags_for_ticker(ticker.upper(), flags_owner)
            if not flags:
                return {"ticker": ticker.upper(),
                        "note": "No risk/technical flag data for this ticker yet."}
            out = {}
            for source, row in flags.items():
                row = dict(row)
                try:
                    row["detail"] = json.loads(row.pop("raw_json", None) or "{}")
                except Exception:
                    row["detail"] = {}
                out[source] = row
            return {"ticker": ticker.upper(), "flags": out}

        portfolio_id, scoped = _resolve_portfolio_id(owner)
        if scoped and portfolio_id is None:
            return {"as_of_date": None, "count": 0, "flags": [],
                    "note": "No portfolio found for this account yet."}
        db_path = _db_path()
        holding_tickers: set = set()
        if db_path.exists():
            conn = open_connection(db_path)
            where = "WHERE portfolio_id = ?" if portfolio_id is not None else ""
            params = [portfolio_id] if portfolio_id is not None else []
            holding_tickers = {r[0] for r in conn.execute(
                f"SELECT DISTINCT ticker FROM holdings {where}", params).fetchall()}
            conn.close()

        active = [f for f in get_active_flags(flags_owner, None)
                  if not holding_tickers or f["ticker"] in holding_tickers]
        for f in active:
            try:
                f["detail"] = json.loads(f.pop("raw_json", None) or "{}")
            except Exception:
                f["detail"] = {}
        return {
            "as_of_date": active[0]["as_of_date"] if active else None,
            "count": len(active),
            "flags": active,
            "note": (
                "flag=1 rows only -- these are the active concentration/correlation/"
                "beta/momentum warnings the dashboard's Attention Queue surfaces."
                if active else
                "No active risk/technical flags for current holdings."
            ),
        }
    except Exception as exc:
        return {"ticker": ticker.upper() if ticker else None, "note": f"DB query failed: {exc}"}
