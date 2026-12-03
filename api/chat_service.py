"""
One chat turn as an async generator of SSE events (replaces the Streamlit page's thread + queue.Queue loop).

    plan | step | token | prediction | done | error

Everything the model can reach is read-only (portfolio_agent.chat.tools): owner and ctx come from the verified session, never from model output.
A predict turn stores a PRIVATE forecast for this owner only (never shared history). Blocking work runs in worker threads. Errors reach the
client as a fixed message; the exception goes to the server log only.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from datetime import date

from portfolio_agent.services.context import RequestContext
from portfolio_agent.tools import chat_db

log = logging.getLogger("api.chat")
MAX_PREDICT_TICKERS = 3
PREDICT_COST = 5          # an analyst-panel turn spends this many units of the daily budget; a chat turn spends 1
CHAT_COST = 1
GENERIC_ERROR = "The assistant could not complete this request. Please try again."
STEP_KINDS = {"info": "info", "tool": "tool", "result": "result", "warn": "warn"}


def ev(name: str, **data) -> dict:
    return {"event": name, "data": json.dumps(data, default=str)}


def history_from(rows: list[dict]) -> list[dict]:
    from portfolio_agent.chat.orchestration import _build_chat_history
    return _build_chat_history([{"role": r["role"], "content": r["content"], "type": r["msg_type"], "metadata": r["metadata"]} for r in rows])


def plan_view(plan: dict) -> dict:
    wd = plan.get("weight_data") or {}
    return {"ticker": plan["ticker"], "gaps": list(plan.get("gaps", [])),
            "sources": [{"icon": s["icon"], "label": s["label"], "detail": str(s["detail"])[:300], "live": bool(s["live"])} for s in plan["sources"]],
            "weights": wd.get("weights") if isinstance(wd, dict) else None,
            "regime": wd.get("regime") if isinstance(wd, dict) else None}


def cost_of(text: str, ctx: RequestContext) -> tuple[int, str, list[str]]:
    """Route a message (predict vs chat) and price it, before anything is spent. Returns (units, mode, tickers)."""
    from portfolio_agent.chat.routing import route_message
    from portfolio_agent.chat.tickers import extract_tickers, known_tickers
    tickers = extract_tickers(text, known_tickers(ctx))
    route = route_message(text, tickers, ())
    if route.mode == "predict":
        t = list(route.tickers)[:MAX_PREDICT_TICKERS]
        return PREDICT_COST * max(1, len(t)), "predict", t
    return CHAT_COST, "chat", list(route.tickers)


def _save_prediction(ctx: RequestContext, ticker: str, pred: dict, model_label: str | None, provider: str | None) -> dict:
    """Blocking. The same save path as the Streamlit page: caps -> one private forecast row per scheduled horizon."""
    from portfolio_agent.tools.forecast_writer import GUARDRAIL_VERSION, ForecastProvenance, write_private_forecast
    from portfolio_agent.tools.prediction_db import SHARED_SCOPES, get_scheduled_horizons, get_today_horizons
    from portfolio_agent.tools.research_db import get_stored_research
    from portfolio_agent.tools.yfinance_tools import get_close
    from portfolio_agent.chat.orchestration import apply_conviction_guardrails_to_horizons

    today = date.today()
    res = get_stored_research(ticker) or {}
    for k, src in (("pt_mean", "price_target_avg"), ("pt_median", "price_target_median"), ("pt_high", "price_target_high"),
                   ("pt_low", "price_target_low"), ("pt_num_analysts", "num_analysts"), ("pt_current_price", "current_price")):
        pred.setdefault(k, res.get(src))
    apply_conviction_guardrails_to_horizons(ticker, pred.get("horizons") or [], today)
    sched = get_scheduled_horizons(today) or [5]
    done = get_today_horizons(ticker, today.isoformat(), scopes=SHARED_SCOPES)
    try:
        start_price = get_close(ticker, today.isoformat())
    except Exception:
        start_price = None
    by_days = {h.get("horizon_days"): h for h in (pred.get("horizons") or []) if isinstance(h, dict) and h.get("horizon_days")}
    common = dict(
        ticker=ticker, prediction=pred.get("prediction", "NEUTRAL"), recommendation=pred.get("recommendation", "HOLD"),
        confidence=pred.get("confidence"), target_price=pred.get("target_price"), fundamental_score=pred.get("fundamental_score"),
        research_score=pred.get("research_score"), macro_score=pred.get("macro_score"), news_score=pred.get("news_score"),
        composite_score=pred.get("composite_score"), reasoning=pred.get("reasoning", ""), panel_summary=pred.get("panel_summary", {}),
        data_sources=pred.get("data_sources", []), model_name=model_label, model_provider=provider,
        pt_mean=pred.get("pt_mean"), pt_median=pred.get("pt_median"), pt_high=pred.get("pt_high"), pt_low=pred.get("pt_low"),
        pt_num_analysts=pred.get("pt_num_analysts"), pt_current_price=pred.get("pt_current_price"),
    )
    first, saved = None, 0
    for days in sched:
        if days in done:
            continue
        hd = by_days.get(days, {})
        dist = hd.get("distribution") or {}
        r = write_private_forecast(
            ctx.actor,
            ForecastProvenance(origin="chat.ticker_prediction", model_used=f"{provider}:{model_label}", guardrail_version=GUARDRAIL_VERSION),
            **common, horizon_days=days, predicted_direction=hd.get("predicted_direction"),
            predicted_return_low=hd.get("predicted_return_low"), predicted_return_high=hd.get("predicted_return_high"),
            conviction_score=hd.get("conviction_score"), raw_conviction_score=hd.get("raw_conviction_score"),
            guardrail_flags=hd.get("guardrail_flags"), reasoning_text=hd.get("reasoning_text") or pred.get("reasoning", ""),
            start_price=start_price, p_strong_down=dist.get("strong_down"), p_moderate_down=dist.get("moderate_down"),
            p_flat=dist.get("flat"), p_moderate_up=dist.get("moderate_up"), p_strong_up=dist.get("strong_up"))
        first = first or r
        saved += 1 if r.get("saved") else 0
    return {"saved": saved, "changed_from": (first or {}).get("previous") if (first or {}).get("changed") else None}


async def _chat_events(ctx, sid, text, tickers, history) -> AsyncIterator[dict]:
    from portfolio_agent.chat.orchestration import chat_agent_run
    from portfolio_agent.chat.stream import iter_events
    answer, digests, model, failed = "", [], None, False
    async for kind, val in iter_events(lambda q: chat_agent_run(tickers, text, history, q, ctx.actor, ctx)):
        if kind in STEP_KINDS:
            yield ev("step", kind=STEP_KINDS[kind], text=str(val)[:400])
        elif kind == "delta":
            yield ev("token", text=str(val))
        elif kind == "reset":
            yield ev("token", reset=True)
        elif kind == "text":
            answer = str(val)
        elif kind == "digests":
            digests = val
        elif kind == "model_used":
            model = val[0]
        elif kind == "error":
            log.warning("chat turn failed: %s", str(val)[:200])
            failed = True
    if failed or not answer:
        yield ev("error", message=GENERIC_ERROR)
        return
    meta = {"tool_digests": digests} if digests else {}
    mid = await asyncio.to_thread(chat_db.add_message, ctx, sid, "assistant", answer, "text", meta)
    yield ev("done", message_id=mid, content=answer, model=model, mode="chat")


async def _predict_events(ctx, sid, text, tickers) -> AsyncIterator[dict]:
    from portfolio_agent.chat.orchestration import _extract_json, apex_run
    from portfolio_agent.chat.plan import _build_plan
    from portfolio_agent.chat.stream import iter_events
    from portfolio_agent.tools.prediction_db import SHARED_SCOPES

    last_id, seen = None, []
    for ticker in tickers:
        ticker = ticker.upper()
        plan = await asyncio.to_thread(_build_plan, ticker, SHARED_SCOPES)
        yield ev("plan", **plan_view(plan))
        if plan["gaps"]:
            from portfolio_agent.tools.reasoning_tools import fill_data_gaps
            yield ev("step", kind="info", text=f"Running live agents for: {', '.join(plan['gaps'])}")
            try:
                _, ran = await asyncio.to_thread(fill_data_gaps, ticker, {"data_gaps": plan["gaps"]})
                for a in ran:
                    yield ev("step", kind="result", text=f"{a.title()} agent completed")
            except Exception as exc:
                log.warning("gap fill failed for %s: %s", ticker, type(exc).__name__)
                yield ev("step", kind="warn", text="Could not fill every data gap; continuing with what is stored.")
        started = time.time()
        deliberation, raw, model_label, provider, failed = "", "", None, None, False
        async for kind, val in iter_events(lambda q, t=ticker: apex_run(t, text, q, ctx.actor)):
            if kind in STEP_KINDS:
                yield ev("step", kind=STEP_KINDS[kind], text=str(val)[:400])
            elif kind == "text":
                deliberation += str(val)
                yield ev("token", text=str(val))
            elif kind == "model_used":
                model_label, provider = val
            elif kind == "error":
                log.warning("apex turn failed: %s", str(val)[:200])
                failed = True
            elif kind == "done":
                raw = str(val)
        if failed:
            yield ev("error", message=GENERIC_ERROR)
            return
        pred = _extract_json(raw) or _extract_json(deliberation)
        elapsed = round(time.time() - started, 1)
        if pred:
            pred["ticker"] = ticker
            saved = await asyncio.to_thread(_save_prediction, ctx, ticker, pred, model_label, provider)
            await asyncio.to_thread(chat_db.touch_session, ctx, sid, list(dict.fromkeys(seen + [ticker])), str(pred.get("recommendation", ""))[:40])
            seen.append(ticker)
            last_id = await asyncio.to_thread(chat_db.add_message, ctx, sid, "assistant", str(pred.get("reasoning") or "Prediction generated.")[:20000],
                                              "prediction", {**pred, "elapsed": elapsed})
            yield ev("prediction", ticker=ticker, elapsed=elapsed, model=model_label, prediction=pred, **saved)
        else:
            content = (deliberation or raw or "Analysis completed.")[:20000]
            last_id = await asyncio.to_thread(chat_db.add_message, ctx, sid, "assistant", content, "text", {})
            yield ev("token", text="")
    yield ev("done", message_id=last_id, mode="predict")


async def run_turn(ctx: RequestContext, session_id: str, text: str, mode: str, tickers: list[str]) -> AsyncIterator[dict]:
    """The user message is stored first (as the Streamlit page does); the assistant reply is stored when the turn completes."""
    sid = session_id
    try:
        prior = await asyncio.to_thread(chat_db.get_messages, ctx, session_id)
        await asyncio.to_thread(chat_db.add_message, ctx, session_id, "user", text)
        if not prior:
            await asyncio.to_thread(chat_db.rename_session, ctx, session_id, text[:60])
        if mode == "predict" and tickers:
            async for e in _predict_events(ctx, sid, text, tickers):
                yield e
        else:
            async for e in _chat_events(ctx, sid, text, tickers, history_from(prior)):
                yield e
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.exception("chat turn crashed (%s)", type(exc).__name__)
        yield ev("error", message=GENERIC_ERROR)
