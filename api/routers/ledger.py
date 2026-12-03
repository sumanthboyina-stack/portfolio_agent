"""Ledger entries (append-only) and reads. Entries are created with POST (a transaction is never edited); a mistake is corrected with a void.
The standing lot method is a field of the account, so it is a PATCH with If-Match."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from api.errors import NotFoundProblem
from api.etag import if_match_version, set_etag
from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.routers.portfolio import _account_fields, _own_account
from api.schemas.ledger import CashIn, EntryResult, FeeIn, IncomeIn, LotMethodIn, LotOut, Realized, TradeIn, TxnOut, VoidIn
from api.schemas.portfolio import AccountOut
from api.security.deps import make_ctx_dep
from portfolio_agent.services import ledger_service as led
from portfolio_agent.services.context import RequestContext

ctx_dep = make_ctx_dep("api:ledger")
router = APIRouter(tags=["ledger"], dependencies=[Depends(ctx_dep)])


def _txn(t: dict) -> TxnOut:
    return TxnOut(txn_id=t["txn_id"], account_id=t["account_id"], type=t["txn_type"], trade_date=t["trade_date"], ticker=t.get("ticker"),
                  quantity=t.get("quantity"), price=t.get("price"), fees=t.get("fees"), amount=t.get("amount"), lot_method=t.get("lot_method"),
                  contribution_source=t.get("contribution_source"), memo=(t.get("memo") or None), clearance_status=t.get("clearance_status"),
                  voids_txn_id=t.get("voids_txn_id"), voided_by=t.get("voided_by"))


def _entry(r: dict) -> EntryResult:
    return EntryResult(txn=_txn(r["txn"]), duplicate=bool(r.get("duplicate")),
                       realized=[Realized(**{k: x.get(k) for k in Realized.model_fields}) for x in r.get("realized", [])][:500])


def _d(v):
    return v.isoformat()


@router.post("/accounts/{account_id}/ledger/trades", response_model=EntryResult, status_code=status.HTTP_201_CREATED)
def trade(account_id: int, body: TradeIn, ctx: RequestContext = Depends(ctx_dep)) -> EntryResult:
    _own_account(ctx, account_id)
    sel = [{"lot": int(s["lot"]), "quantity": s["quantity"]} for s in body.lot_selection] if body.lot_selection else None
    return _entry(led.record_trade(ctx, account_id, body.ticker.upper(), body.side, body.quantity, body.price, _d(body.trade_date), fees=body.fees,
                                   lot_method=body.lot_method, lot_selection=sel, external_id=body.external_id, memo=body.memo))


@router.post("/accounts/{account_id}/ledger/cash", response_model=EntryResult, status_code=status.HTTP_201_CREATED)
def cash(account_id: int, body: CashIn, ctx: RequestContext = Depends(ctx_dep)) -> EntryResult:
    _own_account(ctx, account_id)
    return _entry(led.record_cash_transfer(ctx, account_id, body.direction, body.amount, _d(body.trade_date),
                                           contribution_source=body.contribution_source, external_id=body.external_id, memo=body.memo))


@router.post("/accounts/{account_id}/ledger/income", response_model=EntryResult, status_code=status.HTTP_201_CREATED)
def income(account_id: int, body: IncomeIn, ctx: RequestContext = Depends(ctx_dep)) -> EntryResult:
    _own_account(ctx, account_id)
    return _entry(led.record_income(ctx, account_id, body.kind, body.amount, _d(body.trade_date), ticker=body.ticker and body.ticker.upper(),
                                    external_id=body.external_id, memo=body.memo))


@router.post("/accounts/{account_id}/ledger/fees", response_model=EntryResult, status_code=status.HTTP_201_CREATED)
def fee(account_id: int, body: FeeIn, ctx: RequestContext = Depends(ctx_dep)) -> EntryResult:
    _own_account(ctx, account_id)
    return _entry(led.record_fee(ctx, account_id, body.amount, _d(body.trade_date), ticker=body.ticker and body.ticker.upper(),
                                 external_id=body.external_id, memo=body.memo))


@router.post("/ledger/transactions/{txn_id}/void", response_model=EntryResult)
def void(txn_id: int, body: VoidIn, ctx: RequestContext = Depends(ctx_dep)) -> EntryResult:
    out = led.void_transaction(ctx, txn_id, reason=body.reason)           # another owner's txn id raises NotAuthorized -> 404
    return _entry(out if "txn" in out else {"txn": out})


@router.patch("/accounts/{account_id}/lot-method", response_model=AccountOut)
def lot_method(account_id: int, body: LotMethodIn, response: Response, version: int = Depends(if_match_version),
               ctx: RequestContext = Depends(ctx_dep)) -> AccountOut:
    _own_account(ctx, account_id)
    led.set_account_lot_method(ctx, account_id, body.method, expected_version=version)
    a = _own_account(ctx, account_id)
    set_etag(response, a["version"])
    return AccountOut(**_account_fields(a))


@router.get("/accounts/{account_id}/ledger/transactions", response_model=Page[TxnOut])
def transactions(account_id: int, request: Request, include_voided: bool = True, limit: int = limit_query(),
                 cursor: str | None = cursor_query(), ctx: RequestContext = Depends(ctx_dep)):
    _own_account(ctx, account_id)
    rows = led.list_transactions(ctx, account_id, include_voided=include_voided)
    rows = sorted(rows, key=lambda t: (t["trade_date"], t["txn_id"]), reverse=True)
    page, nxt, total = paginate([_txn(t) for t in rows], limit=limit, cursor=cursor, secret=request.app.state.csrf_secret,
                                fp=fingerprint("txns", account_id, include_voided))
    return Page[TxnOut](items=page, next_cursor=nxt, total=total)


@router.get("/accounts/{account_id}/ledger/lots", response_model=Page[LotOut])
def lots(account_id: int, request: Request, open_only: bool = True, limit: int = limit_query(), cursor: str | None = cursor_query(),
         ctx: RequestContext = Depends(ctx_dep)):
    _own_account(ctx, account_id)
    items = [LotOut(**{k: l.get(k) for k in LotOut.model_fields if k != "basis_unknown"}, basis_unknown=bool(l.get("basis_unknown")))
             for l in led.get_lots(ctx, account_id, open_only=open_only)]
    page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fingerprint("lots", account_id, open_only))
    return Page[LotOut](items=page, next_cursor=nxt, total=total)
