"""Dashboard, attention nudges and the health card. All owner-scoped; none of them writes (the health card never takes a snapshot)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from api.schemas.dashboard import (
    AttentionItem, AttentionResponse, DashboardResponse, DashEvent, DashHolding, DashPrediction, DiscoveredSignal, HealthCheck,
    HealthProfile, HealthCardResponse, HealthScope, LastRun, RiskFlag, ValidationHorizon,
)
from api.security.deps import make_ctx_dep
from portfolio_agent.services import health_service
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import attention_view, dashboard_view

router = APIRouter(tags=["dashboard"])
ctx_dep = make_ctx_dep("api:dashboard")


def _pred(p: dict) -> DashPrediction:
    return DashPrediction(ticker=p["ticker"], recommendation=p.get("recommendation"), previous_prediction=p.get("previous_prediction"),
                          confidence=p.get("confidence"), composite_score=p.get("composite_score"), created_at=p.get("created_at"),
                          horizon_days=p.get("horizon_days"))


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(ctx: RequestContext = Depends(ctx_dep)) -> DashboardResponse:
    d = dashboard_view.load_dashboard(ctx.actor)
    if d.get("no_db"):
        return DashboardResponse(no_data=True)
    lr = d.get("last_run")
    return DashboardResponse(
        holdings=[DashHolding(ticker=h["ticker"], shares=h["shares"], value=h["value"], cost_basis=h["cost_basis"],
                              weight_pct=round(h["weight_pct"], 4), n_unvalued=h["n_unvalued"]) for h in d["holdings"]],
        total_value=d["total_value"], total_cost=d["total_cost"], n_positions=d["n_positions"], n_unvalued=d["n_unvalued"],
        unreal_pct=d["unreal_pct"], imported_at=d["imported_at"], price_as_of=d["price_as_of"], data_stale=bool(d["data_stale"]),
        risk_flags=[RiskFlag(ticker=f["ticker"], source=f["source"], score=f.get("score")) for f in d["risk_flags"]],
        events=[DashEvent(ticker=e["ticker"], event_type=e["event_type"], severity=e["severity"], summary=e["summary"],
                          detected_at=e["detected_at"], processed=bool(e["processed"])) for e in d["events"]],
        held_predictions=[_pred(p) for p in d["hpreds"].values()],
        rec_changes=[_pred(p) for p in d["rec_changes"]],
        watchlist_opportunities=[_pred(p) for p in d["wl_opps"]],
        validation=[ValidationHorizon(**v) for v in d["validation"].values()],
        discovered_signals=[DiscoveredSignal(ticker=s["ticker"], tier=s.get("tier"), score=s.get("score")) for s in d["discovered_signals"]],
        news_latest=d["news_latest"], research_latest=d["res_latest"], fundamentals_latest=d["fund_latest"], validation_latest=d["val_latest"],
        last_run=LastRun(**{k: lr.get(k) for k in LastRun.model_fields}) if lr else None,
    )


@router.get("/attention", response_model=AttentionResponse)
def attention(limit: int = Query(3, ge=1, le=10), ctx: RequestContext = Depends(ctx_dep)) -> AttentionResponse:
    items = attention_view.get_critical_nudge_items(ctx.actor, limit=limit)
    return AttentionResponse(items=[AttentionItem(ticker=i["ticker"], title=i["title"], query=i["query"]) for i in items])


@router.get("/health-card", response_model=HealthCardResponse)
def health_card(ctx: RequestContext = Depends(ctx_dep)) -> HealthCardResponse:
    v = health_service.get_health_view(ctx, take_snapshot=False)      # a GET must not write (inventory finding 16)
    p = v["payload"]
    scopes = [HealthScope(scope=k, label=s["label"], total_value=s.get("total_value"), counts=s.get("counts") or {},
                          checks=[HealthCheck(key=ck, title=c["title"], status=c["status"], summary=c["summary"],
                                              reason_codes=c.get("reason_codes", [])) for ck, c in s["checks"].items()])
              for k, s in p["scopes"].items()]
    return HealthCardResponse(as_of=p["as_of"], profile=HealthProfile(**{k: (p.get("profile") or {}).get(k) for k in HealthProfile.model_fields}), health_version=p.get("health_version"),
                          last_snapshot_date=v.get("last_date"), scopes=scopes)
