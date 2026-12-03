"""
The deterministic panel shown beside a chat prediction card (web/chat/rendering.py: render_action_permission_and_fit + render_position_view):
what THIS system's rules say about the ticker (clearance), how it fits the caller's own book, and the caller's own position next to the shared
forecast. Policy findings are computed in Python and never come from model text. Everything is the caller's OWN data (ctx / owner from the
session). Best-effort per block: a block that cannot be evaluated is reported as unavailable, never as "no restriction". Nothing is written
(the Streamlit page used evaluate_and_record_clearance, which wrote a policy row on every render; this read uses the pure evaluate_clearance).
"""

from __future__ import annotations

from portfolio_agent.services.context import RequestContext


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def build(ctx: RequestContext, ticker: str) -> dict:
    ticker = ticker.upper()
    out: dict = {"ticker": ticker, "permission": None, "permission_error": False, "fit": None, "position": None}
    try:
        from portfolio_agent.clearance import evaluate_clearance
        from portfolio_agent.tools.user_profile_db import get_user_profile_for
        d = evaluate_clearance(ticker, get_user_profile_for(ctx), owner_scope=f"user:{ctx.actor}", action="trade")
        out["permission"] = {"decision": str(d.decision)[:30], "memo": str(d.memo)[:1000]}
    except Exception:
        out["permission_error"] = True
    try:
        from portfolio_agent.services.account_service import NotAuthorized
        from portfolio_agent.tools.portfolio_assessment import build_portfolio_assessment
        try:
            pa = build_portfolio_assessment(ctx, ticker)
            out["fit"] = {"current_weight_pct": _num(pa.exposures.get("current_weight_pct")),
                          "sector_concentration_pct": _num(pa.exposures.get("sector_concentration_pct")), "as_of": str(pa.built_at)[:40]}
        except NotAuthorized:
            pass                                    # no portfolio: nothing to show, not an error
    except Exception:
        pass
    try:
        from portfolio_agent.tools.position_view import build_position_view
        v = build_position_view(ctx, ticker)
    except Exception:
        v = None
    if v:
        pos = v["position"]
        out["position"] = {
            "summary": str(v["summary"])[:1000], "forecast_direction": str(v["forecast"]["direction"])[:20],
            "shares": _num(pos.get("shares")), "weight_pct": _num(pos.get("weight_pct")), "cost_basis_total": _num(pos.get("cost_basis_total")),
            "unrealized_gain_pct": _num(pos.get("unrealized_gain_pct")),
            "limits": [{"name": str(l["name"])[:40], "limit_pct": _num(l.get("limit_pct")), "actual_pct": _num(l.get("actual_pct")),
                        "status": str(l["status"])[:10]} for l in v["limits"]][:5],
        }
    return out
