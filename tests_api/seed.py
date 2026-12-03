"""Seed helpers for read-endpoint tests: two real owners with their own portfolios, accounts and positions."""
from __future__ import annotations

from portfolio_agent.services import account_service as acct_svc
from portfolio_agent.services.context import RequestContext, _mint_identity_for_tests
from portfolio_agent.tools import holdings_db as repo


def ctx_for(owner: str) -> RequestContext:
    """A verified-looking context for `owner` (test-only mint), with a portfolio row so services accept it."""
    ctx = RequestContext(identity=_mint_identity_for_tests(owner), source="test")
    with repo.unit_of_work() as conn:
        conn.execute("INSERT OR IGNORE INTO portfolios (owner) VALUES (?)", (owner,))
    return ctx


def seed_position(owner: str, ticker: str, shares: float, *, broker: str = "fidelity", number: str = "X12345678",
                  name: str = "Brokerage", cost: float = 100.0, price: float | None = 110.0, atype: str = "TAXABLE") -> dict:
    ctx = ctx_for(owner)
    acct = acct_svc.find_account(ctx, broker, number) or acct_svc.create_account(
        ctx, broker=broker, account_number=number, display_name=name, account_type=atype)
    pos = {"ticker": ticker, "shares": shares, "avg_cost": cost, "cost_basis_total": shares * cost,
           "account_name": name, "account_number": number, "account_type": atype, "description": f"{ticker} Inc"}
    if price is not None:
        pos.update(current_price=price, current_value=round(shares * price, 2))
    out = acct_svc.add_position(ctx, acct["account_id"], pos, as_of_date="2026-12-01")
    return {"account_id": acct["account_id"], **out}


def login_as(app, client, owner: str, *, role: str = "member") -> None:
    """Give `client` a real server-side session for `owner` (the IdP leg is covered in test_auth.py)."""
    from api.security.sessions import SESSION_COOKIE
    from portfolio_agent.tools import auth_users_db

    user = auth_users_db.invite_user(f"{owner}@example.test", owner=owner, role=role)
    raw = app.state.sessions.create(user, subject=f"sub-{owner}", display_name=owner, user_agent="pytest")
    client.cookies.set(SESSION_COOKIE, raw, domain="testserver.local", path="/")


def init_shared_schema() -> None:
    """Create the pipeline-owned tables the read views query (a fresh test DB has none; production always does).
    pipeline_runs is created by hand: progress_tracker binds its DB path at import, i.e. the REAL data/portfolio.db."""
    from portfolio_agent.events import db as events_db
    from portfolio_agent.tools import fundamentals_db, news_db, prediction_db, research_db, universe_db
    from portfolio_agent.tools.db import db_conn

    for mod in (prediction_db, events_db, universe_db, fundamentals_db, news_db, research_db):
        with mod._db():
            pass
    with db_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS pipeline_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT UNIQUE NOT NULL,
                     job_type TEXT NOT NULL, pid INTEGER, log_file TEXT, started_at TEXT NOT NULL, finished_at TEXT,
                     status TEXT DEFAULT 'running', total_tickers INTEGER DEFAULT 0, trigger_source TEXT DEFAULT 'cli')""")
        c.commit()
