"""
Read models for the admin Schedule and Validation QA pages (shared, system-wide data; the callers are admin-only).

Schedule: pipeline run history + phase progress, the last run per job type, the saved checkpoint, the horizon cadence.
Validation QA: the tabs of web/pages/11_Validation_QA.py that need only DB reads (metric trends, confidence calibration, post-mortems,
versions, roles, instrument types). The filters mean what the Streamlit sidebar meant: lookback, model tier, segment, prediction roles.
Every function degrades to an empty result when the DB / a table is missing. Nothing here writes.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views import pipeline_runs_view as prv
from portfolio_agent.services.views import validation_view as vv

CHECKPOINT_PATH = Path(__file__).resolve().parents[3] / "data" / "batch_checkpoint.json"
MODEL_TIERS = ("All models", "Higher reasoning", "Lower reasoning")
_HIGHER_HINTS = ("claude", "gpt-4", "gpt-5", "o3", "deepseek", "mistral-large", "magistral", "or-grok", "or-qwen")
MAX_POINTS = 5000
OUTCOME_CORRECT = ("strong_correct", "directionally_correct", "flat_correct")


def clean(v: Any) -> Any:
    """JSON-safe scalar: NaN / inf / pandas NA -> None, numpy numbers -> python, timestamps -> YYYY-MM-DD."""
    if v is None:
        return None
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%Y-%m-%d")
        except Exception:
            return None
    if hasattr(v, "item"):
        try:
            v = v.item()
        except Exception:
            return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if v != v:  # pandas NA / NaT
        return None
    return v


def _recs(df) -> list[dict]:
    return [] if df is None or df.empty else [{k: clean(v) for k, v in r.items()} for r in df.to_dict("records")]


# ── Schedule ──────────────────────────────────────────────────────────────────
def cadence_text() -> str:
    try:
        from portfolio_agent.tools import engine_settings_db as es
        cad = es.get_engine_settings()["horizon_cadence"]
        return " · ".join(f"{h}d: {es.CADENCE_LABELS[r]}" for h, r in sorted(cad.items()))
    except Exception:
        return "cadence unavailable"


def last_runs() -> list[dict]:
    return [{"job_type": jt, "started_at": r.get("started_at"), "finished_at": r.get("finished_at"), "status": r.get("status")}
            for jt, r in prv.last_run_per_job_type().items()]


def checkpoint(path: Path | None = None) -> dict | None:
    """Pending tickers saved by an interrupted run (data/batch_checkpoint.json), or None when nothing is pending / unreadable."""
    p = path or CHECKPOINT_PATH
    try:
        cp = json.loads(p.read_text())
    except Exception:
        return None
    phases = []
    for phase in ("fundamentals", "news", "research"):
        d = cp.get(phase) or {}
        pending = [str(t)[:20] for t in (d.get("pending") or [])]
        if pending:
            phases.append({"phase": phase, "pending": pending[:200], "pending_count": len(pending), "error": str(d.get("error", ""))[:120]})
    if not phases:
        return None
    return {"saved_at": str(cp.get("saved_at", ""))[:40], "run_date": str(cp.get("run_date", ""))[:20], "phases": phases}


def pipeline_runs(limit: int = 40) -> list[dict]:
    scored = prv.metrics_prediction_counts_by_date()
    out = []
    for r in prv.recent_runs(limit):
        fin = (r.get("finished_at") or "")[:10]
        out.append({
            "run_id": str(r["run_id"])[:60], "job_type": str(r.get("job_type") or "daily")[:30], "status": str(r.get("status") or "")[:20],
            "started_at": r.get("started_at"), "finished_at": r.get("finished_at"), "total_tickers": int(r.get("total_tickers") or 0),
            "phases": [{"phase": str(name)[:40], "status": str(p.get("status") or "pending")[:20], "total": int(p.get("total") or 0),
                        "completed": int(p.get("completed") or 0), "failed": int(p.get("failed") or 0),
                        "ticker": str(p.get("current_ticker") or "")[:20], "note": str(p.get("note") or "")[:160]}
                       for name, p in (r.get("phases") or {}).items()],
            "scored": [{"horizon_days": int(h), "n": int(n)} for h, n in sorted((scored.get(fin) or {}).items())],
        })
    return out


# ── Validation QA filters ─────────────────────────────────────────────────────
def is_higher_reasoning(name: str) -> bool:
    n = name.lower()
    return any(h in n for h in _HIGHER_HINTS)


def roles_for(label: str) -> tuple[str, ...]:
    from portfolio_agent.tools.prediction_db import VALIDATION_ROLES, VALIDATION_ROLES_WITH_LEGACY
    return VALIDATION_ROLES_WITH_LEGACY if label == "legacy" else VALIDATION_ROLES


def tier_models(tier: str) -> list[str] | None:
    """None = no model filter. The tier lists come from every role incl. legacy, exactly as the Streamlit sidebar built them."""
    if tier == "All models":
        return None
    from portfolio_agent.tools.prediction_db import VALIDATION_ROLES_WITH_LEGACY
    names = vv._get_model_names(roles=VALIDATION_ROLES_WITH_LEGACY)
    want = tier == "Higher reasoning"
    picked = [m for m in names if is_higher_reasoning(m) == want]
    return picked or [""]          # an empty tier matches nothing (an empty list would mean "no filter" to the loaders)


def available_tiers() -> list[str]:
    from portfolio_agent.tools.prediction_db import VALIDATION_ROLES_WITH_LEGACY
    names = vv._get_model_names(roles=VALIDATION_ROLES_WITH_LEGACY)
    out = ["All models"]
    if any(is_higher_reasoning(m) for m in names):
        out.append("Higher reasoning")
    if any(not is_higher_reasoning(m) for m in names):
        out.append("Lower reasoning")
    return out


def _scope(ctx: RequestContext):
    return vv._load_portfolio_tickers(ctx), vv._load_watchlist_tickers(ctx)


def meta() -> dict:
    from portfolio_agent.tools.prediction_db import CURRENT_SYSTEM_VERSION
    return {"system_version": CURRENT_SYSTEM_VERSION, "model_tiers": available_tiers()}


def trends(ctx: RequestContext, lookback: int, segment: str, roles_label: str) -> dict:
    from portfolio_agent.tools.validation_engine import get_volume_by_horizon
    roles = roles_for(roles_label)
    pt, wt = _scope(ctx)
    df = vv._load_metric_series(segment, pt, wt, roles=roles)
    rolling = vv._load_rolling_metrics_series(segment)
    pts = []
    if not df.empty:
        for r in df.tail(MAX_POINTS).to_dict("records"):
            pts.append({"date": clean(r["prediction_date"]), "horizon_days": int(r["horizon_days"]) if clean(r["horizon_days"]) is not None else None,
                        "brier_score": clean(r["brier_score"]), "log_loss": clean(r["log_loss"]), "outcome": clean(r["outcome"]),
                        "actual_return": clean(r["actual_return"]), "predicted_return_low": clean(r["predicted_return_low"]),
                        "predicted_return_high": clean(r["predicted_return_high"]), "conviction_score": clean(r["conviction_score"])})
    roll = [{"metric_date": r["metric_date"], "horizon_days": r["horizon_days"], "directional_accuracy": r.get("directional_accuracy"),
             "brier_score": r.get("brier_score"), "mean_log_loss": r.get("mean_log_loss")} for r in _recs(rolling)]
    vol = [{"date": str(v["pred_date"]), "horizon_days": int(v["horizon_days"]), "n": int(v["n"])} for v in get_volume_by_horizon(lookback, roles=roles)]
    return {"points": pts, "rolling": roll, "volume": vol}


def calibration(lookback: int, tier: str, roles_label: str) -> dict:
    from portfolio_agent.tools.validation_engine import get_calibration_data, get_recent_evaluated_predictions
    roles, models = roles_for(roles_label), tier_models(tier)
    cal = get_calibration_data(lookback_days=lookback, model_names=models, roles=roles)
    if isinstance(cal, list):
        cal = {"conviction": cal, "summary": {}, "reliability": [], "bucket_table": []}
    s = cal.get("summary") or {}
    hist = get_recent_evaluated_predictions(limit=1000, lookback_days=lookback, roles=roles)
    if models:
        hist = [p for p in hist if p.get("model_name") in models]
    return {
        "n": int(s.get("n") or 0), "brier": clean(s.get("brier")), "log_loss": clean(s.get("log_loss")),
        "reliability": [{"bin_label": r["bin_label"], "mean_stated": r["mean_stated"], "actual_hit_rate": r["actual_hit_rate"], "n": int(r["n"])}
                        for r in cal.get("reliability", [])],
        "buckets": [{"label": b["Stated confidence"], "n": int(b["# predictions"]), "correct": int(b["# correct"]), "hit_rate": b["Actual hit rate"]}
                    for b in cal.get("bucket_table", [])],
        "conviction": [{"label": c["label"], "mid": c["mid"], "accuracy": c["accuracy"], "n": int(c["n"])} for c in cal.get("conviction", [])],
        "brier_values": [float(p["brier_score"]) for p in hist if p.get("brier_score") is not None],
        "log_loss_values": [float(p["log_loss"]) for p in hist if p.get("log_loss") is not None],
    }


def postmortems() -> dict:
    from portfolio_agent.tools.prediction_db import get_validation_reports
    from portfolio_agent.tools.validation_engine import get_active_failure_patterns
    active = [{"description": str(p.get("description") or p.get("key") or "?")[:300], "weeks_seen": clean(p.get("weeks_seen"))}
              for p in get_active_failure_patterns(limit=10)]
    reports = []
    for r in get_validation_reports(limit=5):
        pi, snap = r.get("patterns_identified") or {}, r.get("metrics_snapshot") or {}
        reports.append({
            "report_date": str(r.get("report_date") or "")[:20], "period": str(r.get("period") or "weekly")[:20],
            "summary": r.get("llm_summary") or None,
            "patterns": [str(p)[:600] for p in pi.get("patterns", [])][:30], "suggestions": [str(p)[:600] for p in pi.get("suggestions", [])][:30],
            "segment_flags": [{"description": str(s.get("description") or s.get("key") or "")[:300], "accuracy": clean(s.get("accuracy")),
                               "baseline_accuracy": clean(s.get("baseline_accuracy")), "n": clean(s.get("n")), "p_value": clean(s.get("p_value"))}
                              for s in (pi.get("segment_flags") or [])][:30],
            "candidate_guardrails": [{"description": str(c.get("description") or c.get("key") or "")[:300], "weeks_seen": clean(c.get("weeks_seen"))}
                                     for c in (pi.get("candidate_guardrails") or [])][:30],
            "wrong_count": clean(snap.get("wrong_count")),
        })
    return {"active_patterns": active, "reports": reports}


def versions(lookback: int, tier: str, roles_label: str) -> list[dict]:
    from portfolio_agent.tools.validation_engine import get_system_version_comparison
    return [{"version": str(r.get("sys_ver") or "v1.0")[:40], "horizon_days": clean(r.get("horizon_days")), "n": int(r.get("n") or 0),
             "dir_acc": clean(r.get("dir_acc")), "mean_excess": clean(r.get("mean_excess"))}
            for r in get_system_version_comparison(lookback_days=lookback, model_names=tier_models(tier), roles=roles_for(roles_label))]


def _skill_rows(rows: list[dict], keys: tuple[str, ...]) -> list[dict]:
    return [{k: clean(r.get(k)) for k in keys} for r in rows]


def roles_view(ctx: RequestContext, lookback: int, tier: str, segment: str) -> dict:
    from portfolio_agent.tools.prediction_db import REVIEW_ROLES
    from portfolio_agent.tools.validation_roles import champion_vs_challenger, role_breakdown
    pt, wt = _scope(ctx)
    df = vv._load_evaluated_predictions_df(lookback, tier_models(tier), segment, pt, wt, roles=REVIEW_ROLES)
    if df.empty:
        return {"by_role": [], "head_to_head": []}
    by_role = [{"horizon_days": r["horizon_days"], "label": str(r["label"]), "n": int(r["n"]), "accuracy": clean(r["accuracy"]),
                "best_baseline": r["best_baseline"], "best_baseline_accuracy": clean(r["best_baseline_accuracy"]),
                "brier_skill_binary": clean(r["brier_skill_binary"]), "brier_skill_five": clean(r["brier_skill_five"])} for r in role_breakdown(df)]
    h2h = []
    for h, c in sorted(champion_vs_challenger(df).items()):
        hh = c["head_to_head"]
        h2h.append({"horizon_days": h, "pairs": c["n_pairs"], "dates": c["n_dates"], "production_models": c["production_models"][:10],
                    "challenger_models": c["challenger_models"][:10], "production_accuracy": clean(c["production"]["accuracy"]),
                    "challenger_accuracy": clean(c["challenger"]["accuracy"]), "production_brier_skill_five": clean(c["production"]["brier_skill_five"]),
                    "challenger_brier_skill_five": clean(c["challenger"]["brier_skill_five"]), "both_right": hh["both_right"],
                    "production_only": hh["production_only"], "challenger_only": hh["challenger_only"], "both_wrong": hh["both_wrong"]})
    return {"by_role": by_role, "head_to_head": h2h}


def instrument_types(ctx: RequestContext, lookback: int, tier: str, segment: str, roles_label: str) -> dict:
    from portfolio_agent.tools.validation_engine import get_instrument_type_breakdown
    from portfolio_agent.tools.validation_roles import instrument_type_breakdown
    roles, models = roles_for(roles_label), tier_models(tier)
    rows = get_instrument_type_breakdown(lookback, models, roles=roles)
    if not rows:
        return {"by_type": [], "baselines": []}
    pt, wt = _scope(ctx)
    df = vv._load_evaluated_predictions_df(lookback, models, segment, pt, wt, roles=roles)
    return {
        "by_type": [{"horizon_days": int(r["horizon_days"]), "instrument_type": str(r["instrument_type"])[:30], "n": int(r["n"]), "dir_acc": clean(r["dir_acc"]),
                     "mean_excess": clean(r["mean_excess"]), "brier": clean(r["brier"]), "n_leveraged": int(r["n_leveraged"] or 0)} for r in rows],
        "baselines": [{"horizon_days": r["horizon_days"], "instrument_type": str(r["instrument_type"])[:30], "n": int(r["n"]), "accuracy": clean(r["accuracy"]),
                       "best_baseline": r["best_baseline"], "best_baseline_accuracy": clean(r["best_baseline_accuracy"]),
                       "brier_skill_five": clean(r["brier_skill_five"])} for r in instrument_type_breakdown(df)],
    }


# ── Database viewer helper ────────────────────────────────────────────────────
def database_dates() -> dict:
    from portfolio_agent.services.views import database_view as dbv
    ds = dbv.available_dates() if dbv.db_exists() else []
    return {"exists": dbv.db_exists(), "count": len(ds), "earliest": ds[-1] if ds else date.today().isoformat()}
