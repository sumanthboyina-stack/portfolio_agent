"""Phase 7: public routes. No personal data out, identical answers for every bad token, RFC 8058 one-click, rate limits."""
from __future__ import annotations

import json
import logging

import pytest

from tests_api.conftest import ORIGIN, _client
from tests_api.seed import ctx_for, login_as

P = "/api/v1/public"
KEY = "signing-key-for-tests-123"


@pytest.fixture
def anon(app):
    return _client(app)


@pytest.fixture
def contact(monkeypatch):
    """A real notification contact + a valid signed token for it."""
    from portfolio_agent.services import notification_senders as snd
    from portfolio_agent.services import notification_service as ns
    from portfolio_agent.tools import notification_contacts_db as cdb
    monkeypatch.setenv("APEX_NOTIFY_SIGNING_KEY", KEY)
    ctx = ctx_for("owner-alice")
    c = [x for x in ns.ensure_contacts(ctx)] or []
    row = cdb.ensure_login_email("owner-alice", "alice@example.test")
    token = snd.sign_unsubscribe_token("owner-alice", row["id"], KEY)
    return SimpleContact(row["id"], token)


class SimpleContact:
    def __init__(self, cid, token):
        self.id, self.token = cid, token

    def opted_out(self) -> int:
        from portfolio_agent.tools import notification_contacts_db as cdb
        return cdb.get_contact("owner-alice", self.id)["opted_out"]


def csrf(c):
    c.get("/api/v1/auth/me")
    return {"Origin": ORIGIN, "X-CSRF-Token": c.cookies.get("__Host-csrf")}


# ── access requests ──────────────────────────────────────────────────────────
def test_access_request_is_202_with_an_identical_body_for_new_duplicate_and_existing(anon, app):
    from portfolio_agent.tools import access_requests_db as ardb
    from portfolio_agent.tools import auth_users_db as udb
    udb.invite_user("member@example.test", owner="owner-m", role="member")
    h = csrf(anon)
    bodies = []
    for email in ("new@example.test", "NEW@example.test", "member@example.test"):
        r = anon.post(P + "/access-requests", json={"name": "Pat", "email": email, "message": "hi"}, headers=h)
        assert r.status_code == 202
        bodies.append(r.json())
    assert all(b == bodies[0] for b in bodies) and bodies[0] == {"status": "accepted"}
    pending = ardb.list_requests("pending")
    assert [r.email.lower() for r in pending] == ["new@example.test"]                                  # no duplicate, no existing user


def test_access_request_validation_and_caps(anon, monkeypatch):
    h = csrf(anon)
    for body in ({"name": "", "email": "a@b.co"}, {"name": "x" * 101, "email": "a@b.co"}, {"name": "P", "email": "nope"},
                 {"name": "P", "email": "a@b.co", "message": "m" * 1001}, {"name": "P", "email": "a@b.co", "role": "admin"}, {}):
        assert anon.post(P + "/access-requests", json=body, headers=h).status_code == 422, body
    import portfolio_agent.services.access_request_service as svc
    from portfolio_agent.tools import access_requests_db as ardb
    monkeypatch.setattr(svc, "MAX_PENDING", 1)
    svc.request_access("A", "one@example.test")
    svc.request_access("B", "two@example.test")
    assert len(ardb.list_requests("pending")) == 1


def test_access_request_needs_csrf_and_is_rate_limited_per_ip(app):
    c = _client(app)
    assert c.post(P + "/access-requests", json={"name": "P", "email": "a@b.co"}).status_code == 403
    h = csrf(c)
    codes = [c.post(P + "/access-requests", json={"name": "P", "email": f"u{i}@example.test"}, headers=h).status_code for i in range(5)]
    assert codes == [202, 202, 202, 429, 429]


# ── unsubscribe: GET checks, POST performs ───────────────────────────────────
def test_get_never_opts_out_and_reports_validity(anon, contact):
    assert anon.get(P + "/unsubscribe", params={"token": contact.token}).json() == {"valid": True}
    assert contact.opted_out() == 0


def test_every_invalid_token_gets_the_same_answer(anon, contact, app):
    from portfolio_agent.services import notification_senders as snd
    forged = snd.sign_unsubscribe_token("owner-alice", contact.id, "another-key")
    unknown = snd.sign_unsubscribe_token("owner-alice", 99999, KEY)
    other_owner = snd.sign_unsubscribe_token("owner-nobody", 1, KEY)
    tampered = contact.token[:-3] + ("AAA" if not contact.token.endswith("AAA") else "BBB")
    bad = ["", "garbage", "a.b", forged, unknown, other_owner, tampered, "x" * 5000, "%00", "..\\..", contact.token.split(".")[0]]
    seen_get, seen_post = set(), set()
    h = csrf(anon)
    for t in bad:
        app.state.limiter.reset()                                                   # this test is about the answers, not the limit
        g = anon.get(P + "/unsubscribe", params={"token": t})
        p = anon.post(P + "/unsubscribe", params={"token": t}, content=b"List-Unsubscribe=One-Click",
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
        seen_get.add((g.status_code, g.text)); seen_post.add((p.status_code, p.text))
    assert len(seen_get) == 1 and next(iter(seen_get))[1] == json.dumps({"valid": False}, separators=(",", ":"))
    assert len(seen_post) == 1 and json.loads(next(iter(seen_post))[1]) == {"ok": False}
    app.state.limiter.reset()
    assert anon.get(P + "/unsubscribe").json() == {"valid": False}                     # no token at all: same
    assert contact.opted_out() == 0


def test_rfc8058_one_click_post_works_without_cookies_or_csrf(anon, contact):
    r = anon.post(P + "/unsubscribe", params={"token": contact.token}, content=b"List-Unsubscribe=One-Click",
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200 and r.json() == {"ok": True} and contact.opted_out() == 1
    again = anon.post(P + "/unsubscribe", params={"token": contact.token}, content=b"List-Unsubscribe=One-Click",
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert again.json() == {"ok": True}                                                # idempotent


def test_post_without_the_one_click_marker_does_nothing(anon, contact):
    for kw in ({"content": b"hello=1", "headers": {"Content-Type": "application/x-www-form-urlencoded"}},
               {"content": b"", "headers": {"Content-Type": "application/x-www-form-urlencoded"}},
               {"content": b"List-Unsubscribe=Nope", "headers": {"Content-Type": "application/x-www-form-urlencoded"}},
               {"content": b"junk", "headers": {"Content-Type": "text/plain"}},
               {"content": b"{not json", "headers": {"Content-Type": "application/json"}}):
        r = anon.post(P + "/unsubscribe", params={"token": contact.token}, **kw)
        assert r.json() == {"ok": False}, kw
    assert contact.opted_out() == 0


def test_json_confirm_from_the_spa(anon, contact):
    r = anon.post(P + "/unsubscribe", json={"token": contact.token})
    assert r.json() == {"ok": True} and contact.opted_out() == 1


def test_only_that_one_contact_is_affected(anon, contact):
    from portfolio_agent.tools import notification_contacts_db as cdb
    other = cdb.add_alternate_email("owner-alice", "second@example.test")
    anon.post(P + "/unsubscribe", params={"token": contact.token}, json={})
    assert cdb.get_contact("owner-alice", other["id"])["opted_out"] == 0


def test_unsubscribe_is_rate_limited_per_ip(anon, contact):
    codes = [anon.get(P + "/unsubscribe", params={"token": "x"}).status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and codes[10:] == [429, 429]


def test_the_token_never_reaches_the_access_log(anon, contact, caplog):
    with caplog.at_level(logging.INFO):
        anon.get(P + "/unsubscribe", params={"token": contact.token})
        anon.post(P + "/unsubscribe", params={"token": contact.token}, json={})
    assert contact.token not in caplog.text and contact.token.split(".")[0] not in caplog.text


# ── no public route returns personal data ────────────────────────────────────
def test_public_responses_carry_no_personal_data_and_nothing_else_is_exempt(app, anon, contact):
    from fastapi.routing import APIRoute
    pub = sorted((m, r.path) for r in app.routes if isinstance(r, APIRoute) and r.path.startswith(P) for m in r.methods if m != "HEAD")
    assert pub == [("GET", P + "/unsubscribe"), ("POST", P + "/access-requests"), ("POST", P + "/unsubscribe")]
    h = csrf(anon)
    texts = [anon.get(P + "/unsubscribe", params={"token": contact.token}).text,
             anon.post(P + "/unsubscribe", params={"token": contact.token}, json={}).text,
             anon.post(P + "/access-requests", json={"name": "Pat Q", "email": "pat@example.test"}, headers=h).text]
    blob = " ".join(texts).lower()
    for secret in ("alice", "owner-", "@", "pat", "example.test", contact.token):
        assert secret not in blob, secret
    from api.security.csrf import EXEMPT_PATHS
    assert EXEMPT_PATHS == {"/api/v1/public/unsubscribe"}


def test_one_click_header_is_emitted_by_the_email_sender():
    from tests.test_notification_delivery import _email_sender, _msg
    from portfolio_agent.services import notification_senders as snd
    from portfolio_agent.domain import LOCAL_OWNER
    sender, s = _email_sender()
    page = snd.unsubscribe_url(s, LOCAL_OWNER, 1, sender.env)
    post = snd.unsubscribe_post_url(s, LOCAL_OWNER, 1, sender.env)
    assert post.startswith("https://") and "/api/v1/public/unsubscribe?token=" in post and post.split("token=")[1] == page.split("token=")[1]
    sender.send(_msg(unsubscribe_urls={1: page}, unsubscribe_post_urls={1: post}))
    from tests.test_notification_delivery import FakeSMTP
    m = FakeSMTP.instances[-1].sent[0]
    assert m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and m["List-Unsubscribe"].startswith(f"<{post}>")
