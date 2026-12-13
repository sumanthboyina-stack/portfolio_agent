"""Response models for the Opportunity Engine ranking and the screener signals."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class OpportunityOut(ApiModel):
    rank: int
    ticker: str = Field(max_length=20)
    call: str | None = Field(None, max_length=20)
    opportunity_score: float | None = None
    recommendation: str | None = Field(None, max_length=20)
    composite_score: float | None = None
    already_held: bool = False
    weight_pct: float | None = None
    compliance_status: str = Field(max_length=30)
    actionable: bool = False
    note: str | None = Field(None, max_length=300)
    why: str | None = Field(None, max_length=1500)     # model-written text: plain text, escaped by the client


class WithheldOut(ApiModel):
    ticker: str = Field(max_length=20)
    status: str = Field(max_length=30)
    reason: str | None = Field(None, max_length=300)


class OpportunitiesResponse(ApiModel):
    as_of: str | None = Field(None, max_length=20)
    latest: str | None = Field(None, max_length=20)                      # newest batch date that exists (so the client knows if as_of is older)
    available_dates: list[str] = Field(default_factory=list, max_length=120)   # batch dates, newest first (date picker bounds / prev-next)
    items: list[OpportunityOut] = Field(max_length=15)
    withheld: list[WithheldOut] = Field(default_factory=list, max_length=15)


class SignalOut(ApiModel):
    ticker: str = Field(max_length=20)
    tier: str | None = Field(None, max_length=30)
    score: float | None = None
    signals: list[str] = Field(default_factory=list, max_length=30)
    on_my_watchlist: bool = False


class ScreenerResponse(ApiModel):
    signal_date: str | None = Field(None, max_length=20)
    has_universe: bool = False
    items: list[SignalOut]
    next_cursor: str | None = None
    total: int
