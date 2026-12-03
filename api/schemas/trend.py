"""Response model for the portfolio value / return time series."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class TrendResponse(ApiModel):
    scope: str = Field(max_length=20)
    period: str = Field(max_length=4)
    security_type: str = Field(max_length=10)
    has_history: bool
    dates: list[str] = Field(max_length=5000)
    value: list[float] = Field(max_length=5000)
    cost: list[float] = Field(max_length=5000)
    gain_abs: list[float] = Field(max_length=5000)
    gain_pct: list[float] = Field(max_length=5000)
    recorded_change_pct: list[float] = Field(max_length=5000)
    investment_return_pct: list[float | None] = Field(max_length=5000)
    estimated_dates: list[str] = Field(max_length=5000)
    return_method: str = Field(max_length=600)
    return_intervals: int
    return_start_date: str | None = Field(None, max_length=12)
    return_end_date: str | None = Field(None, max_length=12)
    ledger_cash: float
    ledger_cash_coverage: int
    ledger_fees: float
    window_start: str | None = Field(None, max_length=12)
    window_end: str | None = Field(None, max_length=12)
