"""Response models for predictions (list + per-ticker detail) and the validation scorecard."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class PredictionOut(ApiModel):
    id: int
    ticker: str = Field(max_length=20)
    as_of_date: str | None = Field(None, max_length=20)
    horizon_days: int | None = None
    recommendation: str | None = Field(None, max_length=20)
    confidence: float | None = None
    conviction_score: float | None = None
    composite_score: float | None = None
    predicted_direction: str | None = Field(None, max_length=20)
    predicted_return_low: float | None = None
    predicted_return_high: float | None = None
    fundamental_score: float | None = None
    research_score: float | None = None
    macro_score: float | None = None
    news_score: float | None = None
    model_name: str | None = Field(None, max_length=120)
    evaluation_status: str | None = Field(None, max_length=30)
    outcome: str | None = Field(None, max_length=40)
    actual_return: float | None = None
    changed_from_previous: bool = False
    previous_prediction: str | None = Field(None, max_length=60)
    created_at: str | None = Field(None, max_length=40)
    is_own_private: bool = False
    reasoning: str | None = Field(None, max_length=4000)   # plain text; the SPA renders it escaped, never as HTML


class PredictionRow(PredictionOut):
    """List row: the personal overlay for the VIEWER (held / restricted / blackout) rides along."""
    held: bool = False
    weight_pct: float | None = None
    restricted: bool = False
    blackout: bool = False


class HistoryPoint(ApiModel):
    as_of_date: str | None = Field(None, max_length=20)
    horizon_days: int | None = None
    recommendation: str | None = Field(None, max_length=20)
    composite_score: float | None = None
    outcome: str | None = Field(None, max_length=40)
    actual_return: float | None = None


class ScoreContribution(ApiModel):
    source: str = Field(max_length=30)
    points: float | None = None


class PredictionDetail(ApiModel):
    ticker: str = Field(max_length=20)
    company_name: str = ""
    as_of_date: str | None = None
    latest: list[PredictionOut] = Field(max_length=20)
    history: list[HistoryPoint] = Field(max_length=500)


class PredictionsDates(ApiModel):
    latest_as_of_date: str


class MetricRow(ApiModel):
    horizon_days: int
    lookback_days: int
    num_predictions: int
    directional_accuracy: float | None = None
    in_range_pct: float | None = None
    mean_excess_return: float | None = None
    brier_score: float | None = None
    high_conviction_accuracy: float | None = None
    low_conviction_accuracy: float | None = None


class ValidationResponse(ApiModel):
    segment: str = Field(max_length=30)
    lookback_days: int
    rows: list[MetricRow] = Field(max_length=100)
