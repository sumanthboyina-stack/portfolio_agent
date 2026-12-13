"""Opportunity Engine + screener. The ranking is judged against the VIEWER's own book and labelled with the viewer's own compliance
rules (restricted list, blackout, pre-clearance). A forecast stance, never a trade instruction."""

from __future__ import annotations

import json

from datetime import date as date_type

from fastapi import APIRouter, Depends, Query, Request

from api.pagination import cursor_query, fingerprint, limit_query, paginate
from api.schemas.opportunities import OpportunitiesResponse, OpportunityOut, ScreenerResponse, SignalOut, WithheldOut
from api.security.deps import make_ctx_dep
from portfolio_agent.services import account_service as acct_svc
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views.compliance_label import compliance_label

router = APIRouter(tags=["opportunities"])
ctx_dep = make_ctx_dep("api:opportunities")


def _weights(holdings: list[dict]) -> dict[str, float]:
    vals: dict[str, float] = {}
    for h in holdings:
        t = str(h.get("ticker") or "").upper()
        v = h.get("current_value")
        if v is None:
            v = (h.get("shares") or 0) * (h.get("current_price") or 0)
        if t:
            vals[t] = vals.get(t, 0.0) + float(v or 0)
    total = sum(vals.values())
    return {t: round(100.0 * v / total, 2) for t, v in vals.items()} if total > 0 else {}


@router.get("/opportunities", response_model=OpportunitiesResponse)
def opportunities(top_n: int = Query(8, ge=1, le=15), date: date_type | None = Query(None, description="Show that day's batch (default: the latest)"),
                  ctx: RequestContext = Depends(ctx_dep)) -> OpportunitiesResponse:
    from portfolio_agent.tools.opportunity_engine import (
        get_daily_opportunities, latest_trending_opportunity_date, list_trending_opportunity_dates)

    book = [h.to_dict() if hasattr(h, "to_dict") else dict(h) for h in acct_svc.list_holdings_for(ctx)]
    as_of = date.isoformat() if date else None
    ranked = get_daily_opportunities(top_n=15, holdings=book, as_of_date=as_of)   # judged against THIS owner's book (never the combined one)
    weights = _weights(book)
    held = {str(h.get("ticker") or "").upper() for h in book if (h.get("shares") or 0) > 0}
    shown: list[OpportunityOut] = []
    withheld: list[WithheldOut] = []
    for o in ranked:
        t = str(o["ticker"]).upper()
        label = compliance_label(ctx.actor, t, side="BUY")
        if label["withhold"]:
            withheld.append(WithheldOut(ticker=t, status=label["status"], reason=(str(label["reason"])[:300] if label["reason"] else None)))
        elif len(shown) < top_n:
            shown.append(OpportunityOut(
                rank=len(shown) + 1, ticker=t, call=o.get("call"), opportunity_score=o.get("opportunity_score"),
                recommendation=o.get("recommendation"), composite_score=o.get("composite_score"), already_held=t in held,
                weight_pct=weights.get(t), compliance_status=label["status"], actionable=bool(label["cleared"]),
                note="Needs your own pre-clearance approval before any trade." if label["needs_approval"] else None,
                why=(str(o["why"])[:1500] if o.get("why") else None)))
    latest = latest_trending_opportunity_date()
    return OpportunitiesResponse(as_of=as_of or latest, latest=latest, available_dates=list_trending_opportunity_dates(),
                                 items=shown, withheld=withheld)


@router.get("/screener", response_model=ScreenerResponse)
def screener(request: Request, min_score: float = Query(2, ge=0, le=100), limit: int = limit_query(),
             cursor: str | None = cursor_query(), date: date_type | None = Query(None, description="Signals of that day (default: the latest)"),
             ctx: RequestContext = Depends(ctx_dep)) -> ScreenerResponse:
    from portfolio_agent.tools.universe_db import get_latest_signal_date, get_signals, has_any_universe_data
    from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for

    has = bool(has_any_universe_data())
    latest = date.isoformat() if date else get_latest_signal_date()
    mine = set(load_watchlist_tickers_for(ctx))
    items: list[SignalOut] = []
    for s in (get_signals(latest, min_score=min_score) if latest else []):
        try:
            sigs = json.loads(s.get("signals_json") or "[]")
        except (TypeError, ValueError):
            sigs = []
        names = [str(x)[:80] for x in (sigs if isinstance(sigs, list) else list(sigs))][:30]
        items.append(SignalOut(ticker=s["ticker"], tier=s.get("tier"), score=s.get("score"), signals=names, on_my_watchlist=s["ticker"] in mine))
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("screener", latest, min_score))
    return ScreenerResponse(signal_date=latest, has_universe=has, items=page, next_cursor=nxt, total=total)
