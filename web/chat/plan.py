"""Pre-flight plan for a full APEX analysis: what is stored, what needs a live agent, the dynamic weights. No Streamlit."""

from __future__ import annotations

from datetime import date, timedelta


# ── Pre-flight plan ───────────────────────────────────────────────────────────

def _build_plan(ticker: str, prior_scopes: tuple[str, ...] | None = None) -> dict:
    from portfolio_agent.tools.fundamentals_db import get_stored_fundamentals
    from portfolio_agent.tools.research_db import get_stored_research
    from portfolio_agent.tools.prediction_db import get_latest_prediction

    plan: dict = {"ticker": ticker, "sources": [], "gaps": []}

    fund = get_stored_fundamentals(ticker)
    if fund:
        plan["sources"].append({
            "icon": "check_circle", "label": "Fundamentals",
            "detail": f"As of {fund.get('as_of_date','?')} · Score {fund.get('fundamental_score','?')}/10",
            "live": False,
        })
    else:
        plan["gaps"].append("fundamentals")
        plan["sources"].append({"icon": "bolt", "label": "Fundamentals",
                                "detail": "Not in DB -- live agent will run", "live": True})

    res = get_stored_research(ticker)
    if res:
        fetched = (res.get("raw_fetched_at") or res.get("as_of_date") or "?")[:10]
        stale_7d = fetched < (date.today() - timedelta(days=7)).isoformat() if fetched != "?" else False
        plan["sources"].append({
            "icon": "warning" if stale_7d else "check_circle",
            "label": "Broker Research",
            "detail": (
                f"Last fetched {fetched} (>7d old -- using cached) · {res.get('consensus','?')}"
                if stale_7d else
                f"Fetched {fetched} · {res.get('consensus','?')}"
            ),
            "live": False,
        })
    else:
        plan["gaps"].append("research")
        plan["sources"].append({"icon": "bolt", "label": "Broker Research",
                                "detail": "Not in DB -- live agent will run", "live": True})

    news_data = []
    try:
        from portfolio_agent.services.views.chat_context_view import recent_ticker_news
        news_data = recent_ticker_news(ticker, days=7)
        cnt = len(news_data)
        if cnt > 0:
            plan["sources"].append({"icon": "check_circle", "label": "News (7d)",
                                    "detail": f"{cnt} records found", "live": False})
        else:
            plan["gaps"].append("news")
            plan["sources"].append({"icon": "bolt", "label": "News (7d)",
                                    "detail": "No recent records -- live agent will run", "live": True})
    except Exception:
        plan["gaps"].append("news")
        plan["sources"].append({"icon": "bolt", "label": "News (7d)",
                                "detail": "DB unavailable -- live agent will run", "live": True})

    plan["sources"].append({"icon": "sensors", "label": "Macro Snapshot",
                            "detail": "VIX · 10Y yield · S&P trend (yfinance)", "live": True})

    prior = get_latest_prediction(ticker) if prior_scopes is None else get_latest_prediction(ticker, scopes=prior_scopes)
    if prior:
        plan["prior"] = prior
        plan["sources"].append({
            "icon": "history", "label": "Prior Prediction",
            "detail": f"{prior.get('recommendation','?')} on {prior.get('created_at','')[:10]} "
                      f"· Confidence {prior.get('confidence','?')}/10",
            "live": False,
        })
    else:
        plan["sources"].append({"icon": "fiber_new", "label": "Prior Prediction",
                                "detail": "First analysis for this ticker", "live": False})

    try:
        from portfolio_agent.tools.reasoning_tools import get_macro_snapshot
        from portfolio_agent.tools.weight_engine import compute_dynamic_weights
        import json as _json
        macro = _json.loads(get_macro_snapshot())
        try:                                     # a fund's weights exclude fundamentals / valuation
            from portfolio_agent.tools.instrument_reference import get_instrument_profiles
            _itype = (get_instrument_profiles([ticker]).get(ticker.upper()) or {}).get("instrument_type")
        except Exception:
            _itype = None
        weight_data = compute_dynamic_weights(
            ticker=ticker,
            news_data=news_data,
            research_data=res or {},
            macro_snapshot=macro,
            fundamentals_data=fund or {},
            instrument_type=_itype,
        )
        plan["weight_data"] = weight_data
    except Exception:
        plan["weight_data"] = None

    return plan
