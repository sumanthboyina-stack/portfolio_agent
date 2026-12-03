"""
Read endpoints: wealth overview, accounts, positions, cash, holdings and the watchlist.

Every one is owner-scoped through get_ctx (the owner is the session's, never a parameter). A resource that is missing or belongs to
another owner is a 404. Account numbers are never returned, only a masked form.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response

from api.errors import BadRequest
from api.etag import set_etag
from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.schemas.portfolio import (
    AccountDetail, AccountOut, ActivityOut, Allocation, AllocationRow, BrokerBucket, CashOut, DateRange, Freshness, GoalOut,
    HoldingOut, HoldingsResponse, HoldingsSummary, WatchlistItem, WatchlistResponse, WealthAccount, WealthResponse,
)
from api.security.deps import make_ctx_dep
from portfolio_agent import domain
from portfolio_agent.services import account_service as acct_svc
from portfolio_agent.services.account_service import NotFound
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import portfolio_view as pv
from portfolio_agent.services.views import wealth_view

router = APIRouter(tags=["portfolio"])
ctx_dep = make_ctx_dep("api:portfolio")
WATCHLIST_CAP = 70


# ── mapping helpers (dict -> response model; the only place raw service dicts are read) ──────────────────────────
def _account_fields(a: dict) -> dict:
    return dict(
        id=a["account_id"], broker=a["broker"], display_name=a.get("display_name"),
        account_masked=pv.masked_account_number(a.get("account_number")), account_type=a.get("account_type"),
        status=a["status"], holdings_source=a.get("holdings_source"), is_paper=bool(a.get("is_paper")),
        plan_name=a.get("plan_name"), provider=a.get("provider"), vested_balance=a.get("vested_balance"),
        loan_balance=a.get("loan_balance"), statement_period_end=a.get("statement_period_end"),
        lot_method=a.get("lot_method"), ledger_start_date=a.get("ledger_start_date"),
        version=a["version"], created_at=a.get("created_at"), updated_at=a.get("updated_at"),
    )


def _holding_out(h: dict) -> HoldingOut:
    cost, value = h.get("cost_basis_total"), h.get("current_value")
    gain = (value - cost) if (value is not None and cost is not None) else None
    return HoldingOut(
        id=h["id"], ticker=h["ticker"], description=h.get("description"), shares=h.get("shares"), avg_cost=h.get("avg_cost"),
        cost_basis_total=cost, current_price=h.get("current_price"), current_value=value,
        gain=round(gain, 2) if gain is not None else None,
        gain_pct=round(gain / cost * 100, 2) if (gain is not None and cost) else None,
        account_id=h["account_id"], account_name=h.get("account_name"),
        account_masked=pv.masked_account_number(h.get("account_number")), broker=h.get("broker"), sector=h.get("sector"),
        instrument_type=h.get("instrument_type"), asset_class=h.get("asset_class"), price_as_of=h.get("price_as_of"),
        version=h["version"],
    )


def _own_accounts(ctx: RequestContext, *, include_archived: bool = True) -> list[dict]:
    return acct_svc.list_accounts_for(ctx, include_archived=include_archived)


def _own_account(ctx: RequestContext, account_id: int) -> dict:
    for a in _own_accounts(ctx):
        if a["account_id"] == account_id:
            return a
    raise NotFound("account")  # missing and foreign look identical -> 404


def _own_holdings(ctx: RequestContext) -> list[dict]:
    return [h.to_dict() if hasattr(h, "to_dict") else dict(h) for h in acct_svc.list_holdings_for(ctx)]


# ── wealth ───────────────────────────────────────────────────────────────────
@router.get("/wealth", response_model=WealthResponse)
def wealth(ctx: RequestContext = Depends(ctx_dep)) -> WealthResponse:
    w = wealth_view.load_wealth_overview(ctx)
    return WealthResponse(
        accounts=[WealthAccount(
            id=a["account_id"], broker=a["broker"], display_name=a.get("display_name"),
            account_masked=pv.masked_account_number(a.get("account_number")), account_type=a.get("account_type"), status=a["status"],
            holdings_source=a.get("holdings_source"), securities_value=a["securities_value"], valued_positions=a["valued_positions"],
            position_count=a["position_count"], unvalued_positions=a["unvalued_positions"], cost_basis=a["cost_basis"],
            cash_amount=a["cash_amount"]) for a in w["accounts"]],
        account_count=w["account_count"], securities_value=w["securities_value"], cash_on_file=w["cash_on_file"],
        cash_account_count=w["cash_account_count"], tracked_assets=w["tracked_assets"], unrealized_gain=w["unrealized_gain"],
        unrealized_gain_pct=w["unrealized_gain_pct"], position_count=w["position_count"], valued_positions=w["valued_positions"],
        unvalued_positions=w["unvalued_positions"],
        goals=[GoalOut(id=g["goal_id"], goal_type=g["goal_type"], name=g["name"], target_amount=g.get("target_amount"),
                       target_date=g.get("target_date"), status=g["status"]) for g in w["goals"]],
        active_goal_count=w["active_goal_count"],
        activity=[ActivityOut(txn_id=t["txn_id"], date=t["date"], type=t["type"], type_label=t["type_label"], ticker=t.get("ticker"),
                              quantity=t.get("quantity"), price=t.get("price"), amount=t.get("amount"), account_name=t["account_name"])
                  for t in w["activity"]],
    )


# ── accounts ─────────────────────────────────────────────────────────────────
@router.get("/accounts", response_model=Page[AccountOut])
def list_accounts(request: Request, include_archived: bool = Query(False), limit: int = limit_query(), cursor: str | None = cursor_query(),
                  ctx: RequestContext = Depends(ctx_dep)):
    items = [AccountOut(**_account_fields(a)) for a in _own_accounts(ctx, include_archived=include_archived)]
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("accounts", include_archived))
    return Page[AccountOut](items=page, next_cursor=nxt, total=total)


@router.get("/accounts/{account_id}", response_model=AccountDetail)
def get_account(account_id: int, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> AccountDetail:
    a = _own_account(ctx, account_id)
    held = [h for h in _own_holdings(ctx) if h["account_id"] == account_id]
    valued = [h for h in held if h.get("current_value") is not None]
    costed = [h for h in valued if h.get("cost_basis_total") is not None]
    cash = next((c for c in acct_svc.get_cash_balances_for(ctx) if c["account_id"] == account_id), None)
    set_etag(response, a["version"])
    return AccountDetail(
        **_account_fields(a), position_count=len(held), valued_positions=len(valued), unvalued_positions=len(held) - len(valued),
        securities_value=round(sum(h["current_value"] for h in valued), 2), cost_basis=round(sum(h["cost_basis_total"] for h in costed), 2),
        cash_amount=cash["amount"] if cash else None)


@router.get("/accounts/{account_id}/positions", response_model=Page[HoldingOut])
def account_positions(account_id: int, request: Request, limit: int = limit_query(), cursor: str | None = cursor_query(),
                      ctx: RequestContext = Depends(ctx_dep)):
    _own_account(ctx, account_id)
    rows = sorted((h for h in _own_holdings(ctx) if h["account_id"] == account_id), key=lambda h: (h["ticker"], h["id"]))
    page, nxt, total = paginate([_holding_out(h) for h in rows], limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("positions", account_id))
    return Page[HoldingOut](items=page, next_cursor=nxt, total=total)


@router.get("/accounts/{account_id}/cash", response_model=CashOut)
def account_cash(account_id: int, ctx: RequestContext = Depends(ctx_dep)) -> CashOut:
    _own_account(ctx, account_id)
    cash = next((c for c in acct_svc.get_cash_balances_for(ctx) if c["account_id"] == account_id), None)
    if cash is None:
        return CashOut(account_id=account_id)
    return CashOut(account_id=account_id, amount=cash["amount"], as_of_date=cash.get("as_of_date"), detail=cash.get("detail"))


# ── holdings ─────────────────────────────────────────────────────────────────
@router.get("/holdings", response_model=HoldingsResponse)
def holdings(request: Request, scope: str = Query("all", max_length=20, pattern=r"^(all|[0-9]{1,12})$"),
             limit: int = limit_query(), cursor: str | None = cursor_query(), ctx: RequestContext = Depends(ctx_dep)):
    rows = _own_holdings(ctx)
    cash = acct_svc.get_cash_balances_for(ctx)
    if scope != "all":
        aid = int(scope)
        _own_account(ctx, aid)                       # 404 unless it is one of THIS owner's accounts
        rows = [h for h in rows if h["account_id"] == aid]
        cash = [c for c in cash if c["account_id"] == aid]
    s = domain.summarize_holdings(rows, cash)
    alloc = pv.sector_breakdown(rows)
    rows = sorted(rows, key=lambda h: (-(h.get("current_value") or 0.0), h["ticker"], h["id"]))
    page, nxt, total = paginate([_holding_out(h) for h in rows], limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("holdings", scope))
    fr = s["freshness"]
    return HoldingsResponse(
        scope=scope,
        summary=HoldingsSummary(
            total_value=s["total_value"], securities_value=s["securities_value"], holding_count=s["holding_count"],
            valued_count=s["valued_count"], unvalued_count=s["unvalued_count"], unvalued_tickers=s["unvalued_tickers"],
            cost_basis=s["cost_basis"], cost_known_count=s["cost_known_count"], unrealized=s["unrealized"],
            unrealized_pct=s["unrealized_pct"], cash_balance=s["cash_balance"], cash_accounts=s["cash_accounts"],
            cash_included=s["cash_included"], brokers=s["brokers"], last_synced_at=s.get("last_synced_at"),
            by_broker={k: BrokerBucket(**v) for k, v in s["by_broker"].items()},
            freshness=Freshness(statement_date=DateRange(**fr["statement_date"]), imported_at=DateRange(**fr["imported_at"]),
                                price_as_of=DateRange(**fr["price_as_of"]), price_missing=fr["price_missing"])),
        allocation=Allocation(total=alloc["total"], unvalued=alloc["unvalued"],
                              rows=[AllocationRow(sector=r["sector"], value=r["value"], pct=r["pct"], tickers=r["tickers"]) for r in alloc["rows"]]),
        items=page, next_cursor=nxt, total=total)


# ── watchlist (owner-scoped: each owner sees only their own tickers) ─────────
@router.get("/watchlist", response_model=WatchlistResponse)
def watchlist(request: Request, limit: int = limit_query(), cursor: str | None = cursor_query(), ctx: RequestContext = Depends(ctx_dep)):
    from portfolio_agent.tools import company_names
    from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for, watchlist_db_status

    tickers = load_watchlist_tickers_for(ctx)
    page_t, nxt, total = paginate(tickers, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fingerprint("watchlist"))
    status = watchlist_db_status(page_t)          # shared pipeline-output existence flags (not owner data)
    names = company_names.get_company_names(page_t)
    items = [WatchlistItem(ticker=t, company_name=names.get(t), has_fundamentals=bool(status.get(t, {}).get("fund")),
                           has_research=bool(status.get(t, {}).get("res")), has_prediction=bool(status.get(t, {}).get("pred")))
             for t in page_t]
    return WatchlistResponse(items=items, next_cursor=nxt, total=total, cap=WATCHLIST_CAP)
