"""Read shaping for the SPA's Profile and Opportunity Engine pages: the investor-profile options (profile definitions, quiz questions,
effective allocation/limits) and the per-opportunity portfolio-fit + history context. Pure shaping: no decisions, no writes, no network."""
from __future__ import annotations

from portfolio_agent.domain import ALLOCATION_ASSET_CLASSES, RISK_PROFILES
from portfolio_agent.services.context import RequestContext, require_context


def _bands(allocation: dict | None) -> list[dict]:
    out = []
    for cls in ALLOCATION_ASSET_CLASSES:
        b = (allocation or {}).get(cls)
        if b:
            out.append({"asset_class": cls, "target": float(b["target"]), "min": float(b["min"]), "max": float(b["max"])})
    return out


def investor_options(ctx: RequestContext) -> dict:
    """Everything the Profile page needs to draw the investor section that the profile/investor reads do not carry."""
    require_context(ctx)
    from portfolio_agent.tools import investor_settings_db as sdb
    from portfolio_agent.tools.portfolio_policy import get_effective_policy
    from portfolio_agent.tools.user_profile_db import get_user_profile_for

    policy = get_effective_policy(ctx)
    profile = get_user_profile_for(ctx)
    settings = sdb.get_risk_profile_settings()
    quiz = sdb.get_quiz_settings()
    return {
        "profiles": [{
            "key": k, "display_name": settings[k]["display_name"], "description": settings[k]["description"],
            "max_sector_pct": float(settings[k]["max_sector_pct"]), "max_issuer_pct": float(settings[k]["max_issuer_pct"]),
            "max_position_pct": float(settings[k]["max_position_pct"]),
            "max_candidate_pct_of_cash": float(settings[k]["max_candidate_pct_of_cash"]),
            "allocation": _bands(settings[k]["allocation"])} for k in RISK_PROFILES],
        "quiz": [{"id": str(q["id"]), "text": str(q["text"]),
                  "options": [{"key": str(o["key"]), "label": str(o["label"])} for o in q["options"]]} for q in quiz["questions"]],
        "default_emergency_reserve_amount": float(sdb.get_portfolio_settings()["default_emergency_reserve_amount"]),
        "effective_allocation": _bands(policy.target_allocation),
        "allocation_source": policy.allocation_source,
        "effective_max_sector_pct": float(policy.max_sector_pct),
        "effective_max_issuer_pct": float(policy.max_issuer_pct),
        "effective_max_position_pct": float(policy.max_position_pct),
        "effective_max_candidate_pct_of_cash": float(policy.max_candidate_pct_of_cash),
        "profile_version": int(profile.version or 1),
        "updated_at": profile.updated_at,
        "disclaimer_accepted_at": profile.disclaimer_accepted_at,
    }


def opportunity_context(ctx: RequestContext, ranked: list[dict]) -> dict:
    """Per-ticker portfolio fit (from the ranking, judged against the viewer's own book) and the 30-day qualification history, plus the
    viewer's own watchlist. Stored data only: no price lookups happen here."""
    require_context(ctx)
    from portfolio_agent.tools.opportunity_engine import get_opportunity_history
    from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for

    watch = sorted(load_watchlist_tickers_for(ctx))
    items = []
    for o in ranked:
        t = str(o["ticker"]).upper()
        imp = o.get("portfolio_impact") or {}
        h = get_opportunity_history(t, window_days=30)
        items.append({
            "ticker": t, "correlation": imp.get("correlation_with_portfolio"), "top_sector": imp.get("top_sector"),
            "top_sector_before_pct": imp.get("top_sector_before_pct"), "top_sector_after_pct": imp.get("top_sector_after_pct"),
            "beta_vs_spy": imp.get("beta_vs_spy"), "times_identified": int(h["times_identified"]),
            "first_identified_date": h["first_identified_date"], "first_composite_score": h["first_composite_score"],
            "current_composite_score": h["current_composite_score"], "score_change": h["score_change"]})
    return {"items": items, "watchlist": watch}
