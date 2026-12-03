"""Phase 3 slice D2: profile + notifications. Each owner sees only their own; addresses are masked; no push topic on a read."""
from __future__ import annotations

import pytest

from portfolio_agent.services import notification_service as ns
from portfolio_agent.tools.user_profile_db import update_user_profile_for
from tests_api.conftest import _client
from tests_api.seed import ctx_for, init_shared_schema, login_as, seed_position

P = "/api/v1"


@pytest.fixture
def two(app):
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 1)
    seed_position("owner-bob", "TSLA", 1, number="B99998888")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def test_requires_login(client):
    assert client.get(P + "/profile").status_code == 401
    assert client.get(P + "/notifications").status_code == 401


def test_profile_is_own(two):
    a, b = two
    update_user_profile_for(ctx_for("owner-alice"), employer="ALICE-CORP", max_sector_pct=33.0)
    ja, jb = a.get(P + "/profile").json(), b.get(P + "/profile").json()
    assert ja["employer"] == "ALICE-CORP" and ja["max_sector_pct"] == 33.0
    assert jb["employer"] is None and jb["max_sector_pct"] != 33.0
    assert ja["investor"]["profile"] and "ALICE-CORP" not in b.get(P + "/profile").text


def test_notifications_are_own_masked_and_have_no_push_secret(two):
    a, b = two
    ns.add_alternate_email(ctx_for("owner-alice"), "alice.private@secret-domain.test")
    ra, rb = a.get(P + "/notifications"), b.get(P + "/notifications")
    assert len(ra.json()["contacts"]) == 2 and len(rb.json()["contacts"]) == 1
    for r in (ra, rb):
        assert "alice.private@secret-domain.test" not in r.text and "owner-alice@example.test" not in r.text
        assert "topic" not in r.text and "ntfy://" not in r.text
    assert "alice" not in rb.text.lower() or "alice" not in "".join(c["masked"] for c in rb.json()["contacts"]).lower()
    assert any(c["channel"] == "EMAIL" and "***" in c["masked"] for c in ra.json()["contacts"])


def test_recent_limit_bounds(two):
    a, _ = two
    assert a.get(P + "/notifications?recent_limit=0").status_code == 422
    assert a.get(P + "/notifications?recent_limit=51").status_code == 422
