"""Response models for the Today page extras: the attention queue, the "What Fired" feed and the macro strip."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel

Page_ = Literal["chat", "predictions", "portfolio", "validation", "opportunity_engine"]


class QueueItem(ApiModel):
    priority: Literal["critical", "watch", "opportunity"]
    ticker: str | None = Field(None, max_length=20)
    ticker_label: str | None = Field(None, max_length=80)
    title: str = Field(max_length=600)
    why: str = Field(max_length=1500)       # plain text; model-written fragments are escaped by the client
    action_page: Page_
    requires_action: bool


class FiredItem(ApiModel):
    urgency: int
    tone: Literal["danger", "warning", "success", "purple"]
    ticker: str | None = Field(None, max_length=20)
    ticker_label: str | None = Field(None, max_length=80)
    title: str = Field(max_length=600)
    action_page: Page_


class QueueResponse(ApiModel):
    queue: list[QueueItem] = Field(max_length=200)
    fired: list[FiredItem] = Field(max_length=12)
    sync_date: str | None = Field(None, max_length=10)


class MacroResponse(ApiModel):
    available: bool
    vix: float | None = None
    t10: float | None = None
    t2: float | None = None
    ff: float | None = None
    cpi: float | None = None
    hy: float | None = None
    spread: float | None = None
    regime: str | None = Field(None, max_length=20)
