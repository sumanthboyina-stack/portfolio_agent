"""Extras for the Profile and Opportunity Engine pages: investor-profile options, custom allocation, the disclaimer stamp, and the per-opportunity
portfolio-fit / history context. Every read and write is the signed-in owner's own; logic lives in services (views/profile_page_view)."""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Response

from api.errors import BadRequest
from api.etag import if_match_version, set_etag
from api.schemas.profile_page import AllocationSet, DisclaimerSet, InvestorOptionsResponse, OppContextResponse
from api.schemas.user_writes import ActionResult
from api.security.deps import make_ctx_dep
from portfolio_agent.services import investor_service as inv
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import profile_page_view as ppv
from portfolio_agent.tools.user_profile_db import get_user_profile_for, update_user_profile_for

ctx_dep = make_ctx_dep("api:profile-page")
router = APIRouter(tags=["profile-page"], dependencies=[Depends(ctx_dep)])   # authenticate BEFORE any header/body validation


@router.get("/investor/options", response_model=InvestorOptionsResponse)
def investor_options(response: Response, ctx: RequestContext = Depends(ctx_dep)) -> InvestorOptionsResponse:
    out = ppv.investor_options(ctx)
    set_etag(response, out["profile_version"])
    return InvestorOptionsResponse(**out)


@router.put("/investor/allocation", response_model=ActionResult)
def allocation_set(body: AllocationSet, ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    """Replaces the owner's own target allocation (validated by the service). Unversioned per-owner state, like the other investor writes."""
    try:
        inv.set_custom_allocation(ctx, {k: v.model_dump() for k, v in body.bands.items()}, reason="set on Profile page")
    except ValueError as exc:
        raise BadRequest(str(exc)[:300]) from exc
    return ActionResult(status="saved")


@router.delete("/investor/allocation", response_model=ActionResult)
def allocation_clear(ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    return ActionResult(status="cleared" if inv.clear_custom_allocation(ctx, reason="reset on Profile page") else "unchanged")


@router.post("/profile/disclaimer", response_model=ActionResult)
def disclaimer_set(body: DisclaimerSet, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    """Stamp on first acceptance, keep the original stamp while it stays accepted, clear it when withdrawn (as the Streamlit form did)."""
    p = get_user_profile_for(ctx)
    stamp = (p.disclaimer_accepted_at or datetime.now(timezone.utc).isoformat()) if body.accepted else None
    update_user_profile_for(ctx, expected_version=version, disclaimer_accepted_at=stamp)
    return ActionResult(status="accepted" if body.accepted else "withdrawn")


@router.get("/opportunities/context", response_model=OppContextResponse)
def opportunities_context(date: date_type | None = Query(None, description="Context for that day's batch (default: the latest)"),
                          ctx: RequestContext = Depends(ctx_dep)) -> OppContextResponse:
    from portfolio_agent.services import account_service as acct_svc
    from portfolio_agent.tools.opportunity_engine import get_daily_opportunities

    book = [h.to_dict() if hasattr(h, "to_dict") else dict(h) for h in acct_svc.list_holdings_for(ctx)]
    return OppContextResponse(**ppv.opportunity_context(
        ctx, get_daily_opportunities(top_n=15, holdings=book, as_of_date=date.isoformat() if date else None)))
