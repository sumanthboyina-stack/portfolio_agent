"""Ledger entry request bodies and transaction / lot response models. The ledger is append-only: entries are created, never edited; a mistake is
corrected by a VOID row that points at it."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from api.schemas.base import ApiModel

Tick = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
Pos = Field(gt=0, le=1e12, allow_inf_nan=False)
Memo = Field(None, max_length=200)
ExtId = Field(None, max_length=80)


class TradeIn(ApiModel):
    ticker: str = Tick
    side: Literal["BUY", "SELL"]
    quantity: float = Pos
    price: float = Field(ge=0, le=1e9, allow_inf_nan=False)
    trade_date: date
    fees: float = Field(0.0, ge=0, le=1e9, allow_inf_nan=False)
    lot_method: Literal["FIFO", "LIFO", "HIFO", "SPECIFIC"] | None = None
    lot_selection: list[dict[str, float]] | None = Field(None, max_length=200)
    external_id: str | None = ExtId
    memo: str | None = Memo

    @model_validator(mode="after")
    def _lots(self):
        if self.lot_selection is not None:
            for s in self.lot_selection:
                if set(s) != {"lot", "quantity"}:
                    raise ValueError("each lot selection is {lot, quantity}")
        return self


class CashIn(ApiModel):
    direction: Literal["DEPOSIT", "WITHDRAWAL"]
    amount: float = Pos
    trade_date: date
    contribution_source: str | None = Field(None, max_length=40)
    external_id: str | None = ExtId
    memo: str | None = Memo


class IncomeIn(ApiModel):
    kind: Literal["DIVIDEND", "INTEREST"]
    amount: float = Pos
    trade_date: date
    ticker: str | None = Field(None, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
    external_id: str | None = ExtId
    memo: str | None = Memo


class FeeIn(ApiModel):
    amount: float = Pos
    trade_date: date
    ticker: str | None = Field(None, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
    external_id: str | None = ExtId
    memo: str | None = Memo


class VoidIn(ApiModel):
    reason: str = Field(min_length=1, max_length=300)


class LotMethodIn(ApiModel):
    """null returns to the portfolio-wide default."""
    method: Literal["FIFO", "LIFO", "HIFO"] | None


class TxnOut(ApiModel):
    txn_id: int
    account_id: int
    type: str = Field(max_length=20)
    trade_date: str = Field(max_length=12)
    ticker: str | None = Field(None, max_length=20)
    quantity: float | None = None
    price: float | None = None
    fees: float | None = None
    amount: float | None = None
    lot_method: str | None = Field(None, max_length=12)
    contribution_source: str | None = Field(None, max_length=40)
    memo: str | None = Field(None, max_length=200)
    clearance_status: str | None = Field(None, max_length=20)
    voids_txn_id: int | None = None
    voided_by: int | None = None


class Realized(ApiModel):
    open_transaction_id: int
    quantity: float
    proceeds: float
    cost_basis: float | None = None
    realized_gain: float | None = None
    holding_period: str | None = Field(None, max_length=20)


class EntryResult(ApiModel):
    txn: TxnOut
    duplicate: bool = False
    realized: list[Realized] = Field(default_factory=list, max_length=500)


class LotOut(ApiModel):
    open_transaction_id: int
    ticker: str | None = Field(None, max_length=20)
    open_date: str | None = Field(None, max_length=12)
    original_quantity: float | None = None
    remaining_quantity: float | None = None
    unit_cost: float | None = None
    basis_remaining: float | None = None
    status: str = Field(max_length=10)
    basis_unknown: bool = False
