"""Response models for the Opportunity Engine ranking and the screener signals."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel


class PanelScore(ApiModel):
    key: str = Field(max_length=20)
    label: str = Field(max_length=30)
    stance: str | None = Field(None, max_length=20)     # BULLISH / NEUTRAL / BEARISH
    score: float | None = None                          # 0-10
    text: str = Field(max_length=400)                   # model-written: plain text, escaped by the client


class ValuationOut(ApiModel):
    label: str = Field(max_length=20)                   # UNDERVALUED / FAIRLY_VALUED / OVERVALUED
    margin_of_safety_pct: float | None = None
    intrinsic_value: float | None = None
    current_price: float | None = None
    as_of: str | None = Field(None, max_length=20)


class AnalystOut(ApiModel):
    consensus: str | None = Field(None, max_length=40)
    num_analysts: int | None = None
    price_target_avg: float | None = None
    upside_to_mean_pct: float | None = None


class FlagOut(ApiModel):
    source: Literal["technical", "risk"]
    flag: bool = False
    score: float | None = None
    summary: str | None = Field(None, max_length=300)
    trend: str | None = Field(None, max_length=20)
    momentum: str | None = Field(None, max_length=20)
    as_of: str | None = Field(None, max_length=20)


class OpportunityOut(ApiModel):
    rank: int
    ticker: str = Field(max_length=20)
    company_name: str | None = Field(None, max_length=200)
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
    # How this pick relates to earlier batches (None when there is no earlier batch to compare with).
    trend: Literal["new", "continuing", "returning"] | None = None   # new: not flagged in the last 30 batches; returning: flagged before, but not in the previous batch
    streak: int = 0                                                  # consecutive batches (ending at this one) in which it qualified as BUY/WATCH
    last_seen: str | None = Field(None, max_length=20)               # returning: the most recent earlier batch where it qualified
    prev_rank: int | None = None                                     # rank in the previous batch's list (as this viewer would have seen it)
    rank_change: int | None = None                                   # prev_rank - rank: positive = moved up
    # What the pick rests on (stored data only).
    panel: list[PanelScore] = Field(default_factory=list, max_length=5)
    valuation: ValuationOut | None = None
    analyst: AnalystOut | None = None
    flags: list[FlagOut] = Field(default_factory=list, max_length=2)
    data_gaps: list[str] = Field(default_factory=list, max_length=4)  # kinds of stored data it was judged without: fundamentals, research, valuation, news
    limited_data: bool = False


class WithheldOut(ApiModel):
    ticker: str = Field(max_length=20)
    status: str = Field(max_length=30)
    reason: str | None = Field(None, max_length=300)


class DroppedOut(ApiModel):
    """In the previous batch's list, not in this one."""
    ticker: str = Field(max_length=20)
    prev_rank: int
    now: Literal["no_longer_qualifies", "ranked_lower", "not_scored"]   # no_longer_qualifies: call is no longer BUY/WATCH; ranked_lower: still qualifies, outside the list; not_scored: absent from this batch
    recommendation: str | None = Field(None, max_length=20)             # this batch's recommendation for it, when it has one


class OpportunitiesResponse(ApiModel):
    as_of: str | None = Field(None, max_length=20)
    latest: str | None = Field(None, max_length=20)                      # newest batch date that exists (so the client knows if as_of is older)
    available_dates: list[str] = Field(default_factory=list, max_length=120)   # batch dates, newest first (date picker bounds / prev-next)
    items: list[OpportunityOut] = Field(max_length=15)
    withheld: list[WithheldOut] = Field(default_factory=list, max_length=15)
    previous: str | None = Field(None, max_length=20)                    # the batch this one is compared with (the one before it)
    dropped: list[DroppedOut] = Field(default_factory=list, max_length=15)


class SignalOut(ApiModel):
    ticker: str = Field(max_length=20)
    company_name: str | None = Field(None, max_length=200)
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
