"""Response models for accounts, holdings, cash, wealth and the watchlist. No raw account number ever appears here: only `account_masked`
(masked exactly as portfolio_view.masked_account_number does) and an opaque numeric account id that only resolves for its owner."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel

Str = Field(max_length=200)


class AccountOut(ApiModel):
    id: int
    broker: str = Field(max_length=80)
    display_name: str | None = Field(None, max_length=200)
    account_masked: str = Field(max_length=40)
    account_type: str | None = Field(None, max_length=40)
    status: str = Field(max_length=20)
    holdings_source: str | None = Field(None, max_length=20)
    is_paper: bool = False
    plan_name: str | None = Field(None, max_length=200)
    provider: str | None = Field(None, max_length=200)
    vested_balance: float | None = None
    loan_balance: float | None = None
    statement_period_end: str | None = Field(None, max_length=20)
    lot_method: str | None = Field(None, max_length=20)
    ledger_start_date: str | None = Field(None, max_length=20)
    version: int
    created_at: str | None = Field(None, max_length=40)
    updated_at: str | None = Field(None, max_length=40)


class AccountDetail(AccountOut):
    position_count: int
    valued_positions: int
    unvalued_positions: int
    securities_value: float
    cost_basis: float
    cash_amount: float | None = None


class CashOut(ApiModel):
    account_id: int
    amount: float | None = None
    as_of_date: str | None = Field(None, max_length=20)
    detail: str | None = Field(None, max_length=500)


class HoldingOut(ApiModel):
    id: int                                  # position id (owner-scoped; a foreign id is a 404)
    ticker: str = Field(max_length=20)
    description: str | None = Field(None, max_length=300)
    shares: float | None = None
    avg_cost: float | None = None
    cost_basis_total: float | None = None
    current_price: float | None = None
    current_value: float | None = None
    gain: float | None = None
    gain_pct: float | None = None
    account_id: int
    account_name: str | None = Field(None, max_length=200)
    account_masked: str = Field(max_length=40)
    broker: str | None = Field(None, max_length=80)
    sector: str | None = Field(None, max_length=80)
    instrument_type: str | None = Field(None, max_length=40)
    asset_class: str | None = Field(None, max_length=40)
    price_as_of: str | None = Field(None, max_length=20)
    version: int


class DateRange(ApiModel):
    oldest: str | None = Field(None, max_length=40)
    newest: str | None = Field(None, max_length=40)


class Freshness(ApiModel):
    statement_date: DateRange
    imported_at: DateRange
    price_as_of: DateRange
    price_missing: int


class BrokerBucket(ApiModel):
    count: int
    value: float
    unvalued: int


class HoldingsSummary(ApiModel):
    total_value: float
    securities_value: float
    holding_count: int
    valued_count: int
    unvalued_count: int
    unvalued_tickers: list[str]
    cost_basis: float
    cost_known_count: int
    unrealized: float | None = None
    unrealized_pct: float | None = None
    cash_balance: float
    cash_accounts: int
    cash_included: bool
    brokers: list[str]
    by_broker: dict[str, BrokerBucket]
    last_synced_at: str | None = Field(None, max_length=40)
    freshness: Freshness


class AllocationRow(ApiModel):
    sector: str = Field(max_length=80)
    value: float
    pct: float
    tickers: list[str]


class Allocation(ApiModel):
    total: float
    unvalued: int
    rows: list[AllocationRow]


class HoldingsResponse(ApiModel):
    scope: str = Field(max_length=20)         # "all" or the numeric account id
    summary: HoldingsSummary
    allocation: Allocation
    items: list[HoldingOut]
    next_cursor: str | None = None
    total: int


class GoalOut(ApiModel):
    id: int
    goal_type: str = Field(max_length=40)
    name: str = Field(max_length=200)
    target_amount: float | None = None
    target_date: str | None = Field(None, max_length=20)
    status: str = Field(max_length=20)


class ActivityOut(ApiModel):
    txn_id: int
    date: str = Field(max_length=20)
    type: str = Field(max_length=30)
    type_label: str = Field(max_length=60)
    ticker: str | None = Field(None, max_length=20)
    quantity: float | None = None
    price: float | None = None
    amount: float | None = None
    account_name: str = Field(max_length=200)


class WealthAccount(ApiModel):
    id: int
    broker: str = Field(max_length=80)
    display_name: str | None = Field(None, max_length=200)
    account_masked: str = Field(max_length=40)
    account_type: str | None = Field(None, max_length=40)
    status: str = Field(max_length=20)
    holdings_source: str | None = Field(None, max_length=20)
    securities_value: float
    valued_positions: int
    position_count: int
    unvalued_positions: int
    cost_basis: float
    cash_amount: float | None = None


class WealthResponse(ApiModel):
    accounts: list[WealthAccount]
    account_count: int
    securities_value: float
    cash_on_file: float
    cash_account_count: int
    tracked_assets: float
    unrealized_gain: float | None = None
    unrealized_gain_pct: float | None = None
    position_count: int
    valued_positions: int
    unvalued_positions: int
    goals: list[GoalOut]
    active_goal_count: int
    activity: list[ActivityOut]


class WatchlistItem(ApiModel):
    ticker: str = Field(max_length=20)
    company_name: str | None = Field(None, max_length=200)
    has_fundamentals: bool
    has_research: bool
    has_prediction: bool


class WatchlistResponse(ApiModel):
    items: list[WatchlistItem]
    next_cursor: str | None = None
    total: int
    cap: int
