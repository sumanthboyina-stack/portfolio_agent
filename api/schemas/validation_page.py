"""Response models for the Validation page: scorecards, history table, Plans & Simulation, the cap-mode banner."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class ScoreCell(ApiModel):
    key: str = Field(max_length=40)
    title: str = Field(max_length=120)
    display: str = Field(max_length=40)
    verdict: str = Field(max_length=20)
    tooltip: str = Field(max_length=600)
    row_tooltip: str = Field(max_length=300)


class RecExcess(ApiModel):
    recommendation: str = Field(max_length=20)
    mean_excess: float | None = None
    n: int
    n_dates: int


class ScoreTrendPoint(ApiModel):
    date: str = Field(max_length=20)
    value: float | None = None


class HorizonCard(ApiModel):
    horizon_days: int
    n_dates: int
    items: list[ScoreCell] = Field(max_length=8)
    by_recommendation: list[RecExcess] = Field(max_length=8)
    trend: list[ScoreTrendPoint] = Field(max_length=2000)


class GroupBlock(ApiModel):
    label: str = Field(max_length=30)
    description: str = Field(max_length=300)
    has_results: bool
    n_dates: int | None = None
    best_horizon: int | None = None
    tickers: int
    level: str | None = Field(None, max_length=20)
    level_label: str | None = Field(None, max_length=30)
    error: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=200)
    horizons: list[HorizonCard] = Field(max_length=8)


class RowTitle(ApiModel):
    key: str = Field(max_length=40)
    title: str = Field(max_length=120)


class ValidationBoard(ApiModel):
    system_version: str = Field(max_length=40)
    lookback_days: int
    min_lookback_days: int = 14
    max_lookback_days: int = 365
    established_dates: int
    groups: list[GroupBlock] = Field(max_length=5)
    horizons: list[int] = Field(max_length=8)
    chart_horizon: int | None = None
    all_prices: bool
    row_titles: list[RowTitle] = Field(max_length=8)


class EvaluatedRow(ApiModel):
    key: str = Field(max_length=80)
    date: str | None = Field(None, max_length=20)
    group: str = Field(max_length=60)
    ticker: str = Field(max_length=20)
    horizon_days: int | None = None
    predicted_direction: str | None = Field(None, max_length=20)
    start_price: float | None = None
    predicted_return_low: float | None = None
    predicted_return_high: float | None = None
    actual_return: float | None = None            # decimal, e.g. -0.0063
    distribution: dict[str, float | None] = Field()
    bucket: str | None = Field(None, max_length=40)
    outcome: str | None = Field(None, max_length=40)
    conviction_score: float | None = None
    excess_return: float | None = None            # decimal
    source: str | None = Field(None, max_length=60)


class PlanColumn(ApiModel):
    horizon_days: int
    label: str = Field(max_length=20)
    tooltip: str = Field(max_length=300)


class PlanRow(ApiModel):
    key: str = Field(max_length=40)
    title: str = Field(max_length=120)
    items: list[ScoreCell] = Field(max_length=8)


class ReliabilityPoint(ApiModel):
    mean_pred: float
    realized: float
    n: int
    lo: float | None = None
    hi: float | None = None


class ConvictionBand(ApiModel):
    band: str = Field(max_length=20)
    n: int
    target_pct: float | None = None
    range: str | None = Field(None, max_length=80)


class BlendInfo(ApiModel):
    status: str = Field(max_length=20)
    n: int
    min_n: int | None = None
    valid: bool


class PlanDetails(ApiModel):
    edge_headline: str = Field(max_length=40)
    edge_reading: str = Field(max_length=300)
    realized: str = Field(max_length=20)
    simulator_said: str = Field(max_length=20)
    edge_range: str = Field(max_length=80)
    edge_n: int
    reliability: list[ReliabilityPoint] = Field(max_length=20)
    conviction: list[ConvictionBand] = Field(max_length=10)
    blend: BlendInfo


class PlansResponse(ApiModel):
    has_plans: bool
    best_horizon: int | None = None
    n_dates: int | None = None
    level: str | None = Field(None, max_length=20)
    established_dates: int | None = None
    columns: list[PlanColumn] = Field(max_length=8)
    rows: list[PlanRow] = Field(max_length=8)
    details: PlanDetails | None = None


class CapBanner(ApiModel):
    recommend: bool
    is_admin: bool
    detail: str | None = Field(None, max_length=800)
    weeks_significant: int
    weeks_checked: int
