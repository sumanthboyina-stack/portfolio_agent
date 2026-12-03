"""Investor profile and notification settings (read). Strictly the signed-in owner's own; no secret (push topic, raw address) is returned."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from api.etag import set_etag

from api.schemas.profile import (
    ContactOut, GridCell, GridRow, InvestorOut, NotificationsResponse, PreferencesOut, ProfileResponse, RecentNotification,
)
from api.security.deps import make_ctx_dep
from portfolio_agent.services import investor_service
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import notifications_view as nv
from portfolio_agent.tools.user_profile_db import get_user_profile_for

router = APIRouter(tags=["profile"])
ctx_dep = make_ctx_dep("api:profile")


@router.get("/profile", response_model=ProfileResponse)
def profile(response: Response, ctx: RequestContext = Depends(ctx_dep)) -> ProfileResponse:
    p = get_user_profile_for(ctx)
    set_etag(response, p.version)
    inv = investor_service.get_investor_state(ctx)
    return ProfileResponse(
        display_name=p.display_name, base_currency=p.base_currency, timezone=p.timezone, max_sector_pct=p.max_sector_pct,
        max_issuer_pct=p.max_issuer_pct, max_per_candidate_pct_of_cash=p.max_per_candidate_pct_of_cash,
        max_post_trade_position_pct=p.max_post_trade_position_pct, limits_source=p.limits_source,
        sector_exclusions=[str(x)[:80] for x in (p.sector_exclusions or [])], employer=p.employer,
        pre_clearance_required=bool(p.pre_clearance_required), blackout_start=p.blackout_start, blackout_end=p.blackout_end,
        preferred_horizons=[str(x) for x in (p.preferred_horizons or [])],
        investor=InvestorOut(**{k: inv.get(k) for k in InvestorOut.model_fields}))


@router.get("/notifications", response_model=NotificationsResponse)
def notifications(recent_limit: int = Query(20, ge=1, le=50), ctx: RequestContext = Depends(ctx_dep)) -> NotificationsResponse:
    return notifications_view(ctx, recent_limit)


def contact_out(c: dict) -> ContactOut:
    return ContactOut(id=c["id"], kind=c["kind"], channel=c["channel"], title=c["title"], masked=c["masked"], badge=c["badge"],
                      verified=c["verified"], opted_out=c["opted_out"], can_remove=c["can_remove"],
                      can_verify_by_code=c["can_verify_by_code"], can_confirm_push=c["can_confirm_push"])


def notifications_view(ctx: RequestContext, recent_limit: int = 20) -> NotificationsResponse:
    v = nv.load_user_view(ctx, recent_limit=recent_limit)
    pr = v["preferences"]
    return NotificationsResponse(
        contacts=[ContactOut(id=c["id"], kind=c["kind"], channel=c["channel"], title=c["title"], masked=c["masked"], badge=c["badge"],
                             verified=c["verified"], opted_out=c["opted_out"], can_remove=c["can_remove"],
                             can_verify_by_code=c["can_verify_by_code"], can_confirm_push=c["can_confirm_push"]) for c in v["contacts"]],
        grid=[GridRow(category=r["category"], label=r["label"], cells=[GridCell(**{k: c.get(k) for k in GridCell.model_fields}) for c in r["cells"]])
              for r in v["grid"]],
        preferences=PreferencesOut(**{k: pr.get(k) for k in PreferencesOut.model_fields}),
        can_test={k: bool(x) for k, x in v["can_test"].items()},
        recent=[RecentNotification(when=r["When"], type=r["Type"], channel=r["Channel"], status=r["Status"], message=(r["Message"] or "")[:300])
                for r in v["recent"]])
