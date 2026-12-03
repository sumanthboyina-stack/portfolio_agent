"""Response models for the dashboard, attention items and the health card."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel

S = 400


class DashHolding(ApiModel):
    ticker: str = Field(max_length=20)
    shares: float | None = None
    value: float | None = None
    cost_basis: float | None = None
    weight_pct: float
    n_unvalued: int = 0


class DashEvent(ApiModel):
    ticker: str | None = Field(None, max_length=20)
    event_type: str = Field(max_length=60)
    severity: int | None = None
    summary: str | None = Field(None, max_length=2000)
    detected_at: str | None = Field(None, max_length=40)
    processed: bool = False


class DashPrediction(ApiModel):
    ticker: str = Field(max_length=20)
    recommendation: str | None = Field(None, max_length=20)
    previous_prediction: str | None = Field(None, max_length=60)
    confidence: float | None = None
    composite_score: float | None = None
    created_at: str | None = Field(None, max_length=40)
    horizon_days: int | None = None


class RiskFlag(ApiModel):
    ticker: str = Field(max_length=20)
    source: str = Field(max_length=20)
    score: float | None = None


class ValidationHorizon(ApiModel):
    horizon_days: int
    directional_accuracy: float | None = None
    brier_score: float | None = None
    num_predictions: int | None = None
    high_conviction_accuracy: float | None = None


class LastRun(ApiModel):
    job_type: str | None = Field(None, max_length=60)
    started_at: str | None = Field(None, max_length=40)
    finished_at: str | None = Field(None, max_length=40)
    status: str | None = Field(None, max_length=30)
    trigger_source: str | None = Field(None, max_length=30)


class DiscoveredSignal(ApiModel):
    ticker: str = Field(max_length=20)
    tier: str | None = Field(None, max_length=30)
    score: float | None = None


class DashboardResponse(ApiModel):
    no_data: bool = False
    holdings: list[DashHolding] = Field(default_factory=list, max_length=500)
    total_value: float = 0.0
    total_cost: float = 0.0
    n_positions: int = 0
    n_unvalued: int = 0
    unreal_pct: float | None = None
    imported_at: str | None = None
    price_as_of: str | None = None
    data_stale: bool = True
    risk_flags: list[RiskFlag] = Field(default_factory=list, max_length=200)
    events: list[DashEvent] = Field(default_factory=list, max_length=25)
    held_predictions: list[DashPrediction] = Field(default_factory=list, max_length=500)
    rec_changes: list[DashPrediction] = Field(default_factory=list, max_length=10)
    watchlist_opportunities: list[DashPrediction] = Field(default_factory=list, max_length=5)
    validation: list[ValidationHorizon] = Field(default_factory=list, max_length=20)
    discovered_signals: list[DiscoveredSignal] = Field(default_factory=list, max_length=10)
    news_latest: str = ""
    research_latest: str = ""
    fundamentals_latest: str = ""
    validation_latest: str = ""
    last_run: LastRun | None = None


class AttentionItem(ApiModel):
    ticker: str = Field(max_length=20)
    title: str = Field(max_length=S)
    query: str = Field(max_length=1000)


class AttentionResponse(ApiModel):
    items: list[AttentionItem] = Field(max_length=10)


class HealthCheck(ApiModel):
    key: str = Field(max_length=60)
    title: str = Field(max_length=200)
    status: str = Field(max_length=30)
    summary: str = Field(max_length=1000)
    reason_codes: list[str] = Field(default_factory=list, max_length=20)


class HealthScope(ApiModel):
    scope: str = Field(max_length=80)
    label: str = Field(max_length=200)
    total_value: float | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    checks: list[HealthCheck] = Field(default_factory=list, max_length=40)


class HealthProfile(ApiModel):
    profile: str | None = Field(None, max_length=40)
    source: str | None = Field(None, max_length=40)
    reserve_amount: float | None = None
    reserve_source: str | None = Field(None, max_length=40)


class HealthCardResponse(ApiModel):
    as_of: str = Field(max_length=20)
    profile: HealthProfile | None = None
    health_version: str | None = Field(None, max_length=20)
    last_snapshot_date: str | None = None
    scopes: list[HealthScope] = Field(max_length=60)
