"""Public (no-login) models. Nothing here ever carries an address, a name, an owner or a reason a token was bad."""

from __future__ import annotations

from pydantic import Field, field_validator

from api.schemas.base import ApiModel


class AccessRequestIn(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    message: str = Field("", max_length=1000)

    @field_validator("email")
    @classmethod
    def _shape(cls, v: str) -> str:
        from portfolio_agent.services.access_request_service import valid_email
        if not valid_email(v):
            raise ValueError("invalid email")
        return v


class Accepted(ApiModel):
    status: str = "accepted"


class UnsubscribeCheck(ApiModel):
    valid: bool


class UnsubscribeResult(ApiModel):
    ok: bool
