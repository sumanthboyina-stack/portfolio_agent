"""Portfolio data for the member: two accounts with holdings, cash, a goal and a few days of price history (e2e/portfolio.spec.ts)."""

from __future__ import annotations


def seed(owners: dict[str, str]) -> None:
    from portfolio_agent.services import account_service as acct_svc
    from portfolio_agent.services import investor_service
    from portfolio_agent.tools import holdings_db as repo
    from tests_api.seed import ctx_for, seed_position

    me = owners["member"]
    seed_position(me, "AAPL", 10, number="X12345678", name="Seed Brokerage", cost=100.0, price=110.0)
    seed_position(me, "MSFT", 5, number="X12345678", name="Seed Brokerage", cost=200.0, price=210.0)
    seed_position(me, "VTI", 20, number="R55550000", name="Seed Roth IRA", cost=50.0, price=55.0, atype="ROTH_IRA")
    ctx = ctx_for(me)
    for a in acct_svc.list_accounts_for(ctx):
        acct_svc.record_account_cash(ctx, a["account_id"], 1250.5, as_of_date="2026-12-01", detail="seed")
    try:
        investor_service.add_goal(ctx, goal_type="RETIREMENT", name="Seed retirement goal", target_amount=500000.0, target_date="2045-01-01")
    except Exception:  # a seed must never stop the dev stack
        pass
    rows = []
    for d, k in (("2026-11-26", 0.96), ("2026-11-28", 0.98), ("2026-11-30", 1.0), ("2026-12-01", 1.02)):
        for broker, num, t, sh, px, name in (("fidelity", "X12345678", "AAPL", 10, 110.0, "Seed Brokerage"), ("fidelity", "X12345678", "MSFT", 5, 210.0, "Seed Brokerage"),
                                             ("fidelity", "R55550000", "VTI", 20, 55.0, "Seed Roth IRA")):
            rows.append(repo.history_row(d, {"broker": broker, "account_number": num, "ticker": t, "account_name": name, "shares": sh,
                                             "cost_basis_total": sh * px * 0.9}, round(px * k, 2), "snapshot"))
    repo.insert_price_history(rows, replace=True)
