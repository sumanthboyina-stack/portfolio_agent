"""Response/request models for the Profile + Opportunity Engine pages' extra reads and the custom-allocation / disclaimer writes."""

from __future__ import annotations

from pydantic import Field, model_validator

from api.schemas.base import ApiModel


class BandOut(ApiModel):
    asset_class: str = Field(max_length=30)
    target: float
    min: float
    max: float


class ProfileDefOut(ApiModel):
    key: str = Field(max_length=30)
    display_name: str = Field(max_length=60)
    description: str = Field(max_length=600)
    max_sector_pct: float
    max_issuer_pct: float
    max_position_pct: float
    max_candidate_pct_of_cash: float
    allocation: list[BandOut] = Field(max_length=10)


class QuizOptionOut(ApiModel):
    key: str = Field(max_length=40)
    label: str = Field(max_length=300)


class QuizQuestionOut(ApiModel):
    id: str = Field(max_length=40)
    text: str = Field(max_length=500)
    options: list[QuizOptionOut] = Field(max_length=10)


class InvestorOptionsResponse(ApiModel):
    profiles: list[ProfileDefOut] = Field(max_length=5)
    quiz: list[QuizQuestionOut] = Field(max_length=10)
    default_emergency_reserve_amount: float
    effective_allocation: list[BandOut] = Field(max_length=10)
    allocation_source: str = Field(max_length=10)
    effective_max_sector_pct: float
    effective_max_issuer_pct: float
    effective_max_position_pct: float
    effective_max_candidate_pct_of_cash: float
    profile_version: int
    updated_at: str | None = Field(None, max_length=40)
    disclaimer_accepted_at: str | None = Field(None, max_length=40)


class BandIn(ApiModel):
    target: float = Field(ge=0, le=100, allow_inf_nan=False)
    min: float = Field(ge=0, le=100, allow_inf_nan=False)
    max: float = Field(ge=0, le=100, allow_inf_nan=False)


class AllocationSet(ApiModel):
    bands: dict[str, BandIn] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _keys(self):
        if any(len(k) > 30 for k in self.bands):
            raise ValueError("invalid asset class")
        return self


class DisclaimerSet(ApiModel):
    accepted: bool


class OppContextItem(ApiModel):
    ticker: str = Field(max_length=20)
    correlation: float | None = None
    top_sector: str | None = Field(None, max_length=80)
    top_sector_before_pct: float | None = None
    top_sector_after_pct: float | None = None
    beta_vs_spy: float | None = None
    times_identified: int = 0
    first_identified_date: str | None = Field(None, max_length=20)
    first_composite_score: float | None = None
    current_composite_score: float | None = None
    score_change: float | None = None


class OppContextResponse(ApiModel):
    items: list[OppContextItem] = Field(max_length=15)
    watchlist: list[str] = Field(max_length=100)
