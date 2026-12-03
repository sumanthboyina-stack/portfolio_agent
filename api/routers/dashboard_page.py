"""Today page extras: the owner's attention queue + "What Fired" feed, and the macro strip. Read-only; logic lives in
portfolio_agent.services.views.dashboard_queue_view. Owner always comes from the session."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from api.schemas.dashboard_page import FiredItem, MacroResponse, QueueItem, QueueResponse
from api.security.deps import make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import dashboard_queue_view as qv
from portfolio_agent.services.views import dashboard_view

router = APIRouter(tags=["dashboard"])
ctx_dep = make_ctx_dep("api:dashboard-page")


@router.get("/dashboard/queue", response_model=QueueResponse)
def dashboard_queue(ctx: RequestContext = Depends(ctx_dep)) -> QueueResponse:
    d = dashboard_view.load_dashboard(ctx.actor)
    if d.get("no_db"):
        return QueueResponse(queue=[], fired=[])
    return QueueResponse(queue=[QueueItem(**i) for i in qv.build_queue(d)], fired=[FiredItem(**i) for i in qv.build_fired_feed(d)],
                         sync_date=d.get("sync_date"))


@router.get("/dashboard/macro", response_model=MacroResponse)
def dashboard_macro(ctx: RequestContext = Depends(ctx_dep)) -> MacroResponse:
    m = qv.load_macro()
    if not m:
        return MacroResponse(available=False)
    return MacroResponse(available=True, **{k: m.get(k) for k in ("vix", "t10", "t2", "ff", "cpi", "hy", "spread", "regime")})
