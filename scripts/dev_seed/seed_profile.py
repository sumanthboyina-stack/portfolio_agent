"""Dev seed for the Opportunity Engine, Restricted List and Profile flows: one scored opportunity, two screener signals, a restricted ticker for
the member, a pipeline-skip row (admin config), and one goal. Deterministic and idempotent."""
from __future__ import annotations

import json


def seed(owners: dict[str, str]) -> None:
    from portfolio_agent.events import db as events_db
    from portfolio_agent.services.context import RequestContext, _mint_identity_for_tests
    from portfolio_agent.services import investor_service
    from portfolio_agent.tools import fundamentals_db, news_db, prediction_db, research_db, restricted_list_db, universe_db

    for mod in (prediction_db, events_db, universe_db, fundamentals_db, news_db, research_db):
        with mod._db():
            pass

    with prediction_db._db() as c:
        if not c.execute("SELECT 1 FROM predictions WHERE ticker = 'NVDA' AND trigger_type = 'trending_opportunity'").fetchone():
            c.execute(
                """INSERT INTO predictions (ticker, created_at, prediction, recommendation, horizon_days, as_of_date, scope, confidence,
                   composite_score, conviction_score, trigger_type, prediction_role, reasoning)
                   VALUES ('NVDA', datetime('now'), 'up', 'BUY', 21, date('now'), 'shared_market', 8, 7.2, 8, 'trending_opportunity', 'champion',
                           'Dev seed: strong fundamentals and momentum.')""")
            c.commit()

    universe_db.insert_signals([
        {"ticker": "AMD", "tier": "extended", "score": 4, "signals_json": json.dumps(["vol_spike:3.1x", "gap:4.2%"])},
        {"ticker": "SMCI", "tier": "broad", "score": 2, "signals_json": json.dumps(["momentum:1.2"])},
    ])
    universe_db.upsert_batch([{"ticker": "AMD", "tier": "extended"}, {"ticker": "SMCI", "tier": "broad"}])

    member = owners["member"]
    restricted_list_db.add_restricted("TSLA", "Dev seed: insider window", member)
    restricted_list_db.add_pipeline_skip("IVV", ["news", "research"], "Dev seed: ETF without fundamentals")

    ctx = RequestContext(identity=_mint_identity_for_tests(member), source="dev-seed")
    if not any(g["name"] == "Down payment" for g in investor_service.list_goals(ctx)):
        investor_service.add_goal(ctx, goal_type="HOUSE", name="Down payment", target_amount=50000)
