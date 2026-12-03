"""Admin: Schedule overview + run history, the Database viewer's date span, and the Validation QA tabs beyond models / metrics / outcomes.
Read-only. Every route needs an enabled administrator (403 otherwise). Filters are closed sets / bounded ints; the portfolio and watchlist
segments use the CALLING admin's own book (ctx), never a client-supplied owner. Logic lives in services/views/admin_ops_view.py."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from api.schemas.admin_ops import (
    CalibrationOut, CheckpointOut, DbDates, InstrumentTypesOut, LastRunOut, PipelineRunOut, PostmortemsOut, QaMeta, RolesOut, ScheduleOverview,
    TrendsOut, VersionRow,
)
from api.security.deps import make_admin_dep
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import admin_ops_view as v

admin = make_admin_dep("api:admin")
router = APIRouter(prefix="/admin", tags=["admin-ops"], dependencies=[Depends(admin)])

Tier = Literal["All models", "Higher reasoning", "Lower reasoning"]
Segment = Literal["All", "Portfolio", "Watchlist", "New Opportunities"]
RolesSel = Literal["champion", "legacy"]


def _lookback(lookback_days: int = Query(90, ge=1, le=3650, description="Lookback in days")) -> int:
    return lookback_days


@router.get("/schedule/overview", response_model=ScheduleOverview)
def schedule_overview() -> ScheduleOverview:
    cp = v.checkpoint()
    return ScheduleOverview(cadence=v.cadence_text(), last_runs=[LastRunOut(**r) for r in v.last_runs()],
                            checkpoint=CheckpointOut(**cp) if cp else None)


@router.get("/schedule/runs", response_model=list[PipelineRunOut])
def schedule_runs(limit: int = Query(40, ge=1, le=100)) -> list[PipelineRunOut]:
    return [PipelineRunOut(**r) for r in v.pipeline_runs(limit)]


@router.get("/database/dates", response_model=DbDates)
def database_dates() -> DbDates:
    return DbDates(**v.database_dates())


@router.get("/validation-qa/meta", response_model=QaMeta)
def qa_meta() -> QaMeta:
    return QaMeta(**v.meta())


@router.get("/validation-qa/trends", response_model=TrendsOut)
def qa_trends(segment: Segment = "All", roles: RolesSel = "champion", lookback: int = Depends(_lookback),
              ctx: RequestContext = Depends(admin)) -> TrendsOut:
    return TrendsOut(**v.trends(ctx, lookback, segment, roles))


@router.get("/validation-qa/calibration", response_model=CalibrationOut)
def qa_calibration(tier: Tier = "All models", roles: RolesSel = "champion", lookback: int = Depends(_lookback)) -> CalibrationOut:
    return CalibrationOut(**v.calibration(lookback, tier, roles))


@router.get("/validation-qa/postmortems", response_model=PostmortemsOut)
def qa_postmortems() -> PostmortemsOut:
    return PostmortemsOut(**v.postmortems())


@router.get("/validation-qa/versions", response_model=list[VersionRow])
def qa_versions(tier: Tier = "All models", roles: RolesSel = "champion", lookback: int = Depends(_lookback)) -> list[VersionRow]:
    return [VersionRow(**r) for r in v.versions(lookback, tier, roles)]


@router.get("/validation-qa/roles", response_model=RolesOut)
def qa_roles(tier: Tier = "All models", segment: Segment = "All", lookback: int = Depends(_lookback),
             ctx: RequestContext = Depends(admin)) -> RolesOut:
    return RolesOut(**v.roles_view(ctx, lookback, tier, segment))


@router.get("/validation-qa/instrument-types", response_model=InstrumentTypesOut)
def qa_instrument_types(tier: Tier = "All models", segment: Segment = "All", roles: RolesSel = "champion", lookback: int = Depends(_lookback),
                        ctx: RequestContext = Depends(admin)) -> InstrumentTypesOut:
    return InstrumentTypesOut(**v.instrument_types(ctx, lookback, tier, segment, roles))
