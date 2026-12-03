"""Writes on the caller's OWN data: watchlist, restricted list, profile, investor profile, goals, notifications.

Versioned records (user profile, goals) need If-Match (428 / 412). Contacts, routing cells, notification preferences and the restricted
list/watchlist rows are unversioned, idempotent per-owner state: they are changed by POST/DELETE without If-Match (documented in
docs/security-debt.md as a deliberate exception, not an oversight). Every id is resolved inside the caller's own rows -> 404 otherwise."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Response, status

from api.errors import BadRequest, NotFoundProblem
from api.etag import if_match_version, set_etag
from api.routers.profile import contact_out, notifications_view
from api.schemas.profile import ContactOut, NotificationsResponse, ProfileResponse
from api.schemas.user_writes import (
    ActionResult, CodeConfirm, ContactAdd, GoalCreate, GoalDetail, GoalPatch, PreferencesSet, ProfilePatch, ProfilePick, PushSetupOut,
    QuizAnswers, QuizResultOut, RestrictedAdd, RestrictedOut, Removed, ReserveSet, RoutingSet, TestSend, WatchlistAdd, WatchlistAddResult,
)
from api.security.deps import make_ctx_dep
from portfolio_agent.services import investor_service as inv
from portfolio_agent.services import notification_service as ns
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import notifications_view as nv
from portfolio_agent.tools import notification_contacts_db as cdb
from portfolio_agent.tools import restricted_list_db as rdb
from portfolio_agent.tools import watchlist_db as wdb
from portfolio_agent.tools.user_profile_db import get_user_profile_for, update_user_profile_for

ctx_dep = make_ctx_dep("api:user-write")
router = APIRouter(tags=["user-writes"], dependencies=[Depends(ctx_dep)])   # authenticate BEFORE any header/body validation
WATCHLIST_CAP = 70
_TICKER = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")


def _ticker(t: str) -> str:
    if not _TICKER.match(t):
        raise BadRequest("Invalid ticker.")
    return t.upper()


# ── watchlist ────────────────────────────────────────────────────────────────
@router.post("/watchlist", response_model=WatchlistAddResult)
def watchlist_add(body: WatchlistAdd, ctx: RequestContext = Depends(ctx_dep)) -> WatchlistAddResult:
    added, warning = wdb.add_tickers_for(ctx, body.tickers, cap=WATCHLIST_CAP)
    return WatchlistAddResult(added=added, warning=warning, total=len(wdb.load_watchlist_tickers_for(ctx)))


@router.delete("/watchlist/{ticker}", response_model=Removed)
def watchlist_remove(ticker: str, ctx: RequestContext = Depends(ctx_dep)) -> Removed:
    return Removed(removed=wdb.remove_tickers_for(ctx, [_ticker(ticker)]))


# ── restricted list ──────────────────────────────────────────────────────────
@router.get("/restricted", response_model=list[RestrictedOut])
def restricted_list(ctx: RequestContext = Depends(ctx_dep)) -> list[RestrictedOut]:
    return [RestrictedOut(ticker=r["ticker"], reason=(r.get("reason") or None), added_at=r.get("added_at"))
            for r in rdb.list_restricted_for(ctx)][:500]


@router.post("/restricted", response_model=RestrictedOut, status_code=status.HTTP_201_CREATED)
def restricted_add(body: RestrictedAdd, ctx: RequestContext = Depends(ctx_dep)) -> RestrictedOut:
    rdb.add_restricted(body.ticker.upper(), body.reason, ctx.actor)
    r = next(x for x in rdb.list_restricted_for(ctx) if x["ticker"] == body.ticker.upper())
    return RestrictedOut(ticker=r["ticker"], reason=r.get("reason"), added_at=r.get("added_at"))


@router.delete("/restricted/{ticker}", response_model=Removed)
def restricted_remove(ticker: str, ctx: RequestContext = Depends(ctx_dep)) -> Removed:
    t = _ticker(ticker)
    had = any(x["ticker"] == t for x in rdb.list_restricted_for(ctx))
    rdb.remove_restricted(t, ctx.actor)
    return Removed(removed=int(had))


# ── profile ──────────────────────────────────────────────────────────────────
@router.patch("/profile", response_model=ProfileResponse)
def profile_patch(body: ProfilePatch, response: Response, version: int = Depends(if_match_version),
                  ctx: RequestContext = Depends(ctx_dep)):
    from api.routers.profile import profile as read_profile

    fields = {k: (v.isoformat() if k in ("blackout_start", "blackout_end") and v else v) for k, v in body.model_dump(exclude_unset=True).items()}
    update_user_profile_for(ctx, expected_version=version, **fields)
    return read_profile(response, ctx)


# ── investor profile ─────────────────────────────────────────────────────────
@router.post("/investor/profile", response_model=ActionResult)
def investor_pick(body: ProfilePick, ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    row = inv.pick_profile(ctx, body.profile, acknowledge_above_cap=body.acknowledge_above_cap)
    return ActionResult(status=str(row["profile"]))


@router.post("/investor/quiz", response_model=QuizResultOut)
def investor_quiz(body: QuizAnswers, ctx: RequestContext = Depends(ctx_dep)) -> QuizResultOut:
    r = inv.take_quiz(ctx, dict(body.answers))
    return QuizResultOut(profile=r.profile, cap_profile=r.cap_profile if r.cap_answered else None,
                         preference_profile=r.preference_profile, unanswered=[str(x)[:40] for x in r.unanswered])


@router.post("/investor/reserve", response_model=ActionResult)
def investor_reserve(body: ReserveSet, ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    inv.set_emergency_reserve(ctx, body.amount)
    return ActionResult()


# ── goals ────────────────────────────────────────────────────────────────────
def _goal(g: dict) -> GoalDetail:
    return GoalDetail(id=g["goal_id"], goal_type=g["goal_type"], name=g["name"], target_amount=g.get("target_amount"),
                      target_date=g.get("target_date"), status=g["status"], version=g.get("version") or 1)


def _own_goal(ctx: RequestContext, goal_id: int) -> dict:
    for g in inv.list_goals(ctx):
        if g["goal_id"] == goal_id:
            return g
    raise NotFoundProblem("Not found.")


@router.get("/goals", response_model=list[GoalDetail])
def goals_list(ctx: RequestContext = Depends(ctx_dep)) -> list[GoalDetail]:
    return [_goal(g) for g in inv.list_goals(ctx)][:200]


@router.get("/goals/{goal_id}", response_model=GoalDetail)
def goal_get(goal_id: int, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> GoalDetail:
    g = _own_goal(ctx, goal_id)
    set_etag(response, g.get("version"))
    return _goal(g)


@router.post("/goals", response_model=GoalDetail, status_code=status.HTTP_201_CREATED)
def goal_create(body: GoalCreate, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> GoalDetail:
    g = inv.add_goal(ctx, goal_type=body.goal_type, name=body.name, target_amount=body.target_amount,
                     target_date=body.target_date.isoformat() if body.target_date else None)
    response.headers["Location"] = f"/api/v1/goals/{g['goal_id']}"
    set_etag(response, g.get("version"))
    return _goal(g)


@router.patch("/goals/{goal_id}", response_model=GoalDetail)
def goal_patch(goal_id: int, body: GoalPatch, response: Response, version: int = Depends(if_match_version),
               ctx: RequestContext = Depends(ctx_dep)) -> GoalDetail:
    _own_goal(ctx, goal_id)
    fields = {k: (v.isoformat() if k == "target_date" and v else v) for k, v in body.model_dump(exclude_unset=True).items()}
    g = inv.update_goal(ctx, goal_id, expected_version=version, **fields)
    set_etag(response, g.get("version"))
    return _goal(g)


@router.delete("/goals/{goal_id}", response_model=Removed)
def goal_delete(goal_id: int, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)) -> Removed:
    _own_goal(ctx, goal_id)
    inv.remove_goal(ctx, goal_id, expected_version=version)
    return Removed(removed=1)


# ── notifications ────────────────────────────────────────────────────────────
@router.post("/notifications/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def contact_add(body: ContactAdd, ctx: RequestContext = Depends(ctx_dep)) -> ContactOut:
    row = ns.add_contact(ctx, body.channel, body.address)
    return contact_out(nv.contact_rows([row])[0])


def _contact(ctx: RequestContext, contact_id: int) -> dict:
    return cdb.get_contact(ctx.actor, contact_id)         # raises ContactNotFound -> 404 for a missing OR another owner's id


@router.delete("/notifications/contacts/{contact_id}", response_model=Removed)
def contact_remove(contact_id: int, ctx: RequestContext = Depends(ctx_dep)) -> Removed:
    _contact(ctx, contact_id)
    ns.remove_contact(ctx, contact_id)
    return Removed(removed=1)


@router.post("/notifications/contacts/{contact_id}/opt-out", response_model=ContactOut)
def contact_opt_out(contact_id: int, ctx: RequestContext = Depends(ctx_dep)) -> ContactOut:
    _contact(ctx, contact_id)
    return contact_out(nv.contact_rows([ns.opt_out(ctx, contact_id)])[0])


@router.post("/notifications/contacts/{contact_id}/opt-in", response_model=ContactOut)
def contact_opt_in(contact_id: int, ctx: RequestContext = Depends(ctx_dep)) -> ContactOut:
    _contact(ctx, contact_id)
    return contact_out(nv.contact_rows([ns.opt_in(ctx, contact_id)])[0])


@router.post("/notifications/contacts/{contact_id}/verification", response_model=ActionResult)
def verification_start(contact_id: int, ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    _contact(ctx, contact_id)
    ns.start_email_verification(ctx, contact_id)
    return ActionResult(status="code_sent")


@router.post("/notifications/contacts/{contact_id}/verification/confirm", response_model=ContactOut)
def verification_confirm(contact_id: int, body: CodeConfirm, ctx: RequestContext = Depends(ctx_dep)) -> ContactOut:
    _contact(ctx, contact_id)
    ns.confirm_email_code(ctx, contact_id, body.code)
    return contact_out(nv.contact_rows([_contact(ctx, contact_id)])[0])


@router.post("/notifications/routing", response_model=NotificationsResponse)
def routing_set(body: RoutingSet, ctx: RequestContext = Depends(ctx_dep)) -> NotificationsResponse:
    ns.set_routing(ctx, body.category, body.channel, body.enabled)
    return notifications_view(ctx)


@router.post("/notifications/preferences", response_model=NotificationsResponse)
def preferences_set(body: PreferencesSet, ctx: RequestContext = Depends(ctx_dep)) -> NotificationsResponse:
    ns.update_preferences(ctx, **body.model_dump(exclude_unset=True))
    return notifications_view(ctx)


def _push(ctx: RequestContext, row: dict) -> PushSetupOut:
    setup = nv.push_setup(__import__("portfolio_agent.tools.notification_settings_db", fromlist=["x"]).get_notification_settings(), row["address"])
    return PushSetupOut(topic=row["address"], url=setup["url"], verified=bool(row["verified"]))


@router.post("/notifications/push/setup", response_model=PushSetupOut)
def push_setup(ctx: RequestContext = Depends(ctx_dep)) -> PushSetupOut:
    return _push(ctx, ns.setup_push(ctx))


@router.post("/notifications/push/regenerate", response_model=PushSetupOut)
def push_regenerate(ctx: RequestContext = Depends(ctx_dep)) -> PushSetupOut:
    return _push(ctx, ns.regenerate_push_topic(ctx))


@router.post("/notifications/push/confirm", response_model=ActionResult)
def push_confirm(ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    ns.confirm_push_received(ctx)
    return ActionResult(status="verified")


@router.post("/notifications/test", response_model=ActionResult)
def send_test(body: TestSend, ctx: RequestContext = Depends(ctx_dep)) -> ActionResult:
    r = ns.send_test(ctx, body.channel)
    return ActionResult(status=str(r.get("status", "sent"))[:60] if isinstance(r, dict) else "sent")
