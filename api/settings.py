"""
API settings (env / Key Vault injected env). Never hard-code secrets, never read .env or .streamlit/secrets.toml
here: the process environment is the only source (a deployment injects Key Vault values as env vars).

ENV defaults to "prod" so a missing variable fails safe (no OpenAPI docs, strict host list).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

API_VERSION = "0.1.0"


def _split_csv(v):
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    return v


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False, populate_by_name=True)

    env: Literal["dev", "test", "prod"] = Field("prod", alias="ENV")
    # Exact browser origins allowed to send state-changing requests (Origin check). CORS itself stays disabled.
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list, alias="ALLOWED_ORIGINS")
    # Host header allow-list (TrustedHost middleware).
    allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["localhost", "127.0.0.1"], alias="ALLOWED_HOSTS")

    # Entra ID confidential client (Phase 2). Optional here so the skeleton boots without them.
    entra_client_id: str | None = Field(None, alias="ENTRA_CLIENT_ID")
    entra_client_secret: SecretStr | None = Field(None, alias="ENTRA_CLIENT_SECRET")
    entra_metadata_url: str | None = Field(None, alias="ENTRA_METADATA_URL")
    auth_redirect_uri: str | None = Field(None, alias="AUTH_REDIRECT_URI")
    session_secret: SecretStr | None = Field(None, alias="SESSION_SECRET")

    llm_daily_call_limit: int = Field(200, ge=0, le=100_000, alias="LLM_DAILY_CALL_LIMIT")

    _csv = field_validator("allowed_origins", "allowed_hosts", mode="before")(_split_csv)

    @field_validator("allowed_origins")
    @classmethod
    def _origins_are_bare_origins(cls, v: list[str]) -> list[str]:
        out = []
        for o in v:
            u = urlsplit(o)
            if u.scheme not in ("http", "https") or not u.netloc or u.path not in ("", "/") or u.query or u.fragment:
                raise ValueError(f"ALLOWED_ORIGINS entries must be bare origins like https://host (got {o!r})")
            out.append(f"{u.scheme}://{u.netloc}")
        return out

    @model_validator(mode="after")
    def _prod_is_strict(self) -> "Settings":
        if self.env == "prod":
            if any("*" in h for h in self.allowed_hosts):
                raise ValueError("ALLOWED_HOSTS must not contain wildcards when ENV=prod")
            if any(o.startswith("http://") and urlsplit(o).hostname not in ("localhost", "127.0.0.1") for o in self.allowed_origins):
                raise ValueError("ALLOWED_ORIGINS must be https when ENV=prod")
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.env == "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
