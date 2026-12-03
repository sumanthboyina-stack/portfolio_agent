"""Portfolio value / return time series (the Performance section). Owner-scoped, read-only, no network call; benchmark indices are not included."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from api.errors import NotFoundProblem
from api.routers.portfolio import _own_accounts
from api.schemas.trend import TrendResponse
from api.security.deps import make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import trend_view

ctx_dep = make_ctx_dep("api:portfolio-trend")
router = APIRouter(tags=["portfolio"])


@router.get("/portfolio/trend", response_model=TrendResponse)
def trend(scope: str = Query("all", max_length=20, pattern=r"^(all|[0-9]{1,12})$"), period: Literal["1M", "3M", "6M", "1Y", "All"] = "3M",
          security_type: Literal["all", "stocks", "funds"] = "all", ctx: RequestContext = Depends(ctx_dep)) -> TrendResponse:
    if scope != "all" and int(scope) not in {a["account_id"] for a in _own_accounts(ctx)}:
        raise NotFoundProblem("Not found.")                       # another owner's account id is indistinguishable from a missing one
    data = trend_view.load_trend(ctx, scope=scope, period=period, security_type=security_type)
    return TrendResponse(scope=scope, period=period, security_type=security_type, **data)
