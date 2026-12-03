"""Admin: users, access requests, the pipeline phase-skip list, the Database viewer (fixed named queries) and Validation QA data. Every route
needs an enabled administrator. The viewer accepts only a query NAME from a closed set plus validated dates / limits: no SQL from the client."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status

from api.errors import Conflict, NotFoundProblem
from api.pagination import cursor_query, fingerprint, limit_query, paginate
from api.schemas.admin import (
    AccessRequestOut, ApproveBody, DbCounts, ModelCount, OutcomeRow, OutcomesResponse, QueryOut, ReturnRow, SkipOut, SkipSet, TableOut, UserInvite,
    UserOut,
)
from api.schemas.user_writes import Removed
from api.security.deps import make_admin_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import database_view as dbv
from portfolio_agent.services.views import validation_view as vv
from portfolio_agent.tools import access_requests_db as ardb
from portfolio_agent.tools import auth_users_db as udb
from portfolio_agent.tools import restricted_list_db as rdb
from portfolio_agent.tools.holdings_db import record_audit_event

admin = make_admin_dep("api:admin")
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(admin)])
_TICKER = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")


def _tag(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12]


def _user(u) -> UserOut:
    return UserOut(id=u.id, email=u.email, owner=u.owner, role=u.role, enabled=bool(u.enabled), bound=bool(u.subject),
                   last_login_at=u.last_login_at, created_at=u.created_at)


def _audit(ctx: RequestContext, op: str, **after) -> None:
    record_audit_event(actor=ctx.actor, source=ctx.source, request_id=ctx.request_id, operation=op, after=after)


def _enabled_admins(excluding_id: int | None = None) -> int:
    return sum(1 for u in udb.list_users() if u.enabled and u.role == "admin" and u.id != excluding_id)


# ── users ────────────────────────────────────────────────────────────────────
@router.get("/users", response_model=list[UserOut])
def users() -> list[UserOut]:
    return [_user(u) for u in udb.list_users()][:500]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def invite(body: UserInvite, ctx: RequestContext = Depends(admin)) -> UserOut:
    existing = next((u for u in udb.list_users() if u.email.lower() == body.email.lower()), None)
    if existing and existing.role == "admin" and existing.enabled and body.role != "admin" and _enabled_admins(existing.id) == 0:
        raise Conflict("That would leave no administrator.")
    owner = body.owner or (existing.owner if existing else "u_" + secrets.token_hex(6))
    u = udb.invite_user(body.email, owner=owner, role=body.role)
    _audit(ctx, "admin_invite_user", email_tag=_tag(u.email), role=u.role, owner=u.owner, reinvite=bool(existing))
    return _user(u)


@router.post("/users/{user_id}/disable", response_model=UserOut)
def disable(user_id: int, ctx: RequestContext = Depends(admin)) -> UserOut:
    u = udb.get_user_by_id(user_id)
    if u is None:
        raise NotFoundProblem("Not found.")
    if u.owner == ctx.actor:
        raise Conflict("You cannot disable your own account.")
    if u.role == "admin" and u.enabled and _enabled_admins(u.id) == 0:
        raise Conflict("That would leave no administrator.")
    udb.disable_user(u.email)
    _audit(ctx, "admin_disable_user", email_tag=_tag(u.email), user_id=u.id)
    return _user(udb.get_user_by_id(user_id))


# ── access requests ──────────────────────────────────────────────────────────
@router.get("/access-requests", response_model=list[AccessRequestOut])
def access_requests(status_: Literal["pending", "approved", "denied", "all"] = Query("pending", alias="status")) -> list[AccessRequestOut]:
    rows = ardb.list_requests(None if status_ == "all" else status_)
    return [AccessRequestOut(id=r.id, name=r.name[:200], email=r.email, message=(r.message or "")[:2000], status=r.status, created_at=r.created_at)
            for r in rows][:500]


def _pending(request_id: int):
    r = next((x for x in ardb.list_requests(None) if x.id == request_id), None)
    if r is None:
        raise NotFoundProblem("Not found.")
    if r.status != "pending":
        raise Conflict("That request was already reviewed.")
    return r


@router.post("/access-requests/{request_id}/approve", response_model=UserOut)
def approve(request_id: int, body: ApproveBody, ctx: RequestContext = Depends(admin)) -> UserOut:
    r = _pending(request_id)
    u = ardb.approve_request(request_id, owner=body.owner or "u_" + secrets.token_hex(6), role=body.role)
    _audit(ctx, "admin_approve_access_request", request_id=r.id, email_tag=_tag(r.email), role=u.role, owner=u.owner)
    return _user(u)


@router.post("/access-requests/{request_id}/reject", response_model=Removed)
def reject(request_id: int, ctx: RequestContext = Depends(admin)) -> Removed:
    r = _pending(request_id)
    ardb.deny_request(request_id)
    _audit(ctx, "admin_reject_access_request", request_id=r.id, email_tag=_tag(r.email))
    return Removed(removed=1)


# ── pipeline phase-skip list (shared market config) ──────────────────────────
@router.get("/pipeline-skip", response_model=list[SkipOut])
def skip_list() -> list[SkipOut]:
    return [SkipOut(ticker=t, phases=[str(p) for p in c.get("phases", [])][:4], reason=c.get("reason"))
            for t, c in sorted(rdb.list_pipeline_skip().items())][:500]


def _tk(t: str) -> str:
    from api.errors import BadRequest
    if not _TICKER.match(t):
        raise BadRequest("Invalid ticker.")
    return t.upper()


@router.put("/pipeline-skip/{ticker}", response_model=SkipOut)
def skip_set(ticker: str, body: SkipSet, ctx: RequestContext = Depends(admin)) -> SkipOut:
    """An idempotent upsert of one shared row; unversioned, so (like the other unversioned rows) it has no If-Match."""
    t = _tk(ticker)
    rdb.add_pipeline_skip(t, sorted(set(body.phases)), body.reason)
    _audit(ctx, "admin_set_pipeline_skip", ticker=t, phases=sorted(set(body.phases)))
    return SkipOut(ticker=t, phases=sorted(set(body.phases)), reason=body.reason)


@router.delete("/pipeline-skip/{ticker}", response_model=Removed)
def skip_remove(ticker: str, ctx: RequestContext = Depends(admin)) -> Removed:
    t = _tk(ticker)
    had = t in rdb.list_pipeline_skip()
    rdb.remove_pipeline_skip(t)
    _audit(ctx, "admin_remove_pipeline_skip", ticker=t)
    return Removed(removed=int(had))


# ── Database viewer: fixed named read-only queries ───────────────────────────
def _range(f: date, t: date) -> tuple[str, str]:
    return f.isoformat(), t.isoformat()


QUERIES: dict[str, tuple[str, list[str], object]] = {
    "fundamentals": ("Fundamentals", ["date_from", "date_to"], lambda a: dbv.fundamentals_rows(*a["range"])),
    "news": ("News", ["date_from", "date_to"], lambda a: dbv.news_rows(*a["range"])),
    "research": ("Research", ["date_from", "date_to"], lambda a: dbv.research_rows(*a["range"])),
    "predictions": ("Predictions (shared)", ["date_from", "date_to"], lambda a: dbv.prediction_rows(*a["range"])),
    "evaluated_predictions": ("Evaluated predictions (shared)", ["date_from", "date_to", "tier"],
                              lambda a: dbv.evaluated_prediction_rows(*a["range"], a["tier"])),
    "trigger_events": ("Trigger events", [], lambda a: dbv.trigger_events(500) or []),
    "trigger_breakdown_7d": ("Trigger breakdown (7 days)", [], lambda a: dbv.trigger_breakdown_7d()),
}
# NOT exposed: raw holdings rows. They are every owner's positions; the viewer shows their COUNT only (see /admin/database/counts).


def _cell(v):
    if isinstance(v, (bool, int, float)) or v is None:
        return v
    if isinstance(v, bytes):
        return "<binary>"
    return str(v)[:2000]


def _table(rows: list[dict], request: Request, limit: int, cursor: str | None, fp: str) -> TableOut:
    cols = list(rows[0].keys())[:60] if rows else []
    items = [[_cell(r.get(c)) for c in cols] for r in rows]
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fp)
    return TableOut(columns=cols, rows=page, next_cursor=nxt, total=total)


@router.get("/database/queries", response_model=list[QueryOut])
def db_queries() -> list[QueryOut]:
    return [QueryOut(name=n, title=t, takes=tk) for n, (t, tk, _) in QUERIES.items()]


@router.get("/database/counts", response_model=DbCounts)
def db_counts(date_from: date, date_to: date) -> DbCounts:
    f, t = _range(date_from, date_to)
    return DbCounts(date_from=f, date_to=t, counts={v: dbv.count_rows(v, f, t) for v in dbv._COUNT_SPECS})


@router.get("/database/queries/{name}", response_model=TableOut)
def db_query(name: str, request: Request, date_from: date | None = None, date_to: date | None = None,
             tier: Literal["All models", "Higher reasoning", "Lower reasoning"] = "All models",
             limit: int = limit_query(), cursor: str | None = cursor_query()) -> TableOut:
    q = QUERIES.get(name)
    if q is None:
        raise NotFoundProblem("Not found.")
    today = date.today()
    f, t = _range(date_from or today, date_to or today)
    if f > t:
        from api.errors import BadRequest
        raise BadRequest("date_from is after date_to.")
    rows = q[2]({"range": (f, t), "tier": tier}) if dbv.db_exists() else []
    return _table(rows, request, limit, cursor, fingerprint("db", name, f, t, tier))


# ── Validation QA (shared book only; the heavy per-tab analytics are ported with the page in Phase 9) ───────────
@router.get("/validation-qa/models", response_model=list[ModelCount])
def qa_models() -> list[ModelCount]:
    return [ModelCount(model_name=str(m)[:120]) for m in vv._get_model_names()][:200]


@router.get("/validation-qa/metrics", response_model=TableOut)
def qa_metrics(request: Request, segment: Literal["All", "Portfolio", "Watchlist", "New Opportunities"] = "All",
               limit: int = limit_query(), cursor: str | None = cursor_query()) -> TableOut:
    df = vv._load_rolling_metrics_series(segment)
    rows = [] if df.empty else [{k: (None if v != v else (v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else v)) for k, v in r.items()}
                                for r in df.to_dict("records")]
    return _table(rows, request, limit, cursor, fingerprint("qa-metrics", segment))


@router.get("/validation-qa/outcomes", response_model=OutcomesResponse)
def qa_outcomes(lookback_days: int | None = Query(None, ge=1, le=3650)) -> OutcomesResponse:
    df = vv._load_evaluated_predictions_df(lookback_days, None, "All")
    return OutcomesResponse(segment="All", lookback_days=lookback_days, evaluated=int(len(df)),
                            outcomes=[OutcomeRow(**o) for o in vv._outcome_breakdown(df)],
                            returns_by_recommendation=[ReturnRow(**r) for r in vv._returns_by_recommendation(df)])
