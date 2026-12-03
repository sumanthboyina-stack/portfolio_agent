from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel


class HealthResponse(ApiModel):
    status: Literal["ok"]
    version: str = Field(max_length=32)
