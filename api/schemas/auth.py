from __future__ import annotations

from typing import Literal

from pydantic import Field

from api.schemas.base import ApiModel


class MeResponse(ApiModel):
    email_masked: str = Field(max_length=254)
    role: Literal["admin", "member"]
    display_name: str = Field(max_length=120)


class LogoutResponse(ApiModel):
    # Where the SPA sends the browser to end the Entra session too (None if the IdP advertises no end-session endpoint).
    end_session_url: str | None = Field(None, max_length=2048)
