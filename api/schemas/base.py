"""Base for every request/response model: unknown fields are rejected, strings are trimmed (requirement 13)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
