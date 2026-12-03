"""Account, position and cash writes. The owner is always the session's. Versioned records require If-Match (428 / 412), cross-owner
ids are 404, and every mutation goes through account_service, which writes the audit row (with this request's id)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from api.errors import NotFoundProblem
from api.etag import if_match_version, set_etag
from api.routers.portfolio import _account_fields, _holding_out, _own_account, _own_holdings
from api.schemas.portfolio import AccountOut, CashOut, HoldingOut
from api.schemas.portfolio_writes import AccountCreate, AccountPatch, CashSet, Deleted, PositionCreate, PositionPatch, PriceSet
from api.security.deps import make_ctx_dep
from portfolio_agent.services import account_service as svc
from portfolio_agent.services.context import RequestContext

ctx_dep = make_ctx_dep("api:portfolio-write")
router = APIRouter(tags=["portfolio-writes"], dependencies=[Depends(ctx_dep)])   # authenticate BEFORE any header/body validation


def _account_out(ctx: RequestContext, account_id: int, response: Response) -> AccountOut:
    a = _own_account(ctx, account_id)
    set_etag(response, a["version"])
    return AccountOut(**_account_fields(a))


def _own_position(ctx: RequestContext, position_id: int) -> dict:
    for h in _own_holdings(ctx):
        if h["id"] == position_id:
            return h
    raise NotFoundProblem("Not found.")


def _position_out(ctx: RequestContext, position_id: int, response: Response) -> HoldingOut:
    h = _own_position(ctx, position_id)
    set_etag(response, h["version"])
    return _holding_out(h)


# ── accounts ─────────────────────────────────────────────────────────────────
@router.post("/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(body: AccountCreate, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> AccountOut:
    a = svc.create_account(ctx, broker=body.broker, display_name=body.display_name, account_number=body.account_number,
                           account_type=body.account_type)
    response.headers["Location"] = f"/api/v1/accounts/{a['account_id']}"
    return _account_out(ctx, a["account_id"], response)


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def patch_account(account_id: int, body: AccountPatch, response: Response, version: int = Depends(if_match_version),
                  ctx: RequestContext = Depends(ctx_dep)) -> AccountOut:
    _own_account(ctx, account_id)                       # 404 before anything else for a foreign / missing id
    sent = body.model_fields_set
    if not sent:
        raise_empty()
    ev = version
    if "display_name" in sent and body.display_name is not None:
        ev = svc.rename_account(ctx, account_id, body.display_name, expected_version=ev)["version"]
    if "account_type" in sent and body.account_type is not None:
        ev = svc.set_account_type(ctx, account_id, body.account_type, expected_version=ev)["version"]
    retirement = {k: (getattr(body, k).isoformat() if k == "statement_period_end" and getattr(body, k) else getattr(body, k))
                  for k in ("plan_name", "provider", "vested_balance", "loan_balance", "statement_period_end") if k in sent}
    if retirement:
        svc.set_retirement_details(ctx, account_id, expected_version=ev, **retirement)
    return _account_out(ctx, account_id, response)


def raise_empty():
    from api.errors import BadRequest
    raise BadRequest("Nothing to change.")


@router.post("/accounts/{account_id}/archive", response_model=AccountOut)
def archive(account_id: int, response: Response, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)):
    _own_account(ctx, account_id)
    svc.archive_account(ctx, account_id, expected_version=version)
    return _account_out(ctx, account_id, response)


@router.post("/accounts/{account_id}/restore", response_model=AccountOut)
def restore(account_id: int, response: Response, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)):
    _own_account(ctx, account_id)
    svc.restore_account(ctx, account_id, expected_version=version)
    return _account_out(ctx, account_id, response)


@router.delete("/accounts/{account_id}", response_model=Deleted)
def delete_account(account_id: int, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)) -> Deleted:
    _own_account(ctx, account_id)
    out = svc.delete_account_permanently(ctx, account_id, expected_version=version)
    return Deleted(positions_removed=int(out.get("positions") or 0))


# ── cash ─────────────────────────────────────────────────────────────────────
@router.post("/accounts/{account_id}/cash", response_model=CashOut)
def set_cash(account_id: int, body: CashSet, ctx: RequestContext = Depends(ctx_dep)) -> CashOut:
    """A dated balance statement (an upsert, so it carries no version); null forgets the cash line."""
    _own_account(ctx, account_id)
    svc.record_account_cash(ctx, account_id, body.amount, as_of_date=body.as_of_date.isoformat(), detail=body.detail)
    cash = next((c for c in svc.get_cash_balances_for(ctx) if c["account_id"] == account_id), None)
    return CashOut(account_id=account_id) if cash is None else CashOut(
        account_id=account_id, amount=cash["amount"], as_of_date=cash.get("as_of_date"), detail=cash.get("detail"))


# ── positions ────────────────────────────────────────────────────────────────
@router.post("/accounts/{account_id}/positions", response_model=HoldingOut, status_code=status.HTTP_201_CREATED)
def add_position(account_id: int, body: PositionCreate, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> HoldingOut:
    _own_account(ctx, account_id)
    pos = {"ticker": body.ticker.upper(), "shares": body.shares, "avg_cost": body.avg_cost, "cost_basis_total": body.cost_basis_total,
           "description": body.description}
    if body.avg_cost is not None and body.cost_basis_total is None:
        pos["cost_basis_total"] = round(body.shares * body.avg_cost, 2)
    out = svc.add_position(ctx, account_id, pos, as_of_date=body.as_of_date.isoformat() if body.as_of_date else None)
    pid = out.get("position_id") or out.get("id")
    response.headers["Location"] = f"/api/v1/positions/{pid}"
    return _position_out(ctx, pid, response)


@router.get("/positions/{position_id}", response_model=HoldingOut)
def get_position(position_id: int, response: Response, ctx: RequestContext = Depends(ctx_dep)) -> HoldingOut:
    return _position_out(ctx, position_id, response)


@router.patch("/positions/{position_id}", response_model=HoldingOut)
def patch_position(position_id: int, body: PositionPatch, response: Response, version: int = Depends(if_match_version),
                   ctx: RequestContext = Depends(ctx_dep)) -> HoldingOut:
    cur = _own_position(ctx, position_id)
    sent = body.model_fields_set
    shares = body.shares if "shares" in sent else cur.get("shares")
    avg = body.avg_cost if "avg_cost" in sent else cur.get("avg_cost")
    total = body.cost_basis_total if "cost_basis_total" in sent else (None if "avg_cost" in sent or "shares" in sent else cur.get("cost_basis_total"))
    svc.set_position(ctx, position_id, expected_version=version, shares=shares, avg_cost=avg, cost_basis_total=total)
    return _position_out(ctx, position_id, response)


@router.patch("/positions/{position_id}/price", response_model=HoldingOut)
def set_price(position_id: int, body: PriceSet, response: Response, version: int = Depends(if_match_version),
              ctx: RequestContext = Depends(ctx_dep)) -> HoldingOut:
    _own_position(ctx, position_id)
    svc.set_position_price(ctx, position_id, body.price, as_of_date=body.as_of_date.isoformat() if body.as_of_date else None,
                           expected_version=version)
    return _position_out(ctx, position_id, response)


@router.delete("/positions/{position_id}", response_model=Deleted)
def delete_position(position_id: int, version: int = Depends(if_match_version), ctx: RequestContext = Depends(ctx_dep)) -> Deleted:
    _own_position(ctx, position_id)
    svc.remove_position(ctx, position_id, expected_version=version)
    return Deleted()
