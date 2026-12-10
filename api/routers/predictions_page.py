"""Predictions page: the board (system strip + the viewer's holdings/watchlist predictions), the per-ticker drill-down and its price series.
Shared forecasts plus the VIEWER's own private forecasts only; owner from the session, never a parameter. Logic in
portfolio_agent.services.views.predictions_board_view."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query

from api.errors import BadRequest, NotFoundProblem
from api.schemas.predictions_page import BoardResponse, DrillResponse, PriceSeries
from api.security.deps import make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import predictions_board_view as bv

router = APIRouter(tags=["predictions"])
ctx_dep = make_ctx_dep("api:predictions-board")
_TICKER = re.compile(r"^[A-Z0-9.\-^=]{1,20}$")


def _ticker(t: str) -> str:
    t = t.strip().upper()
    if not _TICKER.match(t):
        raise BadRequest("Invalid ticker.")
    return t


@router.get("/predictions-board", response_model=BoardResponse)
def predictions_board(as_of: date | None = Query(None), as_of_end: date | None = Query(None), horizon_days: int | None = Query(None, ge=1, le=400),
                      min_conviction: float = Query(0, ge=0, le=10), trigger: Literal["All", "scheduled", "event"] = Query("All"),
                      hide_low_edge: bool = Query(False), ctx: RequestContext = Depends(ctx_dep)) -> BoardResponse:
    return BoardResponse(**bv.board(ctx, as_of, horizon_days, min_conviction, trigger, hide_low_edge, as_of_end))


@router.get("/predictions-board/{ticker}", response_model=DrillResponse)
def predictions_drill(ticker: str, as_of: date | None = Query(None), ctx: RequestContext = Depends(ctx_dep)) -> DrillResponse:
    t = _ticker(ticker)
    out = bv.drill(ctx, t, as_of.isoformat() if as_of else None)
    if out is None:
        raise NotFoundProblem()
    return DrillResponse(**out)


@router.get("/predictions-board/{ticker}/prices", response_model=PriceSeries)
def predictions_prices(ticker: str, period: Literal["1mo", "3mo", "6mo", "1y"] = Query("6mo"),
                       ctx: RequestContext = Depends(ctx_dep)) -> PriceSeries:
    s = bv.price_series(_ticker(ticker), period)
    return (PriceSeries(available=False, dates=[], open=[], close=[], volume=[], sma20=[], sma50=[], sma200=[], rsi14=[]) if s is None
            else PriceSeries(available=True, **s))
