"""Opportunity Engine + screener. The ranking is judged against the VIEWER's own book and labelled with the viewer's own compliance
rules (restricted list, blackout, pre-clearance). A forecast stance, never a trade instruction."""

from __future__ import annotations

import json

from datetime import date as date_type

from fastapi import APIRouter, Depends, Query, Request

from api.pagination import cursor_query, fingerprint, limit_query, paginate
from api.schemas.opportunities import DroppedOut, OpportunitiesResponse, OpportunityOut, ScreenerResponse, SignalOut, WithheldOut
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


_LOOKBACK_BATCHES = 30   # how far back "new" / "streak" / "returning" look


def _viewable(ctx: RequestContext, ranked: list[dict]) -> tuple[list[dict], list[tuple[str, dict]]]:
    """Split a ranking into what this viewer may see and what is withheld by their own compliance rules (restricted list, blackout)."""
    ok: list[dict] = []
    withheld: list[tuple[str, dict]] = []
    for o in ranked:
        label = compliance_label(ctx.actor, str(o["ticker"]).upper(), side="BUY")
        if label["withhold"]:
            withheld.append((str(o["ticker"]).upper(), label))
        else:
            ok.append({**o, "_label": label})
    return ok, withheld


def _trend_fields(ticker: str, as_of: str, dates: list[str], calls: dict[str, dict[str, dict]]) -> dict:
    """new / continuing / returning + streak, from the shared per-batch calls. *dates* is newest-first and contains *as_of*."""
    i = dates.index(as_of)
    older = dates[i + 1:i + 1 + _LOOKBACK_BATCHES]
    qualified = lambda day: (calls.get(day, {}).get(ticker) or {}).get("call") is not None
    streak = 1
    for day in older:
        if not qualified(day):
            break
        streak += 1
    if not older:
        return {}
    if streak >= 2:
        return {"trend": "continuing", "streak": streak}
    seen = next((d for d in older if qualified(d)), None)
    return {"trend": "returning", "streak": 1, "last_seen": seen} if seen else {"trend": "new", "streak": 1}


@router.get("/opportunities", response_model=OpportunitiesResponse)
def opportunities(top_n: int = Query(8, ge=1, le=15), date: date_type | None = Query(None, description="Show that day's batch (default: the latest)"),
                  ctx: RequestContext = Depends(ctx_dep)) -> OpportunitiesResponse:
    from portfolio_agent.tools.opportunity_engine import (
        get_batch_calls, get_daily_opportunities, latest_trending_opportunity_date, list_trending_opportunity_dates)

    book = [h.to_dict() if hasattr(h, "to_dict") else dict(h) for h in acct_svc.list_holdings_for(ctx)]
    as_of = date.isoformat() if date else None
    ranked = get_daily_opportunities(top_n=15, holdings=book, as_of_date=as_of)   # judged against THIS owner's book (never the combined one)
    weights = _weights(book)
    held = {str(h.get("ticker") or "").upper() for h in book if (h.get("shares") or 0) > 0}
    latest = latest_trending_opportunity_date()
    day = as_of or latest
    dates = list_trending_opportunity_dates()
    # Compare with the batch before this one (only when this day actually is a batch day).
    prev_day = dates[dates.index(day) + 1] if day in dates and dates.index(day) + 1 < len(dates) else None
    window = dates[dates.index(day):dates.index(day) + 1 + _LOOKBACK_BATCHES] if day in dates else []
    calls = get_batch_calls(window) if prev_day else {}
    prev_view, _ = _viewable(ctx, get_daily_opportunities(top_n=15, holdings=book, as_of_date=prev_day)) if prev_day else ([], [])
    prev_rank = {str(o["ticker"]).upper(): n for n, o in enumerate(prev_view, 1)}

    visible, withheld_raw = _viewable(ctx, ranked)
    withheld = [WithheldOut(ticker=t, status=lab["status"], reason=(str(lab["reason"])[:300] if lab["reason"] else None)) for t, lab in withheld_raw]
    from portfolio_agent.services.views.opportunity_enrich import enrich, parse_panel

    from portfolio_agent.tools.company_names import get_company_names

    names = get_company_names([str(o["ticker"]) for o in visible[:top_n]])
    extra_by = enrich([str(o["ticker"]) for o in visible[:top_n]], ctx.actor)
    shown: list[OpportunityOut] = []
    for o in visible[:top_n]:
        t, label = str(o["ticker"]).upper(), o["_label"]
        extra: dict = _trend_fields(t, day, window, calls) if prev_day else {}
        rank = len(shown) + 1
        if prev_day:
            extra["prev_rank"] = prev_rank.get(t)
            extra["rank_change"] = (prev_rank[t] - rank) if t in prev_rank else None
        shown.append(OpportunityOut(
            rank=rank, ticker=t, company_name=(names.get(t) or None), call=o.get("call"), opportunity_score=o.get("opportunity_score"),
            recommendation=o.get("recommendation"), composite_score=o.get("composite_score"), already_held=t in held,
            weight_pct=weights.get(t), compliance_status=label["status"], actionable=bool(label["cleared"]),
            note="Needs your own pre-clearance approval before any trade." if label["needs_approval"] else None,
            why=(str(o["why"])[:1500] if o.get("why") else None), panel=parse_panel(o.get("panel_summary")), **extra_by.get(t, {}), **extra))

    dropped: list[DroppedOut] = []
    if prev_day:
        now_shown = {i.ticker for i in shown}
        now_withheld = {w.ticker for w in withheld}
        today_calls = calls.get(day, {})
        for n, o in enumerate(prev_view[:top_n], 1):
            t = str(o["ticker"]).upper()
            if t in now_shown or t in now_withheld:
                continue
            c = today_calls.get(t)
            why = "not_scored" if c is None else ("ranked_lower" if c["call"] is not None else "no_longer_qualifies")
            dropped.append(DroppedOut(ticker=t, prev_rank=n, now=why, recommendation=(c or {}).get("recommendation")))
    return OpportunitiesResponse(as_of=as_of or latest, latest=latest, available_dates=dates, items=shown, withheld=withheld,
                                 previous=prev_day, dropped=dropped)


@router.get("/screener", response_model=ScreenerResponse)
def screener(request: Request, min_score: float = Query(2, ge=0, le=100), limit: int = limit_query(),
             cursor: str | None = cursor_query(), date: date_type | None = Query(None, description="Signals of that day (default: the latest)"),
             ctx: RequestContext = Depends(ctx_dep)) -> ScreenerResponse:
    from portfolio_agent.tools.universe_db import get_latest_signal_date, get_signals, has_any_universe_data
    from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for

    has = bool(has_any_universe_data())
    latest = date.isoformat() if date else get_latest_signal_date()
    mine = set(load_watchlist_tickers_for(ctx))
    from portfolio_agent.tools.company_names import get_company_names

    signals = get_signals(latest, min_score=min_score) if latest else []
    cnames = get_company_names([str(x["ticker"]) for x in signals])
    items: list[SignalOut] = []
    for s in signals:
        try:
            sigs = json.loads(s.get("signals_json") or "[]")
        except (TypeError, ValueError):
            sigs = []
        names = [str(x)[:80] for x in (sigs if isinstance(sigs, list) else list(sigs))][:30]
        items.append(SignalOut(ticker=s["ticker"], company_name=(cnames.get(str(s["ticker"]).upper()) or None), tier=s.get("tier"), score=s.get("score"), signals=names, on_my_watchlist=s["ticker"] in mine))
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("screener", latest, min_score))
    return ScreenerResponse(signal_date=latest, has_universe=has, items=page, next_cursor=nxt, total=total)
