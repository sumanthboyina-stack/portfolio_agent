"""
Read-only compliance labelling for a ticker, for one owner: may THIS owner act on it right now? Shared by the chat engine tools and
the API's opportunities endpoint. No Streamlit/FastAPI imports (core never depends on a UI layer).
"""

from __future__ import annotations

from datetime import date


def compliance_label(owner: str, ticker: str, *, side: str | None = None) -> dict:
    """
    Read-only: may THIS owner act on this ticker right now? Uses clearance.evaluate_clearance (restricted list, blackout windows,
    approvals) and NEVER the recording variant. The legacy single blackout window on the profile is checked with the pure date
    helper instead of letting evaluate_clearance migrate it into the blackout table (that would be a write).
    {"ticker", "status" (ALLOWED_BY_RULES | BLOCKED | PENDING_APPROVAL | UNKNOWN), "cleared", "reason", "reason_codes"}
    """
    from dataclasses import is_dataclass, replace
    from portfolio_agent import clearance as cl
    from portfolio_agent.domain import UserProfile
    from portfolio_agent.tools.user_profile_db import get_user_profile_by_owner

    t = ticker.upper()
    try:
        profile = get_user_profile_by_owner(owner) or UserProfile()
        legacy = (getattr(profile, "blackout_start", None), getattr(profile, "blackout_end", None))
        safe = replace(profile, blackout_start=None, blackout_end=None) if is_dataclass(profile) else profile
        d = cl.evaluate_clearance(t, safe, side=side, owner_scope=f"user:{owner}")
        status, reason = d.decision, d.reason
        codes = list(d.evidence_refs.get("reason_codes") or [])
        if status in (cl.DECISION_ALLOWED, cl.DECISION_PENDING_APPROVAL) and any(legacy):
            try:
                if cl.is_in_blackout(date.today(), *legacy):             # a blackout outranks "approval pending"
                    status, reason = cl.DECISION_BLOCKED, "inside your profile's blackout window"
                    codes.append(cl.RC_BLACKOUT_ACTIVE)
            except ValueError:
                status, reason = cl.DECISION_UNKNOWN, "your profile's blackout dates could not be read"
        return _label(t, status, reason, codes)
    except Exception as exc:                      # unknown is never "cleared"
        return _label(t, "UNKNOWN", f"could not be checked ({type(exc).__name__})", [])


def _label(ticker: str, status: str, reason, codes: list) -> dict:
    """Three outcomes: ALLOWED_BY_RULES (actionable), PENDING_APPROVAL (shown, but NOT actionable until the owner's own pre-clearance
    approval exists), and BLOCKED / UNKNOWN (withheld: restricted list, blackout, or a check that could not be completed)."""
    return {"ticker": ticker, "status": status, "cleared": status == "ALLOWED_BY_RULES", "needs_approval": status == "PENDING_APPROVAL",
            "withhold": status not in ("ALLOWED_BY_RULES", "PENDING_APPROVAL"), "reason": reason, "reason_codes": codes}


def _compliance_field(label: dict) -> dict:
    out = {"status": label["status"], "actionable": label["cleared"]}
    if label["needs_approval"]:
        out["note"] = "Not actionable yet: your own rules need a pre-clearance approval for this ticker before any trade."
    return out


def _withheld(label: dict) -> dict:
    return {"ticker": label["ticker"], "status": label["status"], "reason": label["reason"],
            "note": "Labelled, not suggested: no new trade in this ticker is currently permitted by your own rules."}
