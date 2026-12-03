"""Phase 6: chat sessions (owner isolation), the streaming turn (SSE), caps, rate limit, daily budget, read-only tool guarantee."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from api.main import create_app
from tests_api.conftest import _client, csrf_headers, make_settings
from tests_api.seed import init_shared_schema, login_as

P = "/api/v1/chat"
FLASH = [("f1", "groq", "Flash-One")]
ANALYST = [("a1", "openai", "Analyst-One")]
REASONING = [("r1", "anthropic", "Reasoner")]


def sse(resp) -> list[tuple[str, dict]]:
    out, name = [], None
    for line in resp.text.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name:
            out.append((name, json.loads(line.split(":", 1)[1])))
            name = None
    return out


@pytest.fixture
def llm(monkeypatch):
    """A scripted model: no network. `st.tool_calls` are issued one per round, then the answer; `st.fail` raises."""
    import litellm
    import portfolio_agent._models as models_mod
    from portfolio_agent.chat import orchestration as orch
    import portfolio_agent.tools.apex_dual_run as adr
    adr._OUT_OF_CREDIT.clear()
    st = SimpleNamespace(calls=0, executed=[], tool_calls=[], answer="Your book is fine.", fail=None, owners=[])
    monkeypatch.setattr(models_mod, "FAILOVER_CHAINS", {"flash": FLASH, "analyst": ANALYST, "reasoning": REASONING})

    async def fake(model, messages, **kw):
        st.calls += 1
        if st.fail:
            raise Exception(st.fail)
        rounds = sum(1 for m in messages if m.get("role") == "tool")
        if "tools" in kw and rounds < len(st.tool_calls):
            name, args = st.tool_calls[rounds]
            tc = SimpleNamespace(id=f"t{rounds}", function=SimpleNamespace(name=name, arguments=args))
            msg = SimpleNamespace(tool_calls=[tc], content="")
        else:
            msg = SimpleNamespace(tool_calls=None, content=st.answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    monkeypatch.setattr(litellm, "acompletion", fake)

    def fake_exec(name, args, owner=None, **kw):
        st.executed.append(name)
        st.owners.append(owner)
        return json.dumps({"as_of": "2026-12-01", "ok": True})
    monkeypatch.setattr(orch, "_execute_chat_tool", fake_exec)
    yield st
    adr._OUT_OF_CREDIT.clear()


@pytest.fixture
def two(app, llm):
    init_shared_schema()
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def mk(c) -> str:
    r = c.post(P + "/sessions", json={}, headers=csrf_headers(c))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def say(c, sid, text, **kw):
    return c.post(f"{P}/sessions/{sid}/messages", json={"content": text}, headers=csrf_headers(c), **kw)


# ── sessions: owner isolation ────────────────────────────────────────────────
def test_sessions_are_per_owner_and_a_foreign_id_is_a_404(two):
    a, b = two
    sid = mk(a)
    assert [s["id"] for s in a.get(P + "/sessions").json()["items"]] == [sid]
    assert b.get(P + "/sessions").json()["items"] == []
    hb = csrf_headers(b)
    assert b.get(f"{P}/sessions/{sid}/messages").status_code == 404
    assert b.delete(f"{P}/sessions/{sid}", headers=hb).status_code == 404
    assert say(b, sid, "hello there").status_code == 404
    assert b.get(f"{P}/sessions/nope/messages").status_code == 404
    assert a.get(f"{P}/sessions/{sid}/messages").json()["total"] == 0          # bob's attempts wrote nothing
    assert a.delete(f"{P}/sessions/{sid}", headers=csrf_headers(a)).json()["removed"] == 1
    assert a.get(P + "/sessions").json()["items"] == []


def test_session_create_validation_and_cap(two, monkeypatch):
    a, _ = two
    h = csrf_headers(a)
    assert a.post(P + "/sessions", json={"owner": "x"}, headers=h).status_code == 422
    assert a.post(P + "/sessions", json={"title": "x" * 201}, headers=h).status_code == 422
    import api.routers.chat as chat_router
    mk(a)
    monkeypatch.setattr(chat_router, "MAX_SESSIONS", 1)
    assert a.post(P + "/sessions", json={}, headers=h).status_code == 409
    assert a.get(P + "/sessions").json()["total"] == 1


def test_unauthenticated_and_csrf(app, two):
    anon = _client(app)
    assert anon.get(P + "/sessions").status_code == 401
    assert anon.post(P + "/sessions", json={}, headers=csrf_headers(anon)).status_code == 401
    assert anon.post(f"{P}/sessions/x/messages", json={"content": "hi"}, headers=csrf_headers(anon)).status_code == 401
    a, _ = two
    sid = mk(a)
    assert a.post(f"{P}/sessions/{sid}/messages", json={"content": "hi"}).status_code == 403    # no CSRF


# ── the streaming turn ───────────────────────────────────────────────────────
def test_chat_turn_streams_steps_and_persists(two, llm):
    a, _ = two
    llm.tool_calls = [("get_portfolio_summary", "{}")]
    sid = mk(a)
    r = say(a, sid, "how is my portfolio doing?")
    assert r.status_code == 200 and "text/event-stream" in r.headers["content-type"]
    ev = sse(r)
    names = [n for n, _ in ev]
    assert "step" in names and names[-1] == "done"
    done = ev[-1][1]
    assert done["content"] == "Your book is fine." and done["mode"] == "chat"
    assert llm.executed == ["get_portfolio_summary"] and llm.owners == ["owner-alice"]        # owner came from the session
    msgs = a.get(f"{P}/sessions/{sid}/messages").json()["items"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["content"] == "Your book is fine."
    assert a.get(P + "/sessions").json()["items"][0]["title"] == "how is my portfolio doing?"   # auto-title from the first message
    say(a, sid, "and what about cash?")
    assert a.get(f"{P}/sessions/{sid}/messages").json()["total"] == 4
    assert a.get(P + "/sessions").json()["items"][0]["title"] == "how is my portfolio doing?"   # only the first message titles


def test_model_error_never_reaches_the_client(two, llm):
    a, _ = two
    llm.fail = "AuthenticationError sk-live-SECRET123 at /Users/x/.env"
    sid = mk(a)
    r = say(a, sid, "how is my portfolio doing?")
    assert r.status_code == 200
    ev = sse(r)
    assert ev[-1][0] == "error" and "SECRET123" not in r.text and "/Users" not in r.text
    assert [m["role"] for m in a.get(f"{P}/sessions/{sid}/messages").json()["items"]] == ["user"]   # no assistant row for a failed turn


# ── caps, rate limit, budget ─────────────────────────────────────────────────
def test_message_caps(two, monkeypatch):
    a, _ = two
    sid = mk(a)
    h = csrf_headers(a)
    for body in ({"content": ""}, {"content": "x" * 4001}, {"content": "hi", "owner": "bob"}, {}, {"content": 5}):
        assert a.post(f"{P}/sessions/{sid}/messages", json=body, headers=h).status_code == 422, body
    assert say(a, sid, "x" * 4000).status_code == 200
    import api.routers.chat as chat_router
    monkeypatch.setattr(chat_router, "MAX_MESSAGES_PER_SESSION", 2)
    assert say(a, sid, "one more please").status_code == 409                    # 2 messages already stored


def test_rate_limit_20_per_minute_per_owner(two):
    a, b = two
    sid = mk(a)
    codes = [say(a, sid, f"question number {i}").status_code for i in range(22)]
    assert codes[:20] == [200] * 20 and codes[20:] == [429, 429]
    sid_b = mk(b)
    assert say(b, sid_b, "bob is not limited").status_code == 200


def test_daily_budget_is_429_and_per_owner(idp, llm):
    app = create_app(make_settings(llm_daily_call_limit=2), oidc_transport=idp.transport)
    init_shared_schema()
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    sid = mk(a)
    assert say(a, sid, "first question here").status_code == 200
    assert say(a, sid, "second question here").status_code == 200
    r = say(a, sid, "third question here")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0 and r.json()["type"].endswith("daily-budget")
    assert a.get(f"{P}/sessions/{sid}/messages").json()["total"] == 4              # the refused turn stored nothing
    calls = llm.calls
    say(a, sid, "fourth question here")
    assert llm.calls == calls                                                       # and no model was called
    assert say(b, mk(b), "bob still has his own budget").status_code == 200


# ── read-only tool guarantee ─────────────────────────────────────────────────
WRITE_VERBS = ("add_", "create_", "delete_", "remove_", "update_", "set_", "record_", "save_", "place_", "execute_", "buy", "sell_",
               "approve", "void", "import_", "upload", "write", "insert", "send_")


def test_every_chat_tool_is_read_only_by_name():
    from portfolio_agent.chat.tools import _CHAT_TOOLS
    names = [t["function"]["name"] for t in _CHAT_TOOLS]
    assert len(names) >= 25 and len(set(names)) == len(names)
    for n in names:
        assert not n.startswith(WRITE_VERBS), n
    # simulate_hypothetical_trades is a pure what-if engine (its result is labelled HYPOTHETICAL); it writes nothing.
    assert "simulate_hypothetical_trades" in names


def test_tool_schemas_cannot_carry_owner_or_account_arguments():
    from portfolio_agent.chat.tools import _CHAT_TOOLS
    for t in _CHAT_TOOLS:
        props = set((t["function"].get("parameters") or {}).get("properties", {}))
        assert not props & {"owner", "ctx", "portfolio_id", "account_id", "account_number"}, t["function"]["name"]


def test_model_cannot_override_owner_and_unknown_tools_do_nothing(monkeypatch):
    from portfolio_agent.chat import tools
    seen = {}
    monkeypatch.setattr(tools, "run_engine_tool", lambda name, args, owner, ctx: seen.update(args=dict(args), owner=owner) or None)
    monkeypatch.setattr(tools, "_chat_tool_get_portfolio_summary", lambda owner: {"owner": owner})
    out = json.loads(tools._execute_chat_tool("get_portfolio_summary", {"owner": "owner-bob", "portfolio_id": 1}, owner="owner-alice"))
    assert out == {"owner": "owner-alice"} and seen["owner"] == "owner-alice" and "owner" not in seen["args"]
    monkeypatch.setattr(tools, "run_engine_tool", lambda *a, **k: None)
    for bad in ("record_transaction", "delete_session", "add_position", "drop_table"):
        assert "Unknown tool" in json.loads(tools._execute_chat_tool(bad, {"x": 1}, owner="owner-alice"))["error"]


def test_a_chat_turn_changes_no_holdings_or_ledger(two, llm):
    from tests_api.seed import seed_position
    from portfolio_agent.tools.db import db_conn
    seed_position("owner-alice", "AAPL", 3)

    def counts():
        with db_conn() as c:
            return [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("positions", "accounts", "transactions")]
    before = counts()
    a, _ = two
    llm.tool_calls = [("record_transaction", '{"ticker":"AAPL","qty":1}'), ("add_position", "{}")]
    sid = mk(a)
    assert say(a, sid, "buy more of my AAPL please").status_code == 200
    assert counts() == before


# ── predict turn: plan, steps, prediction event, private save ────────────────
def test_predict_turn_streams_plan_and_saves_a_private_forecast(two, monkeypatch):
    from portfolio_agent.chat import orchestration as orch
    from portfolio_agent.chat import plan as plan_mod
    import api.chat_service as svc
    a, _ = two
    pj = {"ticker": "NVDA", "prediction": "BULLISH", "recommendation": "BUY", "confidence": 7, "composite_score": 6.8,
          "reasoning": "Strong demand.", "horizons": [{"horizon_days": 5, "predicted_direction": "UP", "predicted_return_low": 1.0,
                                                       "predicted_return_high": 4.0, "conviction_score": 7, "reasoning_text": "x"}]}

    async def fake_apex(ticker, query, q, owner=None):
        q.put(("info", "Reasoning with Reasoner"))
        q.put(("text", "Deliberating. "))
        q.put(("model_used", ("Reasoner", "anthropic")))
        q.put(("done", "```json\n" + json.dumps(pj) + "\n```"))

    monkeypatch.setattr(orch, "apex_run", fake_apex)
    monkeypatch.setattr(plan_mod, "_build_plan", lambda t, s=None: {"ticker": t, "gaps": [], "weight_data": None,
                                                                      "sources": [{"icon": "check_circle", "label": "Fundamentals", "detail": "x", "live": False}]})
    monkeypatch.setattr(orch, "apply_conviction_guardrails_to_horizons", lambda *a, **k: None)
    import portfolio_agent.tools.yfinance_tools as yf
    monkeypatch.setattr(yf, "get_close", lambda *a, **k: 100.0)
    monkeypatch.setattr("portfolio_agent.chat.tickers.known_tickers", lambda ctx=None, **k: frozenset({"NVDA"}))
    sid = mk(a)
    r = say(a, sid, "analyze NVDA")
    ev = sse(r)
    names = [n for n, _ in ev]
    assert names[0] == "plan" and "prediction" in names and names[-1] == "done"
    assert dict(ev)["plan"]["ticker"] == "NVDA" and "prior" not in dict(ev)["plan"]
    pred = dict(ev)["prediction"]
    assert pred["prediction"]["recommendation"] == "BUY" and pred["saved"] >= 1
    from portfolio_agent.tools.db import db_conn
    with db_conn() as c:
        rows = c.execute("SELECT scope, owner_scope FROM predictions WHERE ticker='NVDA'").fetchall()
    assert rows and {tuple(r) for r in rows} == {("private", "user:owner-alice")}
    msgs = a.get(f"{P}/sessions/{sid}/messages").json()["items"]
    assert [m["type"] for m in msgs] == ["text", "prediction"]


# ── concurrency and cancellation ─────────────────────────────────────────────
def test_one_running_turn_per_conversation(two):
    import time
    import api.routers.chat as chat_router
    a, _ = two
    sid = mk(a)
    chat_router._ACTIVE[("owner-alice", sid)] = time.monotonic()
    try:
        assert say(a, sid, "second at once").status_code == 409
        chat_router._ACTIVE[("owner-alice", sid)] = time.monotonic() - chat_router.STALE_SECONDS - 1   # a stale entry never blocks
        assert say(a, sid, "now it is fine").status_code == 200
    finally:
        chat_router._ACTIVE.clear()


def test_iter_events_cancels_the_runner_when_the_consumer_stops():
    import asyncio
    from portfolio_agent.chat.stream import iter_events
    state = {"cancelled": False}

    async def run(q):
        try:
            q.put(("info", "one"))
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    async def main():
        gen = iter_events(run)
        assert await gen.__anext__() == ("info", "one")
        await gen.aclose()
    asyncio.run(main())
    assert state["cancelled"]
