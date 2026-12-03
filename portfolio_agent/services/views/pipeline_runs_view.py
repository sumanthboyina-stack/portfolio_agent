"""
Pipeline run history reads for the admin Schedule page: pipeline_runs / pipeline_phase_progress and
the metrics_rolling coverage by date. Shared system data (not owner-scoped) -- the callers are
admin-only. Read-only; every function degrades to an empty result when the DB is missing/unreadable.
"""

from __future__ import annotations

from portfolio_agent.tools import db as _dbmod
from portfolio_agent.tools.db import db_conn


def load_run(run_id: str) -> dict | None:
    """One run plus its phase rows ({'run': {...}, 'phases': {phase: {...}}}), or None if not found."""
    if not _dbmod.DB_PATH.exists():
        return None
    try:
        with db_conn() as conn:
            run = conn.execute("SELECT * FROM pipeline_runs WHERE run_id = ?", (run_id,)).fetchone()
            if run is None:
                return None
            phases = conn.execute("SELECT * FROM pipeline_phase_progress WHERE run_id = ?", (run_id,)).fetchall()
            return {"run": dict(run), "phases": {p["phase"]: dict(p) for p in phases}}
    except Exception:
        return None


def recent_runs(limit: int = 40) -> list[dict]:
    """Recent pipeline runs, newest first, each with a 'phases' dict."""
    limit = max(1, min(int(limit), 200))
    if not _dbmod.DB_PATH.exists():
        return []
    try:
        with db_conn() as conn:
            rows = conn.execute("SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            result = []
            for row in rows:
                rd = dict(row)
                phases = conn.execute("SELECT * FROM pipeline_phase_progress WHERE run_id = ?", (rd["run_id"],)).fetchall()
                rd["phases"] = {p["phase"]: dict(p) for p in phases}
                result.append(rd)
            return result
    except Exception:
        return []


def last_run_per_job_type() -> dict[str, dict]:
    """{job_type: {job_type, started_at, finished_at, status}} for each job type's most recent run."""
    out: dict[str, dict] = {}
    try:
        with db_conn() as c:
            rows = c.execute("""
                SELECT p.job_type, p.started_at, p.finished_at, p.status
                FROM pipeline_runs p
                JOIN (SELECT job_type, MAX(started_at) mx FROM pipeline_runs GROUP BY job_type) m
                  ON p.job_type=m.job_type AND p.started_at=m.mx
            """).fetchall()
            for r in rows:
                out[r[0]] = dict(r)
    except Exception:
        pass
    return out


def metrics_prediction_counts_by_date() -> dict[str, dict[int, int]]:
    """metric_date -> {horizon_days: num_predictions} for the 90-day lookback (latest bucket-edges version only)."""
    out: dict[str, dict[int, int]] = {}
    try:
        with db_conn() as c:
            rows = c.execute("""
                SELECT metric_date, horizon_days, num_predictions
                FROM metrics_rolling WHERE lookback_days=90 AND bucket_edges_version = (
                    SELECT MAX(m2.bucket_edges_version) FROM metrics_rolling m2 WHERE m2.metric_date = metrics_rolling.metric_date
                    AND m2.horizon_days = metrics_rolling.horizon_days AND m2.segment = metrics_rolling.segment
                    AND m2.lookback_days = metrics_rolling.lookback_days)
            """).fetchall()
            for r in rows:
                out.setdefault(r[0], {})[r[1]] = r[2]
    except Exception:
        pass
    return out
