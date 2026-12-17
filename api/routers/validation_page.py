"""Validation page: scorecards for the viewer's own Portfolio / Watchlist (+ shared Opportunities), the evaluated-prediction history,
Plans & Simulation, and the admin-only switch to sim_guardrail_mode = cap. Owner from the session; logic in
portfolio_agent.services.views.validation_board_view."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.schemas.validation_page import CapBanner, EvaluatedRow, PlansResponse, ValidationBoard
from api.security.deps import make_admin_dep, make_ctx_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import validation_board_view as vb

router = APIRouter(tags=["validation"])
ctx_dep = make_ctx_dep("api:validation-board")
admin_dep = make_admin_dep("api:validation-board")


@router.get("/validation-board", response_model=ValidationBoard)
def validation_board(lookback_days: int = Query(vb.LOOKBACK, ge=vb.MIN_LOOKBACK, le=vb.MAX_LOOKBACK, description="Only predictions made in the last N days count"),
                     ctx: RequestContext = Depends(ctx_dep)) -> ValidationBoard:
    return ValidationBoard(**vb.board(ctx, lookback_days))


@router.get("/validation-board/history", response_model=Page[EvaluatedRow])
def validation_history(request: Request, wrong_only: bool = Query(False), limit: int = limit_query(), cursor: str | None = cursor_query(),
                       lookback_days: int = Query(vb.LOOKBACK, ge=vb.MIN_LOOKBACK, le=vb.MAX_LOOKBACK),
                       ctx: RequestContext = Depends(ctx_dep)) -> Page[EvaluatedRow]:
    rows = [EvaluatedRow(**r) for r in vb.history(ctx, wrong_only, lookback_days)]
    page, nxt, total = paginate(rows, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("validation-history", ctx.actor, wrong_only, lookback_days))
    return Page[EvaluatedRow](items=page, next_cursor=nxt, total=total)


@router.get("/validation-board/plans", response_model=PlansResponse)
def validation_plans(ctx: RequestContext = Depends(ctx_dep)) -> PlansResponse:
    return PlansResponse(**vb.plans())


@router.get("/validation-board/cap-banner", response_model=CapBanner)
def validation_cap_banner(ctx: RequestContext = Depends(ctx_dep)) -> CapBanner:
    return CapBanner(**vb.cap_banner(ctx))


@router.post("/validation-board/cap-mode", response_model=CapBanner)
def validation_switch_cap(ctx: RequestContext = Depends(admin_dep)) -> CapBanner:
    vb.switch_to_cap(ctx)
    return CapBanner(**vb.cap_banner(ctx))
