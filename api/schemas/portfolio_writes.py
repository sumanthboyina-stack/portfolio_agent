"""Request bodies for account / position / cash writes. Every field is bounded; unknown fields are rejected (extra=forbid)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from api.schemas.base import ApiModel
from portfolio_agent.domain import ACCOUNT_TYPES

AccountType = Literal[tuple(ACCOUNT_TYPES)]  # type: ignore[valid-type]
Money = Field(None, ge=0, le=1e12, allow_inf_nan=False)


class AccountCreate(ApiModel):
    broker: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9 ._&'\-]+$")
    display_name: str | None = Field(None, min_length=1, max_length=120)
    account_number: str | None = Field(None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9 \-_.]+$")
    account_type: AccountType | None = None

    @model_validator(mode="after")
    def _needs_identity(self):
        if not (self.account_number or self.display_name):
            raise ValueError("an account needs an account number or a name")
        return self


class AccountPatch(ApiModel):
    """Only the fields sent change. A retirement field sent as null clears it."""
    display_name: str | None = Field(None, min_length=1, max_length=120)
    account_type: AccountType | None = None
    plan_name: str | None = Field(None, max_length=200)
    provider: str | None = Field(None, max_length=200)
    vested_balance: float | None = Money
    loan_balance: float | None = Money
    statement_period_end: date | None = None


class PositionCreate(ApiModel):
    ticker: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
    shares: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    avg_cost: float | None = Money
    cost_basis_total: float | None = Money
    description: str | None = Field(None, max_length=200)
    as_of_date: date | None = None


class PositionPatch(ApiModel):
    shares: float | None = Field(None, gt=0, le=1e12, allow_inf_nan=False)
    avg_cost: float | None = Money
    cost_basis_total: float | None = Money

    @model_validator(mode="after")
    def _something(self):
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        return self


class PriceSet(ApiModel):
    price: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    as_of_date: date | None = None


class CashSet(ApiModel):
    """amount=null forgets the cash line."""
    amount: float | None = Field(..., ge=-1e12, le=1e12, allow_inf_nan=False)
    as_of_date: date
    detail: str | None = Field(None, max_length=200)


class Deleted(ApiModel):
    deleted: bool = True
    positions_removed: int = 0
