"""Models for the holdings import (preview -> commit) and the ledger CSV imports. Nothing here carries a raw account number."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from api.schemas.base import ApiModel

Broker = Literal["fidelity", "vanguard", "other", "manual"]
Tick = Field(max_length=20)


class FundChoice(ApiModel):
    proxy: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
    ticker: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9.\-^=]+$")
    map_to: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9:_\-. ]+$")


class ImportChoices(ApiModel):
    """What the person chose in the preview. `labels` names accounts the file leaves unnumbered; `account_map` maps a plan account to one of the
    caller's OWN existing account ids (anything else is refused)."""
    labels: dict[str, str] = Field(default_factory=dict, max_length=50)
    remove_missing: bool | None = None
    funds: dict[str, FundChoice] = Field(default_factory=dict, max_length=200)
    account_map: dict[str, int] = Field(default_factory=dict, max_length=50)

    @model_validator(mode="after")
    def _bounded(self):
        for k, v in self.labels.items():
            if len(k) > 120 or len(v) > 120:
                raise ValueError("label too long")
        return self


class PlanAccount(ApiModel):
    label: str = Field(max_length=200)
    broker: str = Field(max_length=40)
    account_masked: str = Field(max_length=40)
    account_id: int | None = None
    matched_existing: bool = False
    positions: int
    added: list[str] = Field(max_length=200)
    removed: list[str] = Field(max_length=200)
    updated: list[str] = Field(max_length=200)
    unchanged: int
    cash_amount: float | None = None
    ledger_managed: bool = False
    ledger_matches: bool | None = None
    ledger_differences: int | None = None


class ImportPreview(ApiModel):
    draft_id: str = Field(max_length=64)
    status: Literal["needs_labels", "ready"]
    broker: str = Field(max_length=40)
    filename: str = Field(max_length=200)
    statement_date: str | None = Field(None, max_length=20)
    is_statement: bool = False
    unnamed_groups: list[str] = Field(default_factory=list, max_length=50)
    warnings: list[str] = Field(default_factory=list, max_length=50)
    accounts: list[PlanAccount] = Field(default_factory=list, max_length=100)
    totals: dict[str, int] = Field(default_factory=dict)


class ImportCommitted(ApiModel):
    run_id: int | None = None
    broker: str = Field(max_length=40)
    accounts: list[str] = Field(max_length=100)
    added: int
    updated: int
    removed: int
    positions: int
    cash_accounts: int
    statement_date: str | None = None
    unpriced: list[str] = Field(default_factory=list, max_length=500)
    message: str = Field(max_length=2000)


# ── ledger CSV ────────────────────────────────────────────────────────────────
class CsvSuggestion(ApiModel):
    headers: list[str] = Field(max_length=100)
    mapping: dict[str, str | None]
    sample: list[dict[str, str | None]] = Field(max_length=5)
    rows: int


class LedgerPreviewRow(ApiModel):
    line: int
    status: str = Field(max_length=20)
    type: str | None = Field(None, max_length=30)
    trade_date: str | None = Field(None, max_length=12)
    ticker: str | None = Field(None, max_length=20)
    quantity: float | None = None
    cash_amount: float | None = None
    amount: float | None = None
    reason: str | None = Field(None, max_length=200)
    skip_reason: str | None = Field(None, max_length=200)
    errors: list[str] = Field(default_factory=list, max_length=20)
    warnings: list[str] = Field(default_factory=list, max_length=20)


class LedgerPreview(ApiModel):
    account_id: int
    summary: dict[str, int]
    can_import: bool
    dry_run_error: str | None = Field(None, max_length=300)
    rows: list[LedgerPreviewRow] = Field(max_length=2000)
    truncated: bool = False


class LedgerImported(ApiModel):
    run_id: int | None = None
    imported: int = 0
    saved: int = 0
    skipped: int = 0
    duplicates: int = 0
    missing_clearance: int = 0
    warnings: list[str] = Field(default_factory=list, max_length=50)
