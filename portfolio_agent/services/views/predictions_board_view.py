"""
Predictions page: the board (system strip + the viewer's holdings/watchlist rows with edge and personal overlay) and the per-ticker
drill-down. Composes `predictions_view` (the same loaders the Streamlit page used); no Streamlit, no HTTP types.

Scope rule (same as the Streamlit page): shared forecasts plus the VIEWER's own private chat forecasts. "Portfolio" rows are limited to the
viewer's own holdings + watchlist (+ their own private forecasts); trending-discovery rows are only counted, never listed here.
"""

from __future__ import annotations

import json
import math
from datetime import date

from portfolio_agent.services.views import predictions_view as pv


def clean(v):
    """pandas / sqlite NaN -> None, numpy scalars -> python."""
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
        if v != v:
            return None
    except Exception:
        pass
    return v.item() if hasattr(v, "item") else v


def edge_for(horizon, segment, cache: dict) -> dict | None:
    """{accuracy, n} from metrics_rolling, or None when there is no horizon / no data."""
    if horizon is None:
        return None
    key = (int(horizon), segment)
    if key not in cache:
        e = pv._load_edge_data(int(horizon), segment)
        cache[key] = None if not e else {"accuracy": clean(e.get("directional_accuracy")), "n": int(e.get("num_predictions") or 0)}
    return cache[key]


def _row(r: dict, edge_cache: dict, overlay: dict) -> dict:
    g = lambda k: clean(r.get(k))
    o = overlay.get(str(r["ticker"]).upper(), {})
    return {
        "id": int(r["id"]), "ticker": r["ticker"], "company_name": pv._cname(r["ticker"])[:200], "as_of_date": g("as_of_date"),
        "horizon_days": g("horizon_days"), "recommendation": g("recommendation"), "prediction": g("prediction"),
        "confidence": g("confidence"), "conviction_score": g("conviction_score"), "composite_score": g("composite_score"),
        "predicted_return_low": g("predicted_return_low"), "predicted_return_high": g("predicted_return_high"),
        "fundamental_score": g("fundamental_score"), "valuation_score": g("valuation_score"), "research_score": g("research_score"),
        "macro_score": g("macro_score"), "news_score": g("news_score"),
        "p_strong_down": g("p_strong_down"), "p_moderate_down": g("p_moderate_down"), "p_flat": g("p_flat"),
        "p_moderate_up": g("p_moderate_up"), "p_strong_up": g("p_strong_up"),
        "start_price": g("start_price") or g("pt_current_price"), "pt_mean": g("pt_mean"),
        "trigger_type": (str(g("trigger_type"))[:40] if g("trigger_type") else None),
        "risk_segment": (str(g("risk_segment"))[:40] if g("risk_segment") else None),
        "edge": edge_for(g("horizon_days"), g("risk_segment"), edge_cache),
        "is_own_private": bool(r.get("is_own_private")) or r.get("scope") == "private",
        "held": bool(o.get("held")), "weight_pct": clean(o.get("weight_pct")), "restricted": bool(o.get("restricted")),
        "restricted_reason": (str(o["restricted_reason"])[:300] if o.get("restricted_reason") else None),
        "blackout": bool(o.get("blackout")), "needs_pre_clearance": bool(o.get("needs_pre_clearance")),
    }


def system_strip(selected: date, n_today: int) -> dict:
    s = pv._load_system_stats(selected)
    return {"has_predictions": n_today > 0, "last_run": clean(s["latest_created_at"]), "system_version": clean(s["system_version"]) or "v1.0",
            "predictions_today": int(s["total_today"]), "coverage_today": int(n_today), "total_tickers": int(s["total_tickers"]),
            "matured": int(s["n_matured"]), "brier_5d": clean(s["brier_5d"])}


def board(ctx, selected: date | None, horizon_days: int | None, min_conviction: float, trigger: str, hide_low_edge: bool,
          selected_end: date | None = None) -> dict:
    latest = pv._latest_as_of_date()
    sel = selected or latest
    end = selected_end if selected_end and selected_end != sel else None
    if end and end < sel:
        sel, end = end, sel
    df = pv._load_predictions(sel, horizon_days, min_conviction, owner=ctx.actor, end_date=end)
    df_all = pv._load_predictions(None)               # shared only: a system-wide stat never includes one viewer's private rows
    n_today = 0 if df_all.empty else int(((df_all["as_of_date"] >= sel.isoformat()) & (df_all["as_of_date"] <= (end or sel).isoformat())).sum())
    strip = system_strip(end or sel, n_today)
    out_end = end.isoformat() if end else None
    if df.empty:
        return {"as_of_date": sel.isoformat(), "as_of_end": out_end, "latest_as_of_date": latest.isoformat(), "strip": strip, "rows": [], "opportunity_tickers": 0}

    if trigger != "All" and "trigger_type" in df.columns:
        pref = "scheduled" if trigger == "scheduled" else "event"
        df = df[df["trigger_type"].fillna("").str.startswith(pref)].reset_index(drop=True)
    edge_cache: dict = {}
    if hide_low_edge and not df.empty:
        def has_edge(row) -> bool:
            e = edge_for(clean(row.get("horizon_days")), clean(row.get("risk_segment")), edge_cache)
            if e is None or e["accuracy"] is None or e["n"] < 10:
                return True
            return e["accuracy"] >= 0.52
        df = df[df.apply(has_edge, axis=1)].reset_index(drop=True)

    opp = df["trigger_type"].fillna("") == "trending_opportunity" if "trigger_type" in df.columns else df["ticker"].eq("")
    df_opp, df_port = df[opp], df[~opp]
    rows: list[dict] = []
    if not df_port.empty:
        from portfolio_agent.services.account_service import list_holdings_for
        from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for

        mine = {str(h["ticker"]).upper() for h in list_holdings_for(ctx)} | {t.upper() for t in load_watchlist_tickers_for(ctx)}
        df_port = df_port[df_port["ticker"].str.upper().isin(mine) | df_port["is_own_private"]]
        if not df_port.empty:
            overlay = pv._personal_overlay(ctx, df_port["ticker"].unique().tolist())
            rows = [_row(r, edge_cache, overlay) for r in df_port.to_dict("records")][:800]
    return {"as_of_date": sel.isoformat(), "as_of_end": out_end, "latest_as_of_date": latest.isoformat(), "strip": strip, "rows": rows,
            "opportunity_tickers": int(df_opp["ticker"].nunique()) if not df_opp.empty else 0}


def drill(ctx, ticker: str, as_of: str | None) -> dict | None:
    rows = pv.load_ticker_day_rows(ticker, as_of, ctx.actor)
    if not rows:
        return None
    shared = [d for d in rows if d.get("scope") != "private"]
    own_h = sorted({d.get("horizon_days") for d in rows if d.get("scope") == "private"} - {None})
    seen: dict = {}
    for d in (shared or rows):
        h = d.get("horizon_days")
        if h not in seen:
            seen[h] = d
    picked = list(seen.values())
    primary = picked[0]
    edge_cache: dict = {}
    overlay: dict = {}
    out_rows = []
    for d in picked:
        r = _row(d, edge_cache, overlay)
        r["reasoning"] = (str(clean(d.get("reasoning_text") or d.get("reasoning")) or "")[:6000]) or None
        r["model_name"] = (str(clean(d.get("model_name")))[:120] if clean(d.get("model_name")) else None)
        r["model_provider"] = (str(clean(d.get("model_provider")))[:60] if clean(d.get("model_provider")) else None)
        r["changed_from_previous"] = bool(clean(d.get("changed_from_previous")))
        r["previous_prediction"] = (str(clean(d.get("previous_prediction")))[:60] if clean(d.get("previous_prediction")) else None)
        r["snapshot_fundamentals_score"] = clean(d.get("snapshot_fundamentals_score"))
        r["snapshot_news_score"] = clean(d.get("snapshot_news_score"))
        out_rows.append(r)
    try:
        panel_raw = json.loads(primary.get("panel_summary") or "{}")
    except (TypeError, ValueError):
        panel_raw = {}
    keys = ("chen_verdict", "malhotra_verdict", "webb_verdict", "varga_verdict", "park_verdict", "key_debate")
    panel = {k: str(panel_raw.get(k))[:1500] for k in keys if isinstance(panel_raw, dict) and panel_raw.get(k)}
    valuation_label = None
    try:
        from portfolio_agent.tools.valuation_db import get_stored_valuation
        v = get_stored_valuation(ticker)
        lab = v.get("valuation_label") if v else None
        valuation_label = lab if lab in ("UNDERVALUED", "FAIRLY_VALUED", "OVERVALUED") else None
    except Exception:
        pass
    change = None
    try:
        from portfolio_agent.tools.prediction_db import get_score_change_breakdown
        c = get_score_change_breakdown(ticker, ctx.actor)
        if c:
            change = {
                "yesterday": {"recommendation": c["yesterday"]["recommendation"], "composite_score": c["yesterday"]["composite_score"],
                              "as_of_date": c["yesterday"]["as_of_date"]},
                "today": {"recommendation": c["today"]["recommendation"], "composite_score": c["today"]["composite_score"],
                          "as_of_date": c["today"]["as_of_date"]},
                "breakdown": [{"source": str(b["source"])[:40], "contribution": b["contribution"], "rationale": (str(b["rationale"])[:400] if b.get("rationale") else None)}
                              for b in c["breakdown"]],
                "net_change": c.get("net_change"), "weights_available": bool(c.get("weights_available")),
            }
    except Exception:
        change = None
    hist = pv._load_ticker_history(ticker, owner=ctx.actor)
    history = [] if hist.empty else [
        {"as_of_date": clean(h["as_of_date"]), "horizon_days": clean(h["horizon_days"]), "recommendation": clean(h["recommendation"]),
         "prediction": clean(h.get("prediction")), "composite_score": clean(h["composite_score"]), "conviction_score": clean(h["conviction_score"]),
         "evaluation_status": clean(h["evaluation_status"]), "outcome": clean(h["outcome"])} for h in hist.tail(500).to_dict("records")]
    return {"ticker": ticker, "company_name": pv._cname(ticker)[:200], "as_of_date": clean(primary.get("as_of_date")), "rows": out_rows,
            "own_private_horizons": [int(h) for h in own_h], "panel": panel, "valuation_label": valuation_label, "why_changed": change,
            "history": history}


def price_series(ticker: str, period: str) -> dict | None:
    h = pv._fetch_price_chart_data(ticker, period)
    if h is None:
        return None
    col = lambda name: [clean(None if (v != v) else float(v)) for v in h[name].tolist()]
    return {"dates": [d.strftime("%Y-%m-%d") for d in h.index], "open": col("Open"), "close": col("Close"), "volume": col("Volume"),
            "sma20": col("sma20"), "sma50": col("sma50"), "sma200": col("sma200"), "rsi14": col("rsi14")}
