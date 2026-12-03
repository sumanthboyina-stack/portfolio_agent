"""Request/response bodies for watchlist, restricted list, profile, investor profile, goals and notification writes."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from api.schemas.base import ApiModel
from portfolio_agent.domain import ALERT_CATEGORIES, ALL_HORIZON_LABELS, CONTENT_LEVELS, QUIET_MODES, RISK_PROFILES

Ticker = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
Horizon = Literal[tuple(ALL_HORIZON_LABELS)]  # type: ignore[valid-type]
HHMM = Field(None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


# ── watchlist / restricted ────────────────────────────────────────────────────
class WatchlistAdd(ApiModel):
    tickers: list[str] = Field(min_length=1, max_length=70)

    @model_validator(mode="after")
    def _each(self):
        import re
        for t in self.tickers:
            if not re.fullmatch(r"[A-Za-z0-9.\-^=]{1,20}", t):
                raise ValueError("invalid ticker")
        return self


class WatchlistAddResult(ApiModel):
    added: list[str]
    warning: str | None = Field(None, max_length=300)
    total: int


class Removed(ApiModel):
    removed: int


class RestrictedAdd(ApiModel):
    ticker: str = Ticker
    reason: str | None = Field(None, max_length=300)


class RestrictedOut(ApiModel):
    ticker: str = Field(max_length=20)
    reason: str | None = Field(None, max_length=300)
    added_at: str | None = Field(None, max_length=40)


# ── profile ───────────────────────────────────────────────────────────────────
class ProfilePatch(ApiModel):
    display_name: str | None = Field(None, max_length=200)
    base_currency: Literal["USD"] | None = None
    timezone: str | None = Field(None, min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_+\-/]+$")
    max_sector_pct: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    max_issuer_pct: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    max_per_candidate_pct_of_cash: float | None = Field(None, ge=0, le=1, allow_inf_nan=False)
    max_post_trade_position_pct: float | None = Field(None, ge=0, le=1, allow_inf_nan=False)
    limits_source: Literal["profile", "custom"] | None = None
    sector_exclusions: list[str] | None = Field(None, max_length=60)
    employer: str | None = Field(None, max_length=200)
    pre_clearance_required: bool | None = None
    blackout_start: date | None = None
    blackout_end: date | None = None
    preferred_horizons: list[Horizon] | None = Field(None, min_length=1, max_length=4)

    @model_validator(mode="after")
    def _ok(self):
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        for s in self.sector_exclusions or []:
            if not s or len(s) > 60:
                raise ValueError("invalid sector")
        return self


# ── investor profile ──────────────────────────────────────────────────────────
class ProfilePick(ApiModel):
    profile: Literal[tuple(RISK_PROFILES)]  # type: ignore[valid-type]
    acknowledge_above_cap: bool = False


class QuizAnswers(ApiModel):
    answers: dict[str, str] = Field(max_length=30)

    @model_validator(mode="after")
    def _bounded(self):
        for k, v in self.answers.items():
            if len(k) > 40 or len(v) > 40:
                raise ValueError("answer too long")
        return self


class QuizResultOut(ApiModel):
    profile: str = Field(max_length=30)
    cap_profile: str | None = Field(None, max_length=30)
    preference_profile: str | None = Field(None, max_length=30)
    unanswered: list[str] = Field(default_factory=list, max_length=30)


class ReserveSet(ApiModel):
    """amount=null returns to the global default."""
    amount: float | None = Field(..., ge=0, le=1e9, allow_inf_nan=False)


# ── goals ─────────────────────────────────────────────────────────────────────
GoalType = Literal["RETIREMENT", "HOUSE", "EDUCATION", "OTHER"]


class GoalCreate(ApiModel):
    goal_type: GoalType
    name: str = Field(min_length=1, max_length=120)
    target_amount: float | None = Field(None, ge=0, le=1e12, allow_inf_nan=False)
    target_date: date | None = None


class GoalPatch(ApiModel):
    goal_type: GoalType | None = None
    name: str | None = Field(None, min_length=1, max_length=120)
    target_amount: float | None = Field(None, ge=0, le=1e12, allow_inf_nan=False)
    target_date: date | None = None
    status: Literal["ACTIVE", "DONE"] | None = None

    @model_validator(mode="after")
    def _some(self):
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        return self


class GoalDetail(ApiModel):
    id: int
    goal_type: str = Field(max_length=20)
    name: str = Field(max_length=120)
    target_amount: float | None = None
    target_date: str | None = Field(None, max_length=12)
    status: str = Field(max_length=10)
    version: int


# ── notifications ─────────────────────────────────────────────────────────────
class ContactAdd(ApiModel):
    channel: Literal["EMAIL", "PUSH"]
    address: str | None = Field(None, min_length=3, max_length=254)

    @model_validator(mode="after")
    def _email_needs_address(self):
        if self.channel == "EMAIL" and not self.address:
            raise ValueError("an email contact needs an address")
        if self.channel == "PUSH" and self.address:
            raise ValueError("a push topic is generated, not supplied")
        return self


class RoutingSet(ApiModel):
    category: Literal[tuple(ALERT_CATEGORIES)]  # type: ignore[valid-type]
    channel: Literal["EMAIL", "PUSH"]
    enabled: bool


class PreferencesSet(ApiModel):
    min_severity_threshold: int | None = Field(None, ge=1, le=5)
    min_conviction_threshold: float | None = Field(None, ge=0, le=10, allow_inf_nan=False)
    quiet_hours_start: str | None = HHMM
    quiet_hours_end: str | None = HHMM
    content_level: Literal[tuple(CONTENT_LEVELS)] | None = None  # type: ignore[valid-type]
    quiet_hours_mode: Literal[tuple(QUIET_MODES)] | None = None  # type: ignore[valid-type]
    digest_time: str | None = HHMM

    @model_validator(mode="after")
    def _some(self):
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        if ("quiet_hours_start" in self.model_fields_set) != ("quiet_hours_end" in self.model_fields_set):
            raise ValueError("quiet hours need both a start and an end")
        return self


class CodeConfirm(ApiModel):
    code: str = Field(pattern=r"^[0-9]{4,10}$")


class TestSend(ApiModel):
    channel: Literal["EMAIL", "PUSH"]


class PushSetupOut(ApiModel):
    """The ntfy topic is a secret: returned ONLY to its owner, ONLY from this explicit action (never from a GET)."""
    topic: str = Field(max_length=120)
    url: str = Field(max_length=300)
    verified: bool


class ActionResult(ApiModel):
    ok: bool = True
    status: str | None = Field(None, max_length=60)
