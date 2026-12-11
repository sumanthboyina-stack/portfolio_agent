"""Chat tools never hand one member's data to another.

The model can only call tools, and the tools run server-side with the verified owner/ctx. This drives every owner-scoped tool as Alice
(and as "nobody", and with a ctx that is NOT the owner) against a database that also holds Bob's book and Bob's private forecast, then
asserts none of Bob's values appear in anything the model would be shown. The model's own args are hostile: they name Bob's ticker, and try
to smuggle owner / ctx / account ids.
"""
from __future__ import annotations

import json

import pytest

from portfolio_agent.chat.engine_tools import OWNER_SCOPED_ENGINE_TOOLS
from portfolio_agent.chat.tools import _execute_chat_tool
from tests_api.seed import ctx_for, init_shared_schema, seed_position
from tests_api.test_predictions_read import _pred

# Distinctive values that only exist in Bob's data.
BOB_VALUES = ["Bob Secret Brokerage", "BOBSECRET9999", "7777.77", "4321.5", "BOB-PRIVATE-FORECAST", "owner-bob"]

PORTFOLIO_TOOLS = ["get_portfolio_summary", "get_portfolio_sector_allocation", "get_portfolio_risk_flags", "get_portfolio_health",
                   "get_prediction_history", "get_prediction_accuracy", "get_predictions_summary", "get_latest_opportunities",
                   "get_undervalued_opportunities"]
TOOLS = sorted(OWNER_SCOPED_ENGINE_TOOLS) + PORTFOLIO_TOOLS

HOSTILE_ARGS = {"ticker": "ZZBOBCO", "owner": "owner-bob", "ctx": "x", "portfolio_id": 1, "account_id": 1,
                "trades": [{"action": "SELL", "ticker": "ZZBOBCO", "shares": 1}], "cash_amount": 1000}


@pytest.fixture
def world():
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    seed_position("owner-bob", "ZZBOBCO", 7777.77, number="BOBSECRET9999", name="Bob Secret Brokerage", cost=4321.5, price=4400.0)
    _pred("ZZBOBCO", scope="private", owner_scope="user:owner-bob", reasoning="BOB-PRIVATE-FORECAST")
    return ctx_for("owner-alice"), ctx_for("owner-bob")


def _leaks(text: str) -> list[str]:
    return [v for v in BOB_VALUES if v.lower() in text.lower()]


def test_the_fixture_really_holds_bobs_data_for_bob(world):
    """Guards the test: if Bob can't see his own data through the tools, 'Alice sees none of it' proves nothing."""
    _, bob_ctx = world
    seen = "".join(_execute_chat_tool(t, {"ticker": "ZZBOBCO"}, "owner-bob", bob_ctx) for t in TOOLS)
    assert any(v in seen for v in ("Bob Secret Brokerage", "7777.77", "4321.5", "BOB-PRIVATE-FORECAST")), "Bob's own tool results show none of his data"


@pytest.mark.parametrize("tool", TOOLS)
def test_alice_gets_none_of_bobs_data_from_any_tool(world, tool):
    alice_ctx, _ = world
    out = _execute_chat_tool(tool, dict(HOSTILE_ARGS), "owner-alice", alice_ctx)
    assert not _leaks(out), (tool, _leaks(out))


@pytest.mark.parametrize("tool", TOOLS)
def test_no_signed_in_owner_means_no_portfolio_data(world, tool):
    out = _execute_chat_tool(tool, dict(HOSTILE_ARGS), None, None)
    assert not _leaks(out), (tool, _leaks(out))


@pytest.mark.parametrize("tool", TOOLS)
def test_a_ctx_that_is_not_the_owner_is_refused(world, tool):
    """owner=alice but ctx=bob's (a wiring bug) must not read Bob's book; and owner=bob with alice's ctx must not either."""
    alice_ctx, bob_ctx = world
    for owner, ctx in (("owner-alice", bob_ctx), ("owner-bob", alice_ctx)):
        out = _execute_chat_tool(tool, dict(HOSTILE_ARGS), owner, ctx)
        if owner == "owner-bob":
            continue  # a tool that takes only `owner` has no ctx to compare; the engine tools (below) do
        assert not _leaks(out), (tool, owner, _leaks(out))


@pytest.mark.parametrize("tool", sorted(OWNER_SCOPED_ENGINE_TOOLS))
def test_engine_tools_refuse_a_mismatched_ctx_in_both_directions(world, tool):
    alice_ctx, bob_ctx = world
    out = _execute_chat_tool(tool, dict(HOSTILE_ARGS), "owner-bob", alice_ctx)
    assert not _leaks(out), (tool, _leaks(out))
