"""Admin response/request models: jobs, users, access requests, the skip list, the database viewer, Validation QA."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel
from portfolio_agent.services.job_kinds import JobKind

KindLiteral = Literal[tuple(k.value for k in JobKind)]  # type: ignore[valid-type]
Scalar = str | int | float | bool | None


class KindOut(ApiModel):
    kind: str = Field(max_length=40)
    title: str = Field(max_length=80)
    description: str = Field(max_length=300)


class JobCreate(ApiModel):
    kind: KindLiteral


class JobOut(ApiModel):
    job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    kind: str = Field(max_length=40)
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    requested_by_me: bool
    created_at: str = Field(max_length=40)
    started_at: str | None = Field(None, max_length=40)
    finished_at: str | None = Field(None, max_length=40)
    exit_code: int | None = None
    has_log: bool = False
    cancel_requested: bool = False


Role = Literal["member", "admin"]
OwnerId = Field(None, min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")


class UserInvite(ApiModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")
    role: Role = "member"
    owner: str | None = OwnerId       # omitted -> a fresh owner id is generated; given -> attaches the email to that EXISTING owner's data (admin power)


class UserOut(ApiModel):
    id: int
    email: str = Field(max_length=254)
    owner: str = Field(max_length=80)
    role: Role
    enabled: bool
    bound: bool
    last_login_at: str | None = Field(None, max_length=40)
    created_at: str | None = Field(None, max_length=40)


class AccessRequestOut(ApiModel):
    id: int
    name: str = Field(max_length=200)
    email: str = Field(max_length=254)
    message: str = Field("", max_length=2000)
    status: str = Field(max_length=20)
    created_at: str | None = Field(None, max_length=40)


class ApproveBody(ApiModel):
    role: Role = "member"
    owner: str | None = OwnerId


SkipPhase = Literal["news", "research", "fundamentals", "all"]


class SkipSet(ApiModel):
    phases: list[SkipPhase] = Field(min_length=1, max_length=4)
    reason: str | None = Field(None, max_length=200)


class SkipOut(ApiModel):
    ticker: str = Field(max_length=20)
    phases: list[str] = Field(max_length=4)
    reason: str | None = Field(None, max_length=200)


class QueryOut(ApiModel):
    name: str = Field(max_length=40)
    title: str = Field(max_length=80)
    takes: list[str] = Field(max_length=4)


class TableOut(ApiModel):
    columns: list[str] = Field(max_length=60)
    rows: list[list[Scalar]]
    next_cursor: str | None = None
    total: int


class DbCounts(ApiModel):
    date_from: str
    date_to: str
    counts: dict[str, int]


class ModelCount(ApiModel):
    model_name: str = Field(max_length=120)


class OutcomeRow(ApiModel):
    outcome: str = Field(max_length=40)
    count: int
    streak_count: int


class ReturnRow(ApiModel):
    recommendation: str = Field(max_length=20)
    avg_return: float | None = None
    n: int
    streak_n: int


class OutcomesResponse(ApiModel):
    segment: str
    lookback_days: int | None = None
    evaluated: int
    outcomes: list[OutcomeRow]
    returns_by_recommendation: list[ReturnRow]
