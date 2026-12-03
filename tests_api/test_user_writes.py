"""Phase 4 slice C: watchlist, restricted list, profile, investor profile, goals, notifications."""
from __future__ import annotations

import pytest

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as, seed_position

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


def test_every_write_route_requires_csrf(app, two):
    a, _ = two
    from fastapi.routing import APIRoute
    n = 0
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith(P) or r.methods <= {"GET", "HEAD"} or r.path.startswith((P + "/auth/", P + "/public/unsubscribe")):  # the one-click POST is the only CSRF-exempt write
            continue
        n += 1
        path = r.path.replace("{ticker}", "AAPL")
        path = path.replace("{account_id}", "1").replace("{position_id}", "1").replace("{goal_id}", "1").replace("{contact_id}", "1")
        for m in r.methods:
            assert a.request(m, path, json={}).status_code == 403, (m, r.path)
    assert n >= 30


# ── watchlist / restricted ───────────────────────────────────────────────────
def test_watchlist_is_per_owner_and_same_ticker_allowed(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    assert a.post(P + "/watchlist", json={"tickers": ["nvda", "AMD"]}, headers=ha).json()["added"] == ["NVDA", "AMD"]
    assert b.post(P + "/watchlist", json={"tickers": ["NVDA"]}, headers=hb).json()["added"] == ["NVDA"]
    assert b.delete(P + "/watchlist/AMD", headers=hb).json()["removed"] == 0          # not bob's
    assert [i["ticker"] for i in a.get(P + "/watchlist").json()["items"]] == ["AMD", "NVDA"]
    assert a.delete(P + "/watchlist/NVDA", headers=ha).json()["removed"] == 1
    assert [i["ticker"] for i in b.get(P + "/watchlist").json()["items"]] == ["NVDA"]


def test_watchlist_validation_and_cap(two):
    a, _ = two
    h = csrf_headers(a)
    for body in ({"tickers": []}, {"tickers": ["A B"]}, {"tickers": ["x" * 21]}, {"tickers": ["A"] * 71}, {"tickers": ["A"], "owner": "x"}):
        assert a.post(P + "/watchlist", json=body, headers=h).status_code == 422, body
    assert a.delete(P + "/watchlist/bad%20t!", headers=h).status_code == 400
    r = a.post(P + "/watchlist", json={"tickers": [f"T{i}" for i in range(70)]}, headers=h).json()
    assert len(r["added"]) == 70 and r["warning"] is None
    r2 = a.post(P + "/watchlist", json={"tickers": ["ONEMORE"]}, headers=h).json()
    assert r2["added"] == [] and r2["warning"]


def test_restricted_list_is_per_owner(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    assert a.post(P + "/restricted", json={"ticker": "nvda", "reason": "insider"}, headers=ha).status_code == 201
    assert b.get(P + "/restricted").json() == [] and "insider" not in b.get(P + "/restricted").text
    assert b.delete(P + "/restricted/NVDA", headers=hb).json()["removed"] == 0
    assert [r["ticker"] for r in a.get(P + "/restricted").json()] == ["NVDA"]
    assert a.delete(P + "/restricted/NVDA", headers=ha).json()["removed"] == 1


# ── profile ──────────────────────────────────────────────────────────────────
def test_profile_patch_if_match_and_isolation(two):
    a, b = two
    h = csrf_headers(a)
    tag = a.get(P + "/profile").headers["etag"]
    assert a.patch(P + "/profile", json={"employer": "ACME"}, headers=h).status_code == 428
    ok = a.patch(P + "/profile", json={"employer": "ACME", "max_sector_pct": 30, "preferred_horizons": ["5d", "21d"]},
                 headers={**h, "If-Match": tag})
    assert ok.status_code == 200 and ok.json()["employer"] == "ACME" and ok.headers["etag"] != tag
    assert a.patch(P + "/profile", json={"employer": "X"}, headers={**h, "If-Match": tag}).status_code == 412
    assert b.get(P + "/profile").json()["employer"] is None


def test_profile_patch_validation(two):
    a, _ = two
    h = {**csrf_headers(a), "If-Match": a.get(P + "/profile").headers["etag"]}
    for body in ({}, {"max_sector_pct": 101}, {"max_sector_pct": "NaN"}, {"preferred_horizons": ["1d"]}, {"limits_source": "x"},
                 {"owner": "owner-bob"}, {"timezone": "../etc"}, {"base_currency": "EUR"}):
        assert a.patch(P + "/profile", json=body, headers=h).status_code == 422, body


# ── investor profile ─────────────────────────────────────────────────────────
def test_investor_pick_and_reserve_are_own(two):
    a, b = two
    ha = csrf_headers(a)
    assert a.post(P + "/investor/profile", json={"profile": "AGGRESSIVE"}, headers=ha).status_code in (200, 409)
    assert a.post(P + "/investor/profile", json={"profile": "NOPE"}, headers=ha).status_code == 422
    assert a.post(P + "/investor/reserve", json={"amount": 5000}, headers=ha).status_code == 200
    assert a.get(P + "/profile").json()["investor"]["emergency_reserve_amount"] == 5000
    assert b.get(P + "/profile").json()["investor"]["emergency_reserve_amount"] != 5000
    assert a.post(P + "/investor/reserve", json={"amount": -1}, headers=ha).status_code == 422


def test_quiz_is_bounded(two):
    a, _ = two
    h = csrf_headers(a)
    assert a.post(P + "/investor/quiz", json={"answers": {}}, headers=h).status_code == 200
    assert a.post(P + "/investor/quiz", json={"answers": {"q" * 41: "a"}}, headers=h).status_code == 422
    assert a.post(P + "/investor/quiz", json={"answers": {f"q{i}": "a" for i in range(31)}}, headers=h).status_code == 422


# ── goals ────────────────────────────────────────────────────────────────────
def test_goal_lifecycle_versioning_and_isolation(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    r = a.post(P + "/goals", json={"goal_type": "HOUSE", "name": "Down payment", "target_amount": 50000, "target_date": "2030-01-01"}, headers=ha)
    assert r.status_code == 201, r.text
    gid, tag = r.json()["id"], r.headers["etag"]
    assert b.get(f"{P}/goals/{gid}").status_code == 404 and b.get(P + "/goals").json() == []
    assert b.patch(f"{P}/goals/{gid}", json={"name": "pwn"}, headers={**hb, "If-Match": tag}).status_code == 404
    assert b.delete(f"{P}/goals/{gid}", headers={**hb, "If-Match": tag}).status_code == 404
    assert a.patch(f"{P}/goals/{gid}", json={"name": "x"}, headers=ha).status_code == 428
    u = a.patch(f"{P}/goals/{gid}", json={"name": "Home", "status": "DONE"}, headers={**ha, "If-Match": tag})
    assert u.status_code == 200 and u.json()["name"] == "Home" and u.headers["etag"] != tag
    assert a.patch(f"{P}/goals/{gid}", json={"name": "y"}, headers={**ha, "If-Match": tag}).status_code == 412
    assert a.delete(f"{P}/goals/{gid}", headers={**ha, "If-Match": tag}).status_code == 412
    assert a.delete(f"{P}/goals/{gid}", headers={**ha, "If-Match": u.headers["etag"]}).status_code == 200
    assert a.get(f"{P}/goals/{gid}").status_code == 404


def test_goal_validation(two):
    a, _ = two
    h = csrf_headers(a)
    for body in ({}, {"goal_type": "X", "name": "n"}, {"goal_type": "HOUSE", "name": ""}, {"goal_type": "HOUSE", "name": "n", "target_amount": -1},
                 {"goal_type": "HOUSE", "name": "n", "target_date": "tomorrow"}):
        assert a.post(P + "/goals", json=body, headers=h).status_code == 422, body


# ── notifications ────────────────────────────────────────────────────────────
def test_contacts_cross_owner_and_masking(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    r = a.post(P + "/notifications/contacts", json={"channel": "EMAIL", "address": "alice.alt@secret-domain.test"}, headers=ha)
    assert r.status_code == 201 and "secret-domain" not in r.text
    cid = r.json()["id"]
    for method, path in (("delete", f"/notifications/contacts/{cid}"), ("post", f"/notifications/contacts/{cid}/opt-out"),
                         ("post", f"/notifications/contacts/{cid}/opt-in"), ("post", f"/notifications/contacts/{cid}/verification")):
        assert getattr(b, method)(P + path, headers=hb).status_code == 404, path
    assert b.post(f"{P}/notifications/contacts/{cid}/verification/confirm", json={"code": "123456"}, headers=hb).status_code == 404
    assert a.post(f"{P}/notifications/contacts/{cid}/opt-out", headers=ha).json()["opted_out"] is True
    assert a.delete(f"{P}/notifications/contacts/{cid}", headers=ha).status_code == 200


def test_contact_validation(two):
    a, _ = two
    h = csrf_headers(a)
    for body in ({"channel": "EMAIL"}, {"channel": "SMS", "address": "x@y.z"}, {"channel": "PUSH", "address": "topic"}, {"channel": "EMAIL", "address": "x"}):
        assert a.post(P + "/notifications/contacts", json=body, headers=h).status_code == 422, body


def test_push_topic_only_from_explicit_action_and_only_to_owner(two):
    a, b = two
    ha = csrf_headers(a)
    r = a.post(P + "/notifications/push/setup", headers=ha)
    assert r.status_code == 200
    topic = r.json()["topic"]
    assert topic in a.post(P + "/notifications/push/setup", headers=ha).text            # stable for the owner
    assert topic not in a.get(P + "/notifications").text and topic not in b.get(P + "/notifications").text
    new = a.post(P + "/notifications/push/regenerate", headers=ha).json()["topic"]
    assert new != topic


def test_routing_and_preferences(two):
    a, b = two
    ha = csrf_headers(a)
    cell_of = lambda j: next(c for row in j["grid"] if row["category"] == "DAILY_DIGEST" for c in row["cells"] if c["channel"] == "EMAIL")
    before = cell_of(b.get(P + "/notifications").json())["enabled"]
    target = not cell_of(a.get(P + "/notifications").json())["enabled"]
    r = a.post(P + "/notifications/routing", json={"category": "DAILY_DIGEST", "channel": "EMAIL", "enabled": target}, headers=ha)
    assert r.status_code == 200 and cell_of(r.json())["enabled"] is target
    assert cell_of(b.get(P + "/notifications").json())["enabled"] is before             # bob untouched
    for body in ({"category": "NOPE", "channel": "EMAIL", "enabled": True}, {"category": "DAILY_DIGEST", "channel": "SMS", "enabled": True}):
        assert a.post(P + "/notifications/routing", json=body, headers=ha).status_code == 422
    p = a.post(P + "/notifications/preferences", json={"content_level": "DETAILED", "min_severity_threshold": 4}, headers=ha)
    assert p.status_code == 200 and p.json()["preferences"]["content_level"] == "DETAILED"
    assert b.get(P + "/notifications").json()["preferences"]["content_level"] != "DETAILED"
    for body in ({}, {"min_severity_threshold": 9}, {"quiet_hours_start": "25:00", "quiet_hours_end": "07:00"}, {"quiet_hours_start": "22:00"}):
        assert a.post(P + "/notifications/preferences", json=body, headers=ha).status_code == 422, body
