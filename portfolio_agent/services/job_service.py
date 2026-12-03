"""Admin-only job control. The caller must be an enabled administrator (investor_service.require_admin); the owner is the ctx actor."""
from __future__ import annotations

import os
from pathlib import Path

from portfolio_agent.services.context import RequestContext, require_context
from portfolio_agent.services.investor_service import require_admin
from portfolio_agent.services.job_kinds import SPECS, KindSpec, spec_for
from portfolio_agent.tools import jobs_db as jdb
from portfolio_agent.tools.jobs_db import ActiveJob  # noqa: F401  (re-exported)
from portfolio_agent.tools.holdings_db import record_audit_event


class JobNotFound(LookupError):
    pass


def kinds(ctx: RequestContext) -> list[KindSpec]:
    require_admin(ctx)
    return list(SPECS.values())


def enqueue(ctx: RequestContext, kind: str) -> dict:
    require_admin(ctx)
    spec = spec_for(kind)                                   # ValueError for anything not an enum value
    job = jdb.enqueue(spec.kind.value, ctx.actor)           # ActiveJob if one is already queued/running
    record_audit_event(actor=ctx.actor, source=ctx.source, request_id=ctx.request_id, operation="enqueue_job",
                       after={"job_id": job["job_id"], "kind": spec.kind.value})
    return job


def get(ctx: RequestContext, job_id: str) -> dict:
    require_admin(ctx)
    job = jdb.get(job_id)
    if job is None:
        raise JobNotFound(job_id[:40])
    return job


def list_jobs(ctx: RequestContext, limit: int = 200) -> list[dict]:
    require_admin(ctx)
    return jdb.list_jobs(limit)


def cancel(ctx: RequestContext, job_id: str) -> dict:
    require_admin(ctx)
    job = jdb.request_cancel(job_id) if jdb.get(job_id) else None
    if job is None:
        raise JobNotFound(job_id[:40])
    record_audit_event(actor=ctx.actor, source=ctx.source, request_id=ctx.request_id, operation="cancel_job", after={"job_id": job_id})
    return job


def log_path(job: dict) -> Path | None:
    """The job's log file, resolved from the ROW only and proven to be a regular file directly under logs/ (requirement 20): the name must match
    the fixed pattern, the resolved path must stay inside the resolved logs directory, and symlinks are refused. None if there is no (safe) log."""
    name = job.get("log_name")
    if not name or not jdb.LOG_NAME_RE.match(name):
        return None
    base = jdb.logs_dir().resolve()
    p = base / name
    if p.is_symlink():
        return None
    try:
        r = p.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if r.parent != base or not r.is_file():
        return None
    return r
