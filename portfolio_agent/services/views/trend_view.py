"""Portfolio value / gain / return series for one owner (the Portfolio page's Performance section), with no network call.

Same inputs and filters as the Streamlit page (scope, security type, period); the maths is performance_view.build_trend_series. Benchmark
index comparison needs live market data and is deliberately NOT part of this read.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from portfolio_agent.services import account_service as acct_svc
from portfolio_agent.services.context import RequestContext
from portfolio_agent.services.views.ledger_view import transactions_view
from portfolio_agent.services.views.performance_view import build_trend_series
from portfolio_agent.services.views.portfolio_view import is_fund

PERIOD_DAYS = {"1M": 30, "3M": 90, "6M": 182, "1Y": 365, "All": None}
SECURITY_TYPES = ("all", "stocks", "funds")


def _key(broker, number) -> tuple[str, str]:
    return ((broker or "").strip().lower(), (number or "").strip())


def load_trend(ctx: RequestContext, *, scope: str = "all", period: str = "3M", security_type: str = "all") -> dict:
    """`scope` is "all" or an account id of THIS owner (the caller has already checked ownership)."""
    accounts = acct_svc.list_accounts_for(ctx, include_archived=True)
    scoped_accounts = [a for a in accounts if scope == "all" or str(a["account_id"]) == scope]
    keys = {_key(a["broker"], a["account_number"]) for a in scoped_accounts}
    history = [r for r in acct_svc.get_price_history_for(ctx) if _key(r.get("broker"), r.get("account_number")) in keys]
    holdings = [h.to_dict() if hasattr(h, "to_dict") else dict(h) for h in acct_svc.list_holdings_for(ctx)]
    held = [h for h in holdings if scope == "all" or str(h["account_id"]) == scope]
    kind = {h["ticker"]: ("fund" if is_fund(h) else "stock") for h in held}

    def _ok(t: str) -> bool:
        return security_type == "all" or (security_type == "stocks") == (kind.get(t, "stock") == "stock")

    rows = [r for r in history if _ok(r["ticker"])]
    dates = sorted({r["date"] for r in rows})
    empty = {"has_history": bool(history), "dates": [], "value": [], "cost": [], "gain_abs": [], "gain_pct": [], "recorded_change_pct": [],
             "investment_return_pct": [], "estimated_dates": [], "return_method": "", "return_intervals": 0, "return_start_date": None,
             "return_end_date": None, "ledger_cash": 0.0, "ledger_cash_coverage": 0, "ledger_fees": 0.0, "window_start": None, "window_end": None}
    if not dates:
        return empty
    end = dates[-1]
    days = PERIOD_DAYS[period]
    cutoff = (datetime.fromisoformat(end) - timedelta(days=days)).date().isoformat() if days else dates[0]
    rows = [r for r in rows if r["date"] >= cutoff]

    ledger_accounts: dict[tuple[str, str], dict] = {}
    txns: list[dict] = []
    include_cash = security_type == "all"
    for a in scoped_accounts:
        if a.get("holdings_source") != "ledger":
            continue
        k = _key(a["broker"], a["account_number"])
        ledger_accounts[k] = {"ledger_start_date": a.get("ledger_start_date"), "include_cash": include_cash}
        if include_cash:
            txns += [{**t, "broker": k[0], "account_number": k[1]} for t in transactions_view(ctx, a["account_id"], show_voided=False)]
    s = build_trend_series(rows, ledger_accounts=ledger_accounts, transactions=txns)
    if not s["dates"]:
        return empty
    return {
        "has_history": True, "dates": s["dates"], "value": s["value"], "cost": s["cost"], "gain_abs": s["gain_abs"], "gain_pct": s["gain_pct"],
        "recorded_change_pct": s["recorded_change_pct"], "investment_return_pct": s["investment_return_pct"],
        "estimated_dates": s["estimated_dates"], "return_method": s["return_method"], "return_intervals": s["return_intervals"],
        "return_start_date": s["return_start_date"], "return_end_date": s["return_end_date"],
        "ledger_cash": s["ledger_cash"][-1] if s["ledger_cash"] else 0.0, "ledger_cash_coverage": s["ledger_cash_coverage"],
        "ledger_fees": s["ledger_fees"], "window_start": s["dates"][0], "window_end": s["dates"][-1],
    }
