"""Response models for the Predictions page: the board (strip + rows), the drill-down, and the price series."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class EdgeOut(ApiModel):
    accuracy: float | None = None
    n: int


class BoardRow(ApiModel):
    id: int
    ticker: str = Field(max_length=20)
    company_name: str = Field(max_length=200)
    as_of_date: str | None = Field(None, max_length=20)
    horizon_days: int | None = None
    recommendation: str | None = Field(None, max_length=20)
    prediction: str | None = Field(None, max_length=20)
    confidence: float | None = None
    conviction_score: float | None = None
    composite_score: float | None = None
    predicted_return_low: float | None = None
    predicted_return_high: float | None = None
    fundamental_score: float | None = None
    valuation_score: float | None = None
    research_score: float | None = None
    macro_score: float | None = None
    news_score: float | None = None
    p_strong_down: float | None = None
    p_moderate_down: float | None = None
    p_flat: float | None = None
    p_moderate_up: float | None = None
    p_strong_up: float | None = None
    start_price: float | None = None
    pt_mean: float | None = None
    trigger_type: str | None = Field(None, max_length=40)
    risk_segment: str | None = Field(None, max_length=40)
    edge: EdgeOut | None = None
    is_own_private: bool
    held: bool
    weight_pct: float | None = None
    restricted: bool
    restricted_reason: str | None = Field(None, max_length=300)
    blackout: bool
    needs_pre_clearance: bool


class SystemStrip(ApiModel):
    has_predictions: bool
    last_run: str | None = Field(None, max_length=40)
    system_version: str = Field(max_length=40)
    predictions_today: int
    coverage_today: int
    total_tickers: int
    matured: int
    brier_5d: float | None = None


class BoardResponse(ApiModel):
    as_of_date: str = Field(max_length=20)
    as_of_end: str | None = Field(None, max_length=20)       # set when a date RANGE (as_of_date .. as_of_end) is shown
    latest_as_of_date: str = Field(max_length=20)
    strip: SystemStrip
    rows: list[BoardRow] = Field(max_length=800)
    opportunity_tickers: int


class DrillRow(BoardRow):
    reasoning: str | None = Field(None, max_length=6000)    # plain text; the SPA renders it escaped
    model_name: str | None = Field(None, max_length=120)
    model_provider: str | None = Field(None, max_length=60)
    changed_from_previous: bool
    previous_prediction: str | None = Field(None, max_length=60)
    snapshot_fundamentals_score: float | None = None
    snapshot_news_score: float | None = None


class ChangePoint(ApiModel):
    recommendation: str | None = Field(None, max_length=20)
    composite_score: float | None = None
    as_of_date: str | None = Field(None, max_length=20)


class ChangeSource(ApiModel):
    source: str = Field(max_length=40)
    contribution: float
    rationale: str | None = Field(None, max_length=400)


class WhyChanged(ApiModel):
    yesterday: ChangePoint
    today: ChangePoint
    breakdown: list[ChangeSource] = Field(max_length=10)
    net_change: float | None = None
    weights_available: bool


class BoardHistoryRow(ApiModel):
    as_of_date: str | None = Field(None, max_length=20)
    horizon_days: int | None = None
    recommendation: str | None = Field(None, max_length=20)
    prediction: str | None = Field(None, max_length=20)
    composite_score: float | None = None
    conviction_score: float | None = None
    evaluation_status: str | None = Field(None, max_length=30)
    outcome: str | None = Field(None, max_length=40)


class DrillResponse(ApiModel):
    ticker: str = Field(max_length=20)
    company_name: str = Field(max_length=200)
    as_of_date: str | None = None
    rows: list[DrillRow] = Field(max_length=20)
    own_private_horizons: list[int] = Field(max_length=20)
    panel: dict[str, str] = Field()
    valuation_label: str | None = Field(None, max_length=20)
    why_changed: WhyChanged | None = None
    history: list[BoardHistoryRow] = Field(max_length=500)


class PriceSeries(ApiModel):
    available: bool
    dates: list[str] = Field(max_length=1000)
    open: list[float | None] = Field(max_length=1000)
    close: list[float | None] = Field(max_length=1000)
    volume: list[float | None] = Field(max_length=1000)
    sma20: list[float | None] = Field(max_length=1000)
    sma50: list[float | None] = Field(max_length=1000)
    sma200: list[float | None] = Field(max_length=1000)
    rsi14: list[float | None] = Field(max_length=1000)
