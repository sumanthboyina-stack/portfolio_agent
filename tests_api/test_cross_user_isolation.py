"""Cross-user isolation sweep: one shared SQLite file, so every owner boundary is enforced by application code only.

Bob owns data of every kind (account, position, cash entry, goal, watchlist, restricted list, notification contact, chat session). Alice is a
signed-in member. The tests assert, over EVERY route in app.routes (a new route is picked up automatically):

  1. READ    no parameterless GET returns any of Bob's identifying values to Alice.
  2. ID      every route that takes a resource id, called by Alice with BOB's id (and Bob's real ETag), is refused (never 2xx).
  3. WRITE   after all of Alice's attempts, Bob's own view of his data is byte-for-byte unchanged.

A route with a path parameter this file cannot map to one of Bob's ids fails the test, so nobody can add an id-taking route unreviewed.
"""
from __future__ import annotations

import json
import re

import pytest
from fastapi.routing import APIRoute

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

# Values that identify Bob and must never reach Alice.
BOB_MARKERS = ["owner-bob", "BOBSECRET9999", "Bob Secret Brokerage", "ZZBOBCO", "BobHouseGoalXYZ", "BOBWL", "BOBRES",
               "bob-secret", "BobPrivateChat"]

# Routes whose {ticker} is public market data, not an owner-scoped id (the response is the same for every member).
MARKET_TICKER_ROUTES = (P + "/chat/ticker-context/{ticker}", P + "/predictions-board/{ticker}", P + "/predictions-board/{ticker}/prices",
                        P + "/predictions/{ticker}")
# Per-user ticker lists: Alice acting on a ticker only ever touches HER list; Bob's list is checked unchanged by the snapshot.
OWN_LIST_TICKER_ROUTES = (P + "/watchlist/{ticker}", P + "/restricted/{ticker}")

BODIES = {
    ("PATCH", P + "/accounts/{account_id}"): {"display_name": "hacked"},
    ("POST", P + "/accounts/{account_id}/positions"): {"ticker": "HACK", "shares": 1},
    ("POST", P + "/accounts/{account_id}/cash"): {"amount": 1},
    ("POST", P + "/accounts/{account_id}/ledger/cash"): {"direction": "DEPOSIT", "amount": 5, "trade_date": "2026-12-01"},
    ("PATCH", P + "/accounts/{account_id}/lot-method"): {"lot_method": "FIFO"},
    ("PATCH", P + "/positions/{position_id}"): {"shares": 999},
    ("PATCH", P + "/positions/{position_id}/price"): {"price": 1},
    ("PATCH", P + "/goals/{goal_id}"): {"name": "hacked"},
    ("POST", P + "/ledger/transactions/{txn_id}/void"): {"reason": "hacked"},
    ("POST", P + "/notifications/contacts/{contact_id}/verification/confirm"): {"code": "000000"},
    ("POST", P + "/chat/sessions/{session_id}/messages"): {"message": "hello"},
}


def _bob_view(bob) -> str:
    """Everything Bob can read about himself (all parameterless non-admin GETs), as one stable string."""
    out = {}
    for path in sorted(_READ_PATHS):
        r = bob.get(path)
        out[path] = (r.status_code, r.text)
    return json.dumps(out, sort_keys=True)


_READ_PATHS: list[str] = []


@pytest.fixture
def world(app):
    init_shared_schema()
    seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    bob_pos = seed_position("owner-bob", "ZZBOBCO", 3, number="BOBSECRET9999", name="Bob Secret Brokerage")
    alice, bob = _client(app), _client(app)
    login_as(app, alice, "owner-alice")
    login_as(app, bob, "owner-bob")
    hb = csrf_headers(bob)

    acct = bob_pos["account_id"]
    ids = {"account_id": acct}
    ids["position_id"] = bob.get(f"{P}/accounts/{acct}/positions").json()["items"][0]["id"]
    ids["goal_id"] = bob.post(f"{P}/goals", json={"goal_type": "HOUSE", "name": "BobHouseGoalXYZ"}, headers=hb).json()["id"]
    assert bob.post(f"{P}/watchlist", json={"tickers": ["BOBWL"]}, headers=hb).status_code in (200, 201)
    assert bob.post(f"{P}/restricted", json={"ticker": "BOBRES", "reason": "BobPrivateReason"}, headers=hb).status_code == 201
    r = bob.post(f"{P}/notifications/contacts", json={"channel": "EMAIL", "address": "bob-secret@example.test"}, headers=hb)
    assert r.status_code == 201, r.text
    ids["contact_id"] = r.json()["id"]
    r = bob.post(f"{P}/chat/sessions", json={"title": "BobPrivateChat"}, headers=hb)
    assert r.status_code == 201, r.text
    ids["session_id"] = r.json()["id"]
    r = bob.post(f"{P}/accounts/{acct}/ledger/cash", json={"direction": "DEPOSIT", "amount": 123.45, "trade_date": "2026-12-01"}, headers=hb)
    assert r.status_code == 201, r.text
    ids["txn_id"] = r.json()["txn"]["txn_id"]
    ids["draft_id"] = "00000000-0000-0000-0000-000000000000"  # Bob has no draft; a draft id is an unguessable token, never a sequence

    _READ_PATHS.clear()
    _READ_PATHS.extend(p for m, p in _routes(app) if m == "GET" and "{" not in p and _is_user_read(p))
    return alice, bob, ids


def _routes(app):
    return sorted((m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods if m != "HEAD")


def _is_user_read(path: str) -> bool:
    return (path.startswith(P) and not path.startswith((P + "/admin", P + "/auth/", P + "/public/"))
            and path != P + "/health" and not path.endswith("/stream"))


def _concrete(path: str, ids: dict) -> str:
    def sub(m):
        name = m.group(1)
        if name == "ticker":
            return "BOBWL" if "watchlist" in path else "BOBRES"
        return str(ids[name])
    return re.sub(r"\{([^}]+)\}", sub, path)


def test_alice_never_sees_bobs_values_on_any_read_route(app, world):
    alice, _, _ = world
    assert len(_READ_PATHS) >= 15, "the sweep must actually cover the read API"
    leaks = []
    for path in _READ_PATHS:
        r = alice.get(path)
        body = r.text
        for marker in BOB_MARKERS:
            if marker.lower() in body.lower():
                leaks.append((path, marker))
    assert not leaks, leaks


def test_the_sweep_sees_bobs_data_as_bob(app, world):
    """Guards the test itself: if Bob's own view lacks his markers, the leak check above proves nothing."""
    _, bob, _ = world
    blob = "".join(bob.get(p).text for p in _READ_PATHS)
    for marker in ("Bob Secret Brokerage", "BobHouseGoalXYZ", "BOBWL", "BOBRES", "BobPrivateChat"):
        assert marker in blob, f"Bob's own reads never show {marker}: the fixture or the read paths are wrong"


def test_every_id_route_refuses_alice_when_given_bobs_ids(app, world):
    alice, bob, ids = world
    ha = csrf_headers(alice)
    unmapped, allowed, covered = [], [], 0
    for m, tmpl in _routes(app):
        if "{" not in tmpl or not _is_user_read(tmpl) or tmpl in MARKET_TICKER_ROUTES or tmpl in OWN_LIST_TICKER_ROUTES:
            continue
        params = re.findall(r"\{([^}]+)\}", tmpl)
        missing = [p for p in params if p not in ids]
        if missing:
            unmapped.append((m, tmpl, missing))
            continue
        path = _concrete(tmpl, ids)
        headers = dict(ha)
        if m in UNSAFE:
            # Bob's REAL etag, so a 412/428 cannot mask a missing owner check.
            base = re.sub(r"/(archive|restore|cash|price|lot-method|positions|ledger/.*)$", "", path) if m == "PATCH" else path
            g = bob.get(base)
            if g.status_code == 200 and g.headers.get("etag"):
                headers["If-Match"] = g.headers["etag"]
        body = BODIES.get((m, tmpl), {}) if m in UNSAFE else None
        r = alice.request(m, path, json=body, headers=headers)
        covered += 1
        if r.status_code < 300:
            allowed.append((m, tmpl, r.status_code))
    assert covered >= 25, f"sweep covered only {covered} id routes"
    assert not unmapped, f"id routes the sweep cannot map to one of Bob's ids (extend `ids`): {unmapped}"
    assert not allowed, f"Alice was ALLOWED on Bob's ids: {allowed}"


def test_alices_attempts_left_bobs_data_unchanged(app, world):
    alice, bob, ids = world
    before = _bob_view(bob)
    ha = csrf_headers(alice)
    for m, tmpl in _routes(app):
        if "{" not in tmpl or not _is_user_read(tmpl) or m not in UNSAFE or tmpl in MARKET_TICKER_ROUTES:
            continue
        if any(p not in ids for p in re.findall(r"\{([^}]+)\}", tmpl)):
            continue
        headers = dict(ha)
        base = re.sub(r"/[^/]+$", "", _concrete(tmpl, ids)) if m == "PATCH" else _concrete(tmpl, ids)
        g = bob.get(base)
        if g.status_code == 200 and g.headers.get("etag"):
            headers["If-Match"] = g.headers["etag"]
        alice.request(m, _concrete(tmpl, ids), json=BODIES.get((m, tmpl), {}), headers=headers)
    assert _bob_view(bob) == before
