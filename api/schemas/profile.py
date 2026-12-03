"""Response models for the investor profile and the notification settings view. Contact addresses are returned MASKED only; the push
topic (a secret) is never part of a read."""

from __future__ import annotations

from pydantic import Field

from api.schemas.base import ApiModel


class InvestorOut(ApiModel):
    profile: str = Field(max_length=30)
    source: str = Field(max_length=30)
    is_default: bool
    cap_profile: str | None = Field(None, max_length=30)
    above_cap: bool = False
    above_cap_acknowledged: bool = False
    emergency_reserve_amount: float | None = None
    emergency_reserve_source: str | None = Field(None, max_length=30)


class ProfileResponse(ApiModel):
    display_name: str | None = Field(None, max_length=200)
    base_currency: str = Field(max_length=8)
    timezone: str = Field(max_length=60)
    max_sector_pct: float
    max_issuer_pct: float
    max_per_candidate_pct_of_cash: float
    max_post_trade_position_pct: float
    limits_source: str = Field(max_length=20)
    sector_exclusions: list[str] = Field(default_factory=list, max_length=60)
    employer: str | None = Field(None, max_length=200)
    pre_clearance_required: bool
    blackout_start: str | None = Field(None, max_length=12)
    blackout_end: str | None = Field(None, max_length=12)
    preferred_horizons: list[str] = Field(default_factory=list, max_length=10)
    investor: InvestorOut


class ContactOut(ApiModel):
    id: int
    kind: str = Field(max_length=20)
    channel: str = Field(max_length=20)
    title: str = Field(max_length=60)
    masked: str = Field(max_length=120)
    badge: str = Field(max_length=40)
    verified: bool
    opted_out: bool
    can_remove: bool
    can_verify_by_code: bool
    can_confirm_push: bool


class GridCell(ApiModel):
    channel: str = Field(max_length=20)
    label: str = Field(max_length=40)
    enabled: bool
    editable: bool
    note: str = Field("", max_length=200)


class GridRow(ApiModel):
    category: str = Field(max_length=40)
    label: str = Field(max_length=120)
    cells: list[GridCell] = Field(max_length=8)


class PreferencesOut(ApiModel):
    min_severity_threshold: int | None = None
    min_conviction_threshold: float | None = None
    quiet_hours_start: str | None = Field(None, max_length=8)
    quiet_hours_end: str | None = Field(None, max_length=8)
    content_level: str = Field(max_length=20)
    quiet_hours_mode: str = Field(max_length=20)
    digest_time: str | None = Field(None, max_length=8)


class RecentNotification(ApiModel):
    when: str = Field(max_length=20)
    type: str = Field(max_length=120)
    channel: str = Field(max_length=40)
    status: str = Field(max_length=200)
    message: str | None = Field(None, max_length=300)


class NotificationsResponse(ApiModel):
    contacts: list[ContactOut] = Field(max_length=20)
    grid: list[GridRow] = Field(max_length=20)
    preferences: PreferencesOut
    can_test: dict[str, bool]
    recent: list[RecentNotification] = Field(max_length=50)
