"""The deterministic panel beside a chat prediction card: clearance, portfolio fit and the caller's own position (never model text)."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class PermissionOut(ApiModel):
    decision: str = Field(max_length=30)
    memo: str = Field(max_length=1000)


class FitOut(ApiModel):
    current_weight_pct: float | None = None
    sector_concentration_pct: float | None = None
    as_of: str | None = Field(None, max_length=40)


class LimitOut(ApiModel):
    name: str = Field(max_length=40)
    limit_pct: float | None = None
    actual_pct: float | None = None
    status: str = Field(max_length=10)


class PositionOut(ApiModel):
    summary: str = Field(max_length=1000)
    forecast_direction: str = Field(max_length=20)
    shares: float | None = None
    weight_pct: float | None = None
    cost_basis_total: float | None = None
    unrealized_gain_pct: float | None = None
    limits: list[LimitOut] = Field(max_length=5)


class TickerContextOut(ApiModel):
    ticker: str = Field(max_length=20)
    permission: PermissionOut | None = None
    permission_error: bool = False
    fit: FitOut | None = None
    position: PositionOut | None = None
