"""Predictions (list, per-ticker detail) and the validation scorecard. The shared forecast plus the VIEWER's own private forecasts
only; segment filters ("Portfolio", "Watchlist") bind to the viewer's own tickers, and an empty book is an empty result."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from api.errors import BadRequest, NotFoundProblem
from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.schemas.predictions import HistoryPoint, MetricRow, PredictionDetail, PredictionOut, PredictionRow, ValidationResponse
from api.security.deps import make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import predictions_view as pv
from portfolio_agent.services.views import validation_view as vv

router = APIRouter(tags=["predictions"])
ctx_dep = make_ctx_dep("api:predictions")
_TICKER = re.compile(r"^[A-Z0-9.\-^=]{1,20}$")


def _f(v):
    """pandas/sqlite NaN -> None, numpy -> python."""
    if v is None:
        return None
    try:
        if v != v:
            return None
    except Exception:
        pass
    return v.item() if hasattr(v, "item") else v


def _txt(v, n):
    v = _f(v)
    return None if v is None else str(v)[:n]


def _out(r: dict, cls=PredictionOut, **extra):
    g = lambda k: _f(r.get(k))
    return cls(
        id=int(r["id"]), ticker=r["ticker"], as_of_date=g("as_of_date"), horizon_days=g("horizon_days"),
        recommendation=g("recommendation"), confidence=g("confidence"), conviction_score=g("conviction_score"),
        composite_score=g("composite_score"), predicted_direction=g("predicted_direction"),
        predicted_return_low=g("predicted_return_low"), predicted_return_high=g("predicted_return_high"),
        fundamental_score=g("fundamental_score"), research_score=g("research_score"), macro_score=g("macro_score"),
        news_score=g("news_score"), model_name=_txt(r.get("model_name"), 120), evaluation_status=g("evaluation_status"),
        outcome=g("outcome"), actual_return=g("actual_return"), changed_from_previous=bool(g("changed_from_previous")),
        previous_prediction=_txt(r.get("previous_prediction"), 60), created_at=g("created_at"),
        is_own_private=r.get("scope") == "private", reasoning=_txt(r.get("reasoning_text") or r.get("reasoning"), 4000), **extra)


def _ticker(t: str) -> str:
    t = t.strip().upper()
    if not _TICKER.match(t):
        raise BadRequest("Invalid ticker.")
    return t


@router.get("/predictions", response_model=Page[PredictionRow])
def list_predictions(request: Request, as_of: date | None = Query(None), horizon_days: int | None = Query(None, ge=1, le=400),
                     min_conviction: float = Query(0, ge=0, le=10), limit: int = limit_query(), cursor: str | None = cursor_query(),
                     ctx: RequestContext = Depends(ctx_dep)):
    df = pv._load_predictions(as_of, horizon_days, min_conviction, owner=ctx.actor)
    if df.empty:                                  # the empty-table case used to crash the Streamlit page (finding 19)
        return Page[PredictionRow](items=[], next_cursor=None, total=0)
    rows = df.to_dict("records")
    overlay = pv._personal_overlay(ctx, sorted({r["ticker"] for r in rows}))
    items = []
    for r in rows:
        o = overlay.get(r["ticker"].upper(), {})
        items.append(_out(r, PredictionRow, held=bool(o.get("held")), weight_pct=o.get("weight_pct"),
                          restricted=bool(o.get("restricted")), blackout=bool(o.get("blackout"))))
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("predictions", as_of, horizon_days, min_conviction))
    return Page[PredictionRow](items=page, next_cursor=nxt, total=total)


@router.get("/predictions/{ticker}", response_model=PredictionDetail)
def prediction_detail(ticker: str, as_of: date | None = Query(None), ctx: RequestContext = Depends(ctx_dep)) -> PredictionDetail:
    t = _ticker(ticker)
    rows = pv.load_ticker_day_rows(t, as_of.isoformat() if as_of else None, owner=ctx.actor)
    hist = pv._load_ticker_history(t, owner=ctx.actor)
    latest_date = max((r["as_of_date"] for r in rows if r.get("as_of_date")), default=None)
    latest = [r for r in rows if r.get("as_of_date") == latest_date] if as_of is None else rows
    history = [] if hist.empty else [
        HistoryPoint(as_of_date=_f(h["as_of_date"]), horizon_days=_f(h["horizon_days"]), recommendation=_f(h["recommendation"]),
                     composite_score=_f(h["composite_score"]), outcome=_f(h["outcome"]), actual_return=_f(h["actual_return"]))
        for h in hist.tail(500).to_dict("records")]
    if not latest and not history:
        raise NotFoundProblem()
    return PredictionDetail(ticker=t, company_name=pv._cname(t)[:200], as_of_date=latest_date,
                            latest=[_out(r) for r in latest[:20]], history=history)


Segment = Literal["All", "Portfolio", "Watchlist", "My Tickers", "New Opportunities"]


@router.get("/validation", response_model=ValidationResponse)
def validation(segment: Segment = Query("All"), lookback_days: int = Query(90, ge=1, le=3650),
               ctx: RequestContext = Depends(ctx_dep)) -> ValidationResponse:
    rows = vv._compute_filtered_metrics(None, lookback_days, segment, portfolio_tickers=vv._load_portfolio_tickers(ctx),
                                        watchlist_tickers=vv._load_watchlist_tickers(ctx))
    return ValidationResponse(segment=segment, lookback_days=lookback_days, rows=[
        MetricRow(horizon_days=r["horizon_days"], lookback_days=r["lookback_days"], num_predictions=r["num_predictions"],
                  directional_accuracy=r["directional_accuracy"], in_range_pct=r["in_range_pct"],
                  mean_excess_return=r["mean_excess_return"], brier_score=r["brier_score"],
                  high_conviction_accuracy=r["high_conviction_accuracy"], low_conviction_accuracy=r["low_conviction_accuracy"])
        for r in rows])
