"""Chat: sessions (owner-scoped), messages, and the streaming turn (SSE). Authentication runs first (router dependency)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, status
from slowapi import Limiter
from sse_starlette.sse import EventSourceResponse

from api import chat_service as svc
from api.errors import Conflict, NotFoundProblem, ProblemException
from api.pagination import Page, cursor_query, fingerprint, limit_query, paginate
from api.schemas.chat import MessageCreate, MessageOut, SessionCreate, SessionOut
from api.schemas.user_writes import Removed
from api.security.deps import make_ctx_dep
from api.security.rate_limit import CHAT_LIMIT, key_owner
from portfolio_agent.services.context import RequestContext
from portfolio_agent.tools import chat_db

MAX_SESSIONS = 200
MAX_MESSAGES_PER_SESSION = 200
_ACTIVE: dict[tuple[str, str], float] = {}      # (owner, session) -> start: one running turn at a time; an entry older than 10 min is stale
STALE_SECONDS = 600


class DailyBudgetExceeded(ProblemException):
    status = 429
    type_ = "urn:apex:problem:daily-budget"


def _out(s: dict) -> SessionOut:
    return SessionOut(id=s["id"], title=s["title"], tickers=list(s.get("tickers") or [])[:20], last_rec=s.get("last_rec") or None,
                      created_at=s.get("created_at"), updated_at=s.get("updated_at"))


def create_chat_router(limiter: Limiter) -> APIRouter:
    ctx_dep = make_ctx_dep("api:chat")
    router = APIRouter(prefix="/chat", tags=["chat"], dependencies=[Depends(ctx_dep)])

    @router.get("/sessions", response_model=Page[SessionOut])
    def sessions(request: Request, limit: int = limit_query(), cursor: str | None = cursor_query(), ctx: RequestContext = Depends(ctx_dep)):
        items = [_out(s) for s in chat_db.list_sessions(ctx, MAX_SESSIONS)]
        page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fingerprint("chat-sessions"))
        return Page[SessionOut](items=page, next_cursor=nxt, total=total)

    @router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
    def create(body: SessionCreate, ctx: RequestContext = Depends(ctx_dep)):
        if chat_db.count_sessions(ctx) >= MAX_SESSIONS:
            raise Conflict("You have too many conversations. Delete one first.")
        sid = chat_db.new_session(ctx, body.title or "New conversation")
        return _out(chat_db.get_session(ctx, sid))

    @router.delete("/sessions/{session_id}", response_model=Removed)
    def delete(session_id: str, ctx: RequestContext = Depends(ctx_dep)):
        chat_db.delete_session(ctx, session_id)                # NotFound / NotAuthorized -> the same 404
        return Removed(removed=1)

    @router.get("/sessions/{session_id}/messages", response_model=Page[MessageOut])
    def messages(session_id: str, request: Request, limit: int = limit_query(), cursor: str | None = cursor_query(),
                 ctx: RequestContext = Depends(ctx_dep)):
        rows = chat_db.get_messages(ctx, session_id)
        items = [MessageOut(id=r["id"], role=r["role"], type=r["msg_type"], content=r["content"], metadata=r["metadata"], created_at=r["created_at"])
                 for r in rows]
        page, nxt, total = paginate(items, limit=limit, cursor=cursor, secret=request.app.state.csrf_secret, fp=fingerprint("chat-msgs", session_id))
        return Page[MessageOut](items=page, next_cursor=nxt, total=total)

    @router.post("/sessions/{session_id}/messages", response_class=EventSourceResponse)
    @limiter.limit(CHAT_LIMIT, key_func=key_owner)
    async def post_message(request: Request, session_id: str, body: MessageCreate, ctx: RequestContext = Depends(ctx_dep)):
        sess = await asyncio.to_thread(chat_db.get_session, ctx, session_id)
        if sess is None:
            raise NotFoundProblem("Not found.")
        if await asyncio.to_thread(chat_db.count_messages, ctx, session_id) >= MAX_MESSAGES_PER_SESSION:
            raise Conflict("This conversation is full. Start a new one.")
        key = (ctx.actor, session_id)
        if time.monotonic() - _ACTIVE.get(key, -STALE_SECONDS) < STALE_SECONDS:
            raise Conflict("A reply is already being written for this conversation.")
        units, mode, tickers = await asyncio.to_thread(svc.cost_of, body.content, ctx)
        now = datetime.now(timezone.utc)
        limit = request.app.state.settings.llm_daily_call_limit
        if not await asyncio.to_thread(chat_db.consume_budget, ctx, units, limit, day=now.date().isoformat()):
            tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            raise DailyBudgetExceeded("Today's assistant budget is used up. It resets at midnight UTC.",
                                      headers={"Retry-After": str(max(1, int((tomorrow - now).total_seconds())))})
        _ACTIVE[key] = time.monotonic()

        async def gen():
            try:
                async for e in svc.run_turn(ctx, session_id, body.content, mode, tickers):
                    yield e
            finally:
                _ACTIVE.pop(key, None)

        return EventSourceResponse(gen(), headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    return router
