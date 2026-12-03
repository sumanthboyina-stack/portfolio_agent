"""
Today page: the attention queue and the "What Fired" feed, as pure functions over `dashboard_view.load_dashboard`'s dict.

Same rules as the Streamlit page's `_build_queue` / `_build_fired_feed` (web/app.py), minus the Opportunity-Engine "discovery" group,
which the SPA builds from the compliance-labelled /opportunities answer. No Streamlit, no I/O except the company-name lookup.
Every string here is plain text (model-written summaries included): the client renders it escaped.
"""

from __future__ import annotations

import json
from typing import Any


def _pct(v: Any, decimals: int = 2) -> str:
    try:
        return "—" if v is None else f"{float(v):.{decimals}f}%"
    except (TypeError, ValueError):
        return "—"


def _label(ticker: str | None) -> str | None:
    if not ticker:
        return None
    try:
        from portfolio_agent.tools.company_names import get_company_name
        name = get_company_name(ticker)
    except Exception:
        name = None
    if not name:
        return ticker
    return f"{ticker} — {name[:39].rstrip()}…" if len(name) > 40 else f"{ticker} — {name}"


def _json(raw: Any) -> dict:
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def build_queue(d: dict) -> list[dict]:
    items: list[dict] = []
    hmap = d.get("holding_map", {})
    hset = d.get("holding_set", set())
    hp = d.get("hpreds", {})

    def add(priority, ticker, title, why, action_page, requires_action=True):
        items.append(dict(priority=priority, ticker=ticker, ticker_label=_label(ticker), title=title, why=why,
                          action_page=action_page, requires_action=requires_action))

    seen_ev: set = set()
    for ev in d.get("events", []):
        if ev["severity"] == 3 and ev["ticker"] in hset and not ev.get("processed") and ev["ticker"] not in seen_ev:
            seen_ev.add(ev["ticker"])
            w = hmap.get(ev["ticker"], {}).get("weight_pct", 0)
            add("critical", ev["ticker"], ev.get("summary") or f"Severity-3 {str(ev['event_type']).replace('_', ' ')}",
                f"Portfolio weight {_pct(w)} — pipeline has not yet processed this event. Open Chat and ask APEX to analyze {ev['ticker']}.", "chat")

    for t, p in hp.items():
        if p.get("recommendation") in ("SELL", "STRONG_SELL"):
            w = hmap.get(t, {}).get("weight_pct", 0)
            conf = p.get("confidence")
            add("critical", t, f"{p['recommendation']} — confidence {conf if conf is not None else '?'}/10",
                f"Portfolio weight {_pct(w)}. Review the reasoning before holding further. Check the Predictions page for the full analyst breakdown.",
                "predictions")

    for h in d.get("holdings", []):
        if h["weight_pct"] > 20:
            add("critical", h["ticker"], f"Concentration {_pct(h['weight_pct'])} of portfolio",
                "Single name above 20%. Consider whether the position sizing still matches your original thesis. See the Portfolio page for full breakdown.",
                "portfolio")

    seen_risk: set = set()
    for rf in d.get("risk_flags", []):
        if rf["source"] != "risk" or rf["ticker"] in seen_risk:
            continue
        seen_risk.add(rf["ticker"])
        rd = _json(rf.get("raw_json"))
        bits = []
        if (rd.get("sector_concentration_pct") or 0) > 25:
            bits.append(f"{rd.get('sector', 'sector')} at {_pct(rd['sector_concentration_pct'])} of portfolio")
        if (rd.get("issuer_concentration_pct") or 0) > 15:
            peers = ", ".join(str(x) for x in (rd.get("issuer_peers") or []))
            bits.append(f"issuer concentration {_pct(rd['issuer_concentration_pct'])}" + (f" (with {peers})" if peers else ""))
        if abs(rd.get("beta_vs_spy") or 0) > 1.5:
            bits.append(f"beta {rd['beta_vs_spy']:.2f} vs SPY")
        detail = "; ".join(bits) if bits else (rf.get("summary") or "Risk specialist flagged this position")
        sc = rf.get("score")
        add("critical", rf["ticker"], f"Risk flag — score {sc if sc is not None else '?'}/10", f"{detail}. {rd.get('summary', '')}".strip(), "chat")

    for rf in d.get("risk_flags", []):
        if rf["source"] != "technical":
            continue
        td = _json(rf.get("raw_json"))
        if td.get("momentum") == "BEARISH":
            sc = rf.get("score")
            add("watch", rf["ticker"], f"Bearish momentum — technical score {sc if sc is not None else '?'}/10",
                f"{td.get('summary', 'Technical specialist flagged bearish momentum.')} Ask Chat for the full technical breakdown before acting.", "chat")

    seen_rc: set = set()
    for rc in d.get("rec_changes", []):
        if rc["ticker"] in seen_rc:
            continue
        seen_rc.add(rc["ticker"])
        prev = rc.get("previous_prediction") or "—"
        curr = rc.get("recommendation") or "—"
        full = rc.get("reasoning") or ""
        conf = rc.get("confidence")
        add("watch", rc["ticker"], f"Recommendation changed: {prev} → {curr}  (conf {conf if conf is not None else '?'}/10)",
            f"{full[:120]}{'…' if len(full) > 120 else ''} Read the full reasoning on the Predictions page before acting.".strip(), "predictions")

    v5 = d.get("validation", {}).get(5, {})
    acc5 = v5.get("directional_accuracy") or 0
    n5 = v5.get("num_predictions") or 0
    if n5 >= 30 and acc5 < 0.45:
        add("watch", None, f"5-day accuracy {_pct(acc5 * 100)} over {n5} evaluated predictions",
            f"Below coin-flip baseline (50%). Brier score {(v5.get('brier_score') or 0):.2f} vs 0.250 baseline. Treat 5-day signals as research prompts only "
            "— not trade signals. See Validation for breakdown by ticker and horizon.", "validation", requires_action=False)

    if d.get("data_stale"):
        add("watch", None, f"Holdings prices last synced {d.get('sync_date') or 'unknown'}",
            "Portfolio weights and P&L may not reflect current prices. Run the pipeline or sync holdings from the Schedule page.", "portfolio")

    for h in d.get("holdings", []):
        if 15 <= h["weight_pct"] < 20:
            add("watch", h["ticker"], f"Concentration {_pct(h['weight_pct'])} — approaching single-name limit",
                "No immediate action required. Monitor — further appreciation will push this past 20%.", "portfolio", requires_action=False)

    for ev in d.get("events", []):
        if ev["severity"] == 3 and ev["ticker"] in hset and ev.get("processed") and ev["ticker"] not in seen_ev:
            seen_ev.add(ev["ticker"])
            w = hmap.get(ev["ticker"], {}).get("weight_pct", 0)
            add("watch", ev["ticker"], ev.get("summary") or f"Material event: {str(ev['event_type']).replace('_', ' ')}",
                f"Portfolio weight {_pct(w)}. APEX already processed this — check the updated prediction on the Predictions page.",
                "predictions", requires_action=False)

    for t, p in hp.items():
        if p.get("recommendation") in ("BUY", "STRONG_BUY"):
            w = hmap.get(t, {}).get("weight_pct", 0)
            if w < 10 and (p.get("confidence") or 0) >= 7:
                conf = p.get("confidence")
                add("opportunity", t, f"{p['recommendation']} — {_pct(w)} weight, room to add",
                    f"Confidence {conf if conf is not None else '?'}/10. Candidate for adding to an existing position. Verify the thesis independently before acting.",
                    "predictions")

    for wl in d.get("wl_opps", [])[:3]:
        sc = wl.get("composite_score")
        conf = wl.get("confidence")
        add("opportunity", wl["ticker"],
            f"Watchlist {wl['recommendation']} — score {f'{sc:.2f}' if sc is not None else '?'}, conf {conf if conf is not None else '?'}/10",
            "Not currently owned. Review setup, check valuation independently, and consider whether it fits your portfolio before entry.", "chat")
    return items


def build_fired_feed(d: dict, limit: int = 12) -> list[dict]:
    hmap = d.get("holding_map", {})
    feed: list[dict] = []

    def add(urgency, tone, ticker, title, action_page):
        feed.append(dict(urgency=urgency, tone=tone, ticker=ticker, ticker_label=_label(ticker), title=title, action_page=action_page))

    for ev in d.get("events", []):
        if ev["severity"] != 3:
            continue
        w = hmap.get(ev["ticker"], {}).get("weight_pct")
        held_tag = f" · {_pct(w)} of portfolio" if w else ""
        text = ev.get("summary") or str(ev["event_type"]).replace("_", " ")
        if not ev.get("processed"):
            add(100, "danger", ev["ticker"], f"{text}{held_tag} — not yet processed", "chat")
        else:
            add(55, "warning", ev["ticker"], f"{text}{held_tag} — processed", "predictions")

    for rc in d.get("rec_changes", []):
        prev = rc.get("previous_prediction") or "—"
        curr = rc.get("recommendation") or "—"
        if curr in ("SELL", "STRONG_SELL"):
            urgency, tone = (92 if curr == "STRONG_SELL" else 85), "danger"
        elif curr in ("BUY", "STRONG_BUY"):
            urgency, tone = (58 if curr == "STRONG_BUY" else 50), "success"
        else:
            urgency, tone = 40, "warning"
        conf = rc.get("confidence")
        add(urgency, tone, rc["ticker"], f"{prev} → {curr} (conf {conf if conf is not None else '?'}/10)", "predictions")

    for rf in d.get("risk_flags", []):
        rd = _json(rf.get("raw_json"))
        score = rf.get("score") or 0
        summ = str(rd.get("summary", rf.get("summary", "")) or "")[:90]
        if rf["source"] == "risk":
            add(70 + min(score, 10) * 2, "warning", rf["ticker"], f"Risk flag — {summ}", "chat")
        else:
            add(55, "warning", rf["ticker"], f"Bearish momentum — {summ}", "chat")

    for sig in d.get("discovered_signals", []):
        try:
            fired = json.loads(sig.get("signals_json") or "[]")
        except (TypeError, ValueError):
            fired = []
        names = ", ".join(str(x) for x in (fired if isinstance(fired, list) else []))
        sc = sig.get("score")
        add(30 + min(sc or 0, 10) * 3, "purple", sig["ticker"], f"Discovered — score {sc if sc is not None else '?'} ({names or 'screener hit'})", "chat")

    feed.sort(key=lambda i: i["urgency"], reverse=True)
    return feed[:limit]


_MACRO_CACHE: dict = {"at": 0.0, "data": None}


def load_macro(ttl: float = 3600.0) -> dict:
    """FRED rates + VIX, cached for an hour (shared market data, no owner). Any failure -> {} (the page shows dashes)."""
    import time
    now = time.monotonic()
    if _MACRO_CACHE["data"] is not None and now - _MACRO_CACHE["at"] < ttl:
        return _MACRO_CACHE["data"]
    try:
        from portfolio_agent.macro.fred_client import get_latest_value, get_yoy_change
        import yfinance as yf

        try:
            vix = yf.Ticker("^VIX").info.get("regularMarketPrice")
        except Exception:
            vix = None
        t10, t2, ff, cpi, hy = (get_latest_value("DGS10"), get_latest_value("DGS2"), get_latest_value("FEDFUNDS"),
                                get_yoy_change("CPIAUCSL"), get_latest_value("BAMLH0A0HYM2"))
        t10v = t10.get("value") if "error" not in t10 else None
        t2v = t2.get("value") if "error" not in t2 else None
        ffv = ff.get("value") if "error" not in ff else None
        cpiv = cpi.get("yoy_pct") if "error" not in cpi else None
        hyv = round(hy.get("value") * 100, 2) if ("error" not in hy and hy.get("value")) else None
        spr = round(t10v - t2v, 2) if (t10v and t2v) else None
        regime = "NEUTRAL"
        if vix and vix > 25:
            regime = "HIGH VOL"
        elif spr is not None and spr < 0:
            regime = "INVERTED"
        elif vix and vix < 15:
            regime = "RISK-ON"
        data = {"vix": vix, "t10": t10v, "t2": t2v, "ff": ffv, "cpi": cpiv, "hy": hyv, "spread": spr, "regime": regime}
    except Exception:
        data = {}
    _MACRO_CACHE.update(at=now, data=data)
    return data
