"""Response models for the Schedule overview / run history and the Validation QA tabs (all read-only, admin-only)."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class LastRunOut(ApiModel):
    job_type: str = Field(max_length=30)
    started_at: str | None = Field(None, max_length=40)
    finished_at: str | None = Field(None, max_length=40)
    status: str | None = Field(None, max_length=20)


class CheckpointPhase(ApiModel):
    phase: str = Field(max_length=20)
    pending: list[str] = Field(max_length=200)
    pending_count: int
    error: str = Field("", max_length=120)


class CheckpointOut(ApiModel):
    saved_at: str = Field(max_length=40)
    run_date: str = Field(max_length=20)
    phases: list[CheckpointPhase] = Field(max_length=3)


class ScheduleOverview(ApiModel):
    cadence: str = Field(max_length=300)
    last_runs: list[LastRunOut] = Field(max_length=50)
    checkpoint: CheckpointOut | None = None


class PhaseOut(ApiModel):
    phase: str = Field(max_length=40)
    status: str = Field(max_length=20)
    total: int
    completed: int
    failed: int
    ticker: str = Field("", max_length=20)
    note: str = Field("", max_length=160)


class ScoredOut(ApiModel):
    horizon_days: int
    n: int


class PipelineRunOut(ApiModel):
    run_id: str = Field(max_length=60)
    job_type: str = Field(max_length=30)
    status: str = Field(max_length=20)
    started_at: str | None = Field(None, max_length=40)
    finished_at: str | None = Field(None, max_length=40)
    total_tickers: int = 0
    phases: list[PhaseOut] = Field(max_length=40)
    scored: list[ScoredOut] = Field(max_length=10)


class DbDates(ApiModel):
    exists: bool
    count: int
    earliest: str = Field(max_length=10)


# ── Validation QA ─────────────────────────────────────────────────────────────
class QaMeta(ApiModel):
    system_version: str = Field(max_length=40)
    model_tiers: list[str] = Field(max_length=3)


class TrendPoint(ApiModel):
    date: str | None = Field(None, max_length=10)
    horizon_days: int | None = None
    brier_score: float | None = None
    log_loss: float | None = None
    outcome: str | None = Field(None, max_length=40)
    actual_return: float | None = None
    predicted_return_low: float | None = None
    predicted_return_high: float | None = None
    conviction_score: float | None = None


class RollingPoint(ApiModel):
    metric_date: str | None = Field(None, max_length=10)
    horizon_days: int | None = None
    directional_accuracy: float | None = None
    brier_score: float | None = None
    mean_log_loss: float | None = None


class VolumePoint(ApiModel):
    date: str = Field(max_length=10)
    horizon_days: int
    n: int


class TrendsOut(ApiModel):
    points: list[TrendPoint] = Field(max_length=5000)
    rolling: list[RollingPoint]
    volume: list[VolumePoint]


class ReliabilityBin(ApiModel):
    bin_label: str = Field(max_length=20)
    mean_stated: float
    actual_hit_rate: float
    n: int


class BucketRow(ApiModel):
    label: str = Field(max_length=20)
    n: int
    correct: int
    hit_rate: str = Field(max_length=10)


class ConvictionBin(ApiModel):
    label: str = Field(max_length=10)
    mid: float
    accuracy: float
    n: int


class CalibrationOut(ApiModel):
    n: int
    brier: float | None = None
    log_loss: float | None = None
    reliability: list[ReliabilityBin]
    buckets: list[BucketRow]
    conviction: list[ConvictionBin]
    brier_values: list[float] = Field(max_length=1000)
    log_loss_values: list[float] = Field(max_length=1000)


class ActivePattern(ApiModel):
    description: str = Field(max_length=300)
    weeks_seen: int | float | str | None = None


class SegmentFlag(ApiModel):
    description: str = Field(max_length=300)
    accuracy: float | None = None
    baseline_accuracy: float | None = None
    n: int | float | None = None
    p_value: float | None = None


class PostmortemReport(ApiModel):
    report_date: str = Field(max_length=20)
    period: str = Field(max_length=20)
    summary: str | None = Field(None, max_length=100_000)
    patterns: list[str] = Field(max_length=30)
    suggestions: list[str] = Field(max_length=30)
    segment_flags: list[SegmentFlag] = Field(max_length=30)
    candidate_guardrails: list[ActivePattern] = Field(max_length=30)
    wrong_count: int | float | None = None


class PostmortemsOut(ApiModel):
    active_patterns: list[ActivePattern] = Field(max_length=10)
    reports: list[PostmortemReport] = Field(max_length=5)


class VersionRow(ApiModel):
    version: str = Field(max_length=40)
    horizon_days: int | None = None
    n: int
    dir_acc: float | None = None
    mean_excess: float | None = None


class RoleRow(ApiModel):
    horizon_days: int
    label: str = Field(max_length=60)
    n: int
    accuracy: float | None = None
    best_baseline: str | None = Field(None, max_length=60)
    best_baseline_accuracy: float | None = None
    brier_skill_binary: float | None = None
    brier_skill_five: float | None = None


class HeadToHeadRow(ApiModel):
    horizon_days: int
    pairs: int
    dates: int
    production_models: list[str] = Field(max_length=10)
    challenger_models: list[str] = Field(max_length=10)
    production_accuracy: float | None = None
    challenger_accuracy: float | None = None
    production_brier_skill_five: float | None = None
    challenger_brier_skill_five: float | None = None
    both_right: int
    production_only: int
    challenger_only: int
    both_wrong: int


class RolesOut(ApiModel):
    by_role: list[RoleRow]
    head_to_head: list[HeadToHeadRow]


class InstrumentTypeRow(ApiModel):
    horizon_days: int
    instrument_type: str = Field(max_length=30)
    n: int
    dir_acc: float | None = None
    mean_excess: float | None = None
    brier: float | None = None
    n_leveraged: int


class InstrumentBaselineRow(ApiModel):
    horizon_days: int
    instrument_type: str = Field(max_length=30)
    n: int
    accuracy: float | None = None
    best_baseline: str | None = Field(None, max_length=60)
    best_baseline_accuracy: float | None = None
    brier_skill_five: float | None = None


class InstrumentTypesOut(ApiModel):
    by_type: list[InstrumentTypeRow]
    baselines: list[InstrumentBaselineRow]
