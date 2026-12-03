"""Admin: job control and the live log tail (SSE). Every route needs an enabled administrator (403 otherwise). The kind is an enum VALUE
validated by the request model; the log path comes from the job row only (job_service.log_path)."""

from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Depends, Query, Request, status
from slowapi import Limiter
from sse_starlette.sse import EventSourceResponse

from api.errors import Conflict, NotFoundProblem
from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.schemas.admin import JobCreate, JobOut, KindOut
from api.security.deps import make_admin_dep
from api.security.rate_limit import JOB_TRIGGER_LIMIT, key_owner
from portfolio_agent.services import job_service as js
from portfolio_agent.services.context import RequestContext
from portfolio_agent.tools import jobs_db as jdb

TERMINAL = ("succeeded", "failed", "cancelled")
MAX_LINE = 4000
CHUNK = 64 * 1024
MAX_STREAM_SECONDS = 2 * 60 * 60
POLL = 0.5


def _job(ctx: RequestContext, j: dict) -> JobOut:
    return JobOut(job_id=j["job_id"], kind=j["kind"], status=j["status"], requested_by_me=j["requested_by"] == ctx.actor,
                  created_at=j["created_at"], started_at=j["started_at"], finished_at=j["finished_at"], exit_code=j["exit_code"],
                  has_log=js.log_path(j) is not None, cancel_requested=bool(j["cancel_requested"]))


def create_admin_jobs_router(limiter: Limiter) -> APIRouter:
    admin = make_admin_dep("api:admin")
    router = APIRouter(prefix="/admin/jobs", tags=["admin-jobs"], dependencies=[Depends(admin)])

    @router.get("/kinds", response_model=list[KindOut])
    def kinds(ctx: RequestContext = Depends(admin)):
        return [KindOut(kind=s.kind.value, title=s.title, description=s.description) for s in js.kinds(ctx)]

    @router.post("", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
    @limiter.limit(JOB_TRIGGER_LIMIT, key_func=key_owner)
    def create(request: Request, body: JobCreate, ctx: RequestContext = Depends(admin)):
        try:
            return _job(ctx, js.enqueue(ctx, body.kind))
        except js.ActiveJob:
            raise Conflict("A job is already queued or running.") from None

    @router.get("", response_model=Page[JobOut])
    def list_(request: Request, limit: int = limit_query(), cursor: str | None = cursor_query(), ctx: RequestContext = Depends(admin)):
        items = [_job(ctx, j) for j in js.list_jobs(ctx, 500)]
        page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fingerprint("jobs"))
        return Page[JobOut](items=page, next_cursor=nxt, total=total)

    def _get(ctx: RequestContext, job_id: str) -> dict:
        try:
            return js.get(ctx, job_id)
        except js.JobNotFound:
            raise NotFoundProblem("Not found.") from None

    @router.get("/{job_id}", response_model=JobOut)
    def get(job_id: str, ctx: RequestContext = Depends(admin)):
        return _job(ctx, _get(ctx, job_id))

    @router.post("/{job_id}/cancel", response_model=JobOut)
    def cancel(job_id: str, ctx: RequestContext = Depends(admin)):
        try:
            return _job(ctx, js.cancel(ctx, job_id))
        except js.JobNotFound:
            raise NotFoundProblem("Not found.") from None

    @router.get("/{job_id}/log", response_class=EventSourceResponse)
    async def log(request: Request, job_id: str, from_start: bool = Query(False), ctx: RequestContext = Depends(admin)):
        job = _get(ctx, job_id)

        async def events():
            offset, started, buf = None, time.monotonic(), b""
            while time.monotonic() - started < MAX_STREAM_SECONDS:
                if await request.is_disconnected():
                    return
                job_now = jdb.get(job_id) or job
                path = js.log_path(job_now)                              # re-resolved from the row every pass, never cached from a client
                if path is not None:
                    size = path.stat().st_size
                    if offset is None:
                        offset = 0 if from_start else max(0, size - CHUNK)
                    if size < offset:
                        offset = 0
                    with open(path, "rb") as f:
                        f.seek(offset)
                        data = f.read(CHUNK)
                    offset += len(data)
                    buf += data
                    *lines, buf = buf.split(b"\n")
                    for ln in lines:
                        yield {"event": "log", "data": ln[:MAX_LINE].decode("utf-8", "replace")}
                    if data:
                        continue                                          # more may be waiting: read again before sleeping
                if job_now["status"] in TERMINAL and (path is None or offset >= path.stat().st_size):
                    if buf:
                        yield {"event": "log", "data": buf[:MAX_LINE].decode("utf-8", "replace")}
                    yield {"event": "end", "data": json.dumps({"status": job_now["status"], "exit_code": job_now["exit_code"]})}
                    return
                await asyncio.sleep(POLL)

        return EventSourceResponse(events(), headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    return router
