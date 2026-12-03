"""Chat models. Message text is capped at the request; stored/returned fields are bounded. SSE event payloads are plain dicts built in
api/chat_service.py (fixed event names: plan | step | token | prediction | done | error)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel

MAX_MESSAGE_CHARS = 4000
MAX_SESSION_TITLE = 200


class SessionCreate(ApiModel):
    title: str | None = Field(None, min_length=1, max_length=MAX_SESSION_TITLE)


class SessionOut(ApiModel):
    id: str = Field(max_length=40)
    title: str = Field(max_length=MAX_SESSION_TITLE)
    tickers: list[str] = Field(default_factory=list, max_length=20)
    last_rec: str | None = Field(None, max_length=40)
    created_at: str | None = Field(None, max_length=40)
    updated_at: str | None = Field(None, max_length=40)


class MessageCreate(ApiModel):
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class MessageOut(ApiModel):
    id: int
    role: Literal["user", "assistant", "system"]
    type: str = Field(max_length=20)
    content: str = Field(max_length=100_000)
    metadata: dict = Field(default_factory=dict)
    created_at: str | None = Field(None, max_length=40)
