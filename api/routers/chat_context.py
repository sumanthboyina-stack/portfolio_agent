"""Chat: the deterministic policy / fit / position panel for a ticker (the caller's own data; read-only)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends

from api.errors import BadRequest
from api.schemas.chat_context import TickerContextOut
from api.security.deps import make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import chat_ticker_context_view as view

ctx_dep = make_ctx_dep("api:chat")
router = APIRouter(prefix="/chat", tags=["chat"], dependencies=[Depends(ctx_dep)])
_TICKER = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")


@router.get("/ticker-context/{ticker}", response_model=TickerContextOut)
def ticker_context(ticker: str, ctx: RequestContext = Depends(ctx_dep)) -> TickerContextOut:
    if not _TICKER.match(ticker):
        raise BadRequest("Invalid ticker.")
    return TickerContextOut(**view.build(ctx, ticker))
