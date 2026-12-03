"""Dev seed for the admin pages (Schedule, Validation QA, Database): two fundamentals rows for the Database viewer and one FINISHED job in the
history. It never starts or queues a job (a queued row would disable the Schedule buttons and wake the worker), and it never runs a pipeline.
Deterministic and idempotent."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

JOB_ID = "ad" * 16  # 32 hex chars


def seed(owners: dict[str, str]) -> None:
    from portfolio_agent.tools import fundamentals_db, jobs_db

    today = date.today().isoformat()
    for ticker, score, growth in (("MSFT", 8, 14.2), ("AAPL", 6, 4.1)):
        fundamentals_db.upsert_fundamentals(
            ticker, today, filing_type="10-K", filing_date=today, revenue_growth_yoy_pct=growth, net_margin=24.5, fcf=7.5e10,
            debt_to_equity=0.6, fundamental_score=score, key_strengths=["Dev seed strength"], key_risks=["Dev seed risk"],
            summary="Dev seed fundamentals.", model_name="dev-model", model_provider="dev")

    started = datetime.now(timezone.utc) - timedelta(hours=3)
    with jobs_db._db() as c:
        c.execute(
            "INSERT OR IGNORE INTO jobs (job_id, kind, status, requested_by, created_at, started_at, finished_at, exit_code) "
            "VALUES (?, 'morning', 'succeeded', ?, ?, ?, ?, 0)",
            (JOB_ID, owners["admin"], started.isoformat(), started.isoformat(), (started + timedelta(minutes=11)).isoformat()))
        c.commit()
