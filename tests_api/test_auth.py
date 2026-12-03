"""
Phase 2: BFF authentication against a mocked IdP (real RSA key + JWKS served by httpx.MockTransport).
Covers: happy path; wrong iss / aud / nonce / state; expired token; not invited; disabled mid-session (after the 300 s re-check);
session fixation; logout; missing / wrong CSRF; bad Origin; open-redirect `next`; rate limits -- plus PKCE, algorithm confusion,
key rotation, token storage, cookie attributes, idle/absolute expiry and get_ctx owner derivation.
"""
from __future__ import annotations

import base64
import hashlib
import sqlite3

from contextlib import contextmanager

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import OctKey, RSAKey

import portfolio_agent.tools.db as db_module
from api.main import create_app
from api.security.deps import get_ctx, require_admin_dep
from api.security.oidc import expected_issuer, OidcError
from api.security.sessions import IDLE_TIMEOUT, RECHECK_INTERVAL, ABSOLUTE_TIMEOUT
from portfolio_agent.services.context import RequestContext
from portfolio_agent.tools import auth_users_db
from tests_api import idp as idp_mod
from tests_api.conftest import ORIGIN, csrf_headers, make_settings

@contextmanager
def _client(app):
    """A second 'browser' on the same app. Not entered as a context manager: that would run (and on exit, shut down) the app
    lifespan, closing the shared IdP http client, which production only does once at process exit."""
    yield TestClient(app, base_url=ORIGIN, raise_server_exceptions=False, follow_redirects=False)


def put_cookie(client, name: str, value: str) -> None:
    """Plant a cookie the way a browser attacker could (same host + path as the real ones, so it REPLACES them in the jar)."""
    client.cookies.set(name, value, domain="testserver.local", path="/")


EMAIL = "alice@example.test"
SUB = "sub-abc-123"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock(app, idp):
    c = Clock()
    app.state.clock = c
    idp.clock = c
    return c


@pytest.fixture
def invited():
    auth_users_db.invite_user(EMAIL, owner="owner-alice", role="member")
    return EMAIL


def start(client, next_=None, *, expect=302):
    r = client.get("/api/v1/auth/login", params={"next": next_} if next_ is not None else None)
    assert r.status_code == expect, r.text
    return r, (idp_mod.FakeIdp().parse_authorize(r.headers["location"]) if expect == 302 else {})


def finish(client, idp, params, *, code="the-auth-code", state=None, **token_kw):
    idp._pending_token = idp.id_token(nonce=params["nonce"], **token_kw)
    return client.get("/api/v1/auth/callback", params={"code": code, "state": state or params["state"]})


def sign_in(client, idp, **kw):
    _, params = start(client)
    r = finish(client, idp, params, **kw)
    return r


def set_cookies(r) -> dict[str, str]:
    return {h.split("=", 1)[0]: h for h in r.headers.get_list("set-cookie")}


def db_dump() -> str:
    con = sqlite3.connect(str(db_module.DB_PATH))
    out = []
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        out.append(f"## {t}\n" + "\n".join(map(str, con.execute(f"SELECT * FROM {t}").fetchall())))
    return "\n".join(out)


# ── happy path ───────────────────────────────────────────────────────────────
def test_happy_path_login_me_logout(client, idp, invited):
    r, params = start(client, "/portfolio?tab=holdings")
    # the redirect carries everything the flow needs, and never the client secret
    assert r.headers["location"].startswith(f"{idp_mod.ISSUER}/oauth2/v2.0/authorize?")
    assert params["response_type"] == "code" and params["client_id"] == idp_mod.CLIENT_ID
    assert params["redirect_uri"] == idp_mod.REDIRECT_URI and params["scope"] == "openid profile email"
    assert params["code_challenge_method"] == "S256" and params["state"] and params["nonce"]
    assert "client-secret-value-xyz" not in r.headers["location"]

    cb = finish(client, idp, params)
    assert cb.status_code == 302 and cb.headers["location"] == "/portfolio?tab=holdings"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json() == {"email_masked": "a***e@example.test", "role": "member", "display_name": "Alice A"}
    assert "alice@example.test" not in me.text  # masked, never raw

    out = client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    assert out.status_code == 200
    assert out.json()["end_session_url"].startswith(f"{idp_mod.ISSUER}/oauth2/v2.0/logout?post_logout_redirect_uri=")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_pkce_s256_verifier_matches_challenge_and_secret_goes_only_to_token_endpoint(client, idp, invited):
    _, params = start(client)
    finish(client, idp, params)
    form = idp.last_token_form
    assert base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode() == params["code_challenge"]
    assert 43 <= len(form["code_verifier"]) <= 128
    assert form["grant_type"] == "authorization_code" and form["client_secret"] == "client-secret-value-xyz"
    assert form["redirect_uri"] == idp_mod.REDIRECT_URI and form["code"] == "the-auth-code"


def test_expected_issuer_is_derived_exactly_like_web_auth():
    assert expected_issuer(idp_mod.METADATA_URL) == idp_mod.ISSUER
    with pytest.raises(OidcError):
        expected_issuer("https://login.example.test/t/v2.0")


# ── token / claim validation ─────────────────────────────────────────────────
@pytest.mark.parametrize("override,label", [
    ({"iss": "https://login.example.test/other-tenant/v2.0"}, "wrong iss"),
    ({"aud": "some-other-client"}, "wrong aud"),
    ({"aud": ["x", "y"]}, "aud list without us"),
    ({"nonce": "not-the-nonce"}, "wrong nonce"),
    ({"exp": 1_700_000_000}, "expired"),
    ({"iat": 2_500_000_000, "exp": 2_600_000_000}, "issued in the future"),
])
def test_bad_claims_never_create_a_session(client, idp, invited, override, label):
    idp.next_claims = override
    r = sign_in(client, idp)
    assert r.status_code == 302 and r.headers["location"] == "/login?error=signin_failed", label
    assert "__Host-apex_session" not in set_cookies(r) or "Max-Age=0" in set_cookies(r)["__Host-apex_session"]
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("claim", ["iss", "aud", "sub", "exp", "iat", "nonce"])
def test_missing_essential_claim_is_rejected(client, idp, invited, claim):
    idp.omit = {claim}
    assert sign_in(client, idp).headers["location"] == "/login?error=signin_failed"
    assert client.get("/api/v1/auth/me").status_code == 401


def test_expired_by_clock_not_just_by_claim(client, idp, invited, clock):
    _, params = start(client)
    idp._pending_token = idp.id_token(nonce=params["nonce"])
    clock.t += 3600 + 61  # past exp + 60 s leeway by the time the callback is processed
    r = client.get("/api/v1/auth/callback", params={"code": "c", "state": params["state"]})
    assert r.headers["location"] == "/login?error=signin_failed"


def test_small_clock_skew_within_leeway_is_tolerated(client, idp, invited, clock):
    idp.next_claims = {"exp": int(clock.t) - 30}
    assert sign_in(client, idp).headers["location"] == "/"


def test_wrong_state_is_rejected(client, idp, invited):
    _, params = start(client)
    r = finish(client, idp, params, state="attacker-chosen-state")
    assert r.headers["location"] == "/login?error=signin_failed"
    assert client.get("/api/v1/auth/me").status_code == 401


def test_callback_without_the_browser_cookie_is_rejected_login_csrf(client, idp, invited, app):
    """An attacker starts a flow in THEIR browser and tricks the victim into completing it: no matching txn cookie -> refused."""
    _, params = start(client)
    attacker_code_cb = ("/api/v1/auth/callback", {"code": "c", "state": params["state"]})
    idp._pending_token = idp.id_token(nonce=params["nonce"])
    with _client(app) as victim:  # a different browser: no __Host-apex_oidc cookie
        r = victim.get(attacker_code_cb[0], params=attacker_code_cb[1])
        assert r.headers["location"] == "/login?error=signin_failed"
        assert victim.get("/api/v1/auth/me").status_code == 401


def test_login_transaction_is_single_use(client, idp, invited):
    _, params = start(client)
    first = finish(client, idp, params)
    assert first.headers["location"] == "/"
    put_cookie(client, "__Host-apex_oidc", "replayed-value")  # even if the cookie were replayed...
    replay = finish(client, idp, params)
    assert replay.headers["location"] == "/login?error=signin_failed"


def test_idp_error_param_and_missing_params(client, idp, invited):
    start(client)
    assert client.get("/api/v1/auth/callback", params={"error": "access_denied"}).headers["location"] == "/login?error=signin_failed"
    start(client)
    assert client.get("/api/v1/auth/callback").headers["location"] == "/login?error=signin_failed"


def test_token_endpoint_failure_is_a_generic_signin_failure(client, idp, invited):
    idp.token_status = 400
    assert sign_in(client, idp).headers["location"] == "/login?error=signin_failed"


def test_signature_by_a_different_key_is_rejected(client, idp, invited):
    idp.signing_key = RSAKey.generate_key(2048, parameters={"kid": "k1"})  # same kid, attacker's key
    assert sign_in(client, idp).headers["location"] == "/login?error=signin_failed"


def test_hs256_key_confusion_is_rejected(client, idp, invited):
    _, params = start(client)
    now = int(idp.clock())
    forged = jwt.encode({"alg": "HS256", "kid": "k1"},
                        {"iss": idp_mod.ISSUER, "aud": idp_mod.CLIENT_ID, "sub": SUB, "exp": now + 99, "iat": now, "nonce": params["nonce"], "email": EMAIL},
                        OctKey.import_key("anything-long-enough-for-hs256-key-material"), algorithms=["HS256"])
    idp._pending_token = forged
    r = client.get("/api/v1/auth/callback", params={"code": "c", "state": params["state"]})
    assert r.headers["location"] == "/login?error=signin_failed"


def test_alg_none_is_rejected(client, idp, invited):
    _, params = start(client)

    def b64(d):
        import json
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    now = int(idp.clock())
    idp._pending_token = b64({"alg": "none", "kid": "k1"}) + "." + b64(
        {"iss": idp_mod.ISSUER, "aud": idp_mod.CLIENT_ID, "sub": SUB, "exp": now + 99, "iat": now, "nonce": params["nonce"], "email": EMAIL}) + "."
    r = client.get("/api/v1/auth/callback", params={"code": "c", "state": params["state"]})
    assert r.headers["location"] == "/login?error=signin_failed"


def test_key_rotation_refetches_jwks_once(client, idp, invited, clock):
    assert sign_in(client, idp).headers["location"] == "/"
    hits_before = idp.jwks_hits
    clock.t += 120  # beyond the minimum refetch interval, within the JWKS TTL
    new = RSAKey.generate_key(2048, parameters={"kid": "k2", "use": "sig"})
    idp.key = idp.signing_key = new
    idp.kid = "k2"
    client.cookies.clear()
    assert sign_in(client, idp).headers["location"] == "/"
    assert idp.jwks_hits == hits_before + 1


# ── allow-list ───────────────────────────────────────────────────────────────
def test_not_invited_never_gets_a_session(client, idp):
    r = sign_in(client, idp)
    assert r.headers["location"] == "/login?error=not_invited"
    assert client.get("/api/v1/auth/me").status_code == 401


def test_disabled_and_rebound_users_get_the_identical_response(client, idp, app):
    auth_users_db.invite_user("bob@example.test", owner="owner-bob")
    auth_users_db.disable_user("bob@example.test")
    disabled = sign_in(client, idp, email="bob@example.test", sub="sub-bob")
    auth_users_db.invite_user("carol@example.test", owner="owner-carol")
    assert auth_users_db.resolve_login(idp_mod.ISSUER, "sub-carol-first", "carol@example.test")  # bound to a different subject
    rebound = sign_in(client, idp, email="carol@example.test", sub="sub-carol-attacker")
    unknown = sign_in(client, idp, email="nobody@example.test", sub="sub-nobody")
    assert disabled.headers["location"] == rebound.headers["location"] == unknown.headers["location"] == "/login?error=not_invited"
    assert disabled.text == rebound.text == unknown.text


def test_first_login_binds_issuer_and_subject(client, idp, invited):
    assert sign_in(client, idp).headers["location"] == "/"
    users = {u.email: u for u in auth_users_db.list_users()}
    assert users[EMAIL].issuer == idp_mod.ISSUER and users[EMAIL].subject == SUB


def _table(name: str) -> str:
    return db_dump().split(f"## {name}\n", 1)[1].split("\n## ", 1)[0]


def test_disabled_mid_session_is_refused_by_me_at_once_and_the_row_is_removed(client, idp, invited, clock):
    """/auth/me reads the allow-list row fresh, so it is STRICTER than the 300 s window the other endpoints get (next test)."""
    sign_in(client, idp)
    assert client.get("/api/v1/auth/me").status_code == 200
    auth_users_db.disable_user(EMAIL)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert _table("api_sessions").strip() == ""        # the session row was deleted, not just ignored
    client.get("/api/v1/auth/me")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_recheck_is_what_cuts_a_non_me_endpoint(app, client, idp, invited, clock):
    router = APIRouter()

    @router.get("/api/v1/_probe/ctx")
    def ctx_probe(ctx: RequestContext = Depends(get_ctx)):
        return {"actor": ctx.actor}
    app.include_router(router)
    sign_in(client, idp)
    assert client.get("/api/v1/_probe/ctx").status_code == 200
    auth_users_db.disable_user(EMAIL)
    clock.t += RECHECK_INTERVAL - 10
    assert client.get("/api/v1/_probe/ctx").status_code == 200   # inside the window
    clock.t += 20
    assert client.get("/api/v1/_probe/ctx").status_code == 401   # re-check fired


# ── sessions: fixation, expiry, storage ──────────────────────────────────────
def test_session_id_changes_at_login_and_a_planted_id_never_becomes_valid(app, idp, invited):
    with _client(app) as c:
        sign_in(c, idp)
        first = c.cookies.get("__Host-apex_session")
    with _client(app) as victim:
        planted = "attacker-planted-session-id-0123456789abcdef"
        put_cookie(victim, "__Host-apex_session", planted)
        assert victim.get("/api/v1/auth/me").status_code == 401
        sign_in(victim, idp)
        after = victim.cookies.get("__Host-apex_session")
        assert after and after != planted and after != first      # id rotated
        put_cookie(victim, "__Host-apex_session", planted)
        assert victim.get("/api/v1/auth/me").status_code == 401   # the planted one is still worthless


def test_login_deletes_the_session_id_the_browser_presented(app, idp, invited):
    with _client(app) as c:
        sign_in(c, idp)
        old = c.cookies.get("__Host-apex_session")
        sign_in(c, idp)                                           # logging in again from the same browser
        new = c.cookies.get("__Host-apex_session")
        assert new != old
        put_cookie(c, "__Host-apex_session", old)
        assert c.get("/api/v1/auth/me").status_code == 401


def test_idle_timeout_30_minutes_slides_with_activity(client, idp, invited, clock):
    sign_in(client, idp)
    for _ in range(3):                                            # active every 25 min: stays alive well past 30 min total
        clock.t += 25 * 60
        assert client.get("/api/v1/auth/me").status_code == 200
    clock.t += IDLE_TIMEOUT                                       # then idle for 30 min
    assert client.get("/api/v1/auth/me").status_code == 401


def test_absolute_timeout_12_hours_even_if_active(client, idp, invited, clock):
    sign_in(client, idp)
    t_end = clock.t + ABSOLUTE_TIMEOUT
    while clock.t + 20 * 60 < t_end:
        clock.t += 20 * 60
        assert client.get("/api/v1/auth/me").status_code == 200
    clock.t = t_end + 1
    assert client.get("/api/v1/auth/me").status_code == 401


def test_logout_invalidates_the_session_server_side(app, client, idp, invited):
    sign_in(client, idp)
    cookie = client.cookies.get("__Host-apex_session")
    out = client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    assert out.status_code == 200
    sc = set_cookies(out)
    assert "Max-Age=0" in sc["__Host-apex_session"] or 'expires=' in sc["__Host-apex_session"].lower()
    put_cookie(client, "__Host-apex_session", cookie)             # replaying the old cookie after logout
    assert client.get("/api/v1/auth/me").status_code == 401
    assert hashlib.sha256(cookie.encode()).hexdigest() not in db_dump()


def test_only_the_hash_of_the_session_id_is_stored_and_no_token_or_raw_subject(client, idp, invited):
    r = sign_in(client, idp)
    cookie = client.cookies.get("__Host-apex_session")
    sessions = _table("api_sessions")
    assert hashlib.sha256(cookie.encode()).hexdigest() in sessions
    # auth_users (pre-existing allow-list) legitimately holds the (issuer, subject) binding; the NEW api_* tables must not.
    api_tables = _table("api_sessions") + _table("api_login_txn")
    for leak in (cookie, idp._pending_token, "AT-SECRET", "RT-SECRET", SUB, EMAIL, "client-secret-value-xyz", "Mozilla", "testclient"):
        assert leak not in api_tables, f"{leak!r} was persisted in an api_* table"
    assert "AT-SECRET" not in db_dump() and "RT-SECRET" not in db_dump() and idp._pending_token not in db_dump()  # anywhere
    # ...and nothing token-shaped reached the browser either
    wire = r.text + str(dict(r.headers)) + str(client.cookies.items())
    for leak in (idp._pending_token, "AT-SECRET", "RT-SECRET", "client-secret-value-xyz"):
        assert leak not in wire


def test_transactions_are_purged_and_expire(client, idp, invited, clock):
    _, params = start(client)
    clock.t += 601
    r = finish(client, idp, params)
    assert r.headers["location"] == "/login?error=signin_failed"


# ── cookies ──────────────────────────────────────────────────────────────────
def test_session_cookie_attributes(client, idp, invited):
    r = sign_in(client, idp)
    raw = set_cookies(r)["__Host-apex_session"]
    low = raw.lower()
    assert "httponly" in low and "secure" in low and "samesite=lax" in low and "path=/" in low
    assert "domain" not in low
    assert f"max-age={ABSOLUTE_TIMEOUT}" in low
    assert len(client.cookies.get("__Host-apex_session")) >= 43     # 32 random bytes, urlsafe


def test_csrf_cookie_is_readable_by_js_but_still_host_scoped(client):
    r = client.get("/api/v1/auth/me")
    raw = set_cookies(r)["__Host-csrf"].lower()
    assert "httponly" not in raw and "secure" in raw and "path=/" in raw and "domain" not in raw and "samesite=strict" in raw


def test_oidc_txn_cookie_attributes(client):
    r = client.get("/api/v1/auth/login")
    raw = set_cookies(r)["__Host-apex_oidc"].lower()
    assert "httponly" in raw and "secure" in raw and "samesite=lax" in raw and "path=/" in raw and "domain" not in raw and "max-age=600" in raw


def test_me_is_401_but_still_issues_the_csrf_cookie(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")
    assert "__Host-csrf" in set_cookies(r)


def test_csrf_token_rotates_at_login(client, idp, invited):
    client.get("/api/v1/auth/me")
    before = client.cookies.get("__Host-csrf")
    sign_in(client, idp)
    assert client.cookies.get("__Host-csrf") and client.cookies.get("__Host-csrf") != before


# ── CSRF + Origin ────────────────────────────────────────────────────────────
@pytest.fixture
def signed_in(client, idp, invited):
    sign_in(client, idp)
    return client


def test_post_without_any_csrf_material_is_403(signed_in):
    r = signed_in.post("/api/v1/auth/logout")
    assert r.status_code == 403 and r.json()["type"] == "urn:apex:problem:csrf"


def test_post_without_origin_is_403(signed_in):
    h = csrf_headers(signed_in)
    r = signed_in.post("/api/v1/auth/logout", headers={"X-CSRF-Token": h["X-CSRF-Token"]})
    assert r.status_code == 403


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://testserver", "https://testserver.evil.example",
                                    "https://testserver:8443", "https://TESTSERVER", ""])
def test_post_with_a_bad_origin_is_403(signed_in, origin):
    h = csrf_headers(signed_in)
    r = signed_in.post("/api/v1/auth/logout", headers={**h, "Origin": origin})
    assert r.status_code == 403
    assert signed_in.get("/api/v1/auth/me").status_code == 200      # and the session was not touched


def test_post_with_missing_or_wrong_token_is_403(signed_in):
    h = csrf_headers(signed_in)
    assert signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN}).status_code == 403
    assert signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": "x" * 20}).status_code == 403
    nonce_other = h["X-CSRF-Token"].split(".")[0]
    assert signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": nonce_other + ".AAAA"}).status_code == 403


def test_forged_cookie_and_header_pair_without_a_server_signature_is_403(signed_in):
    put_cookie(signed_in, "__Host-csrf", "attackerNonce.attackerSignature")
    r = signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": "attackerNonce.attackerSignature"})
    assert r.status_code == 403


def test_a_token_signed_with_another_secret_is_403(app, signed_in):
    from api.security.csrf import new_token
    foreign = new_token(b"x" * 40)
    put_cookie(signed_in, "__Host-csrf", foreign)
    assert signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": foreign}).status_code == 403


def test_header_must_equal_the_cookie(signed_in):
    from api.security.csrf import new_token
    h = csrf_headers(signed_in)
    other_valid = new_token(b"s" * 40)    # validly signed (same secret as the test settings) but not the cookie's value
    assert signed_in.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": other_valid}).status_code == 403
    assert signed_in.post("/api/v1/auth/logout", headers=h).status_code == 200


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "POST"])
def test_every_unsafe_method_is_gated(client, method):
    r = client.request(method, "/api/v1/health")
    assert r.status_code == 403


def test_get_is_not_gated_and_only_unsubscribe_is_exempt(client):
    assert client.get("/api/v1/health").status_code == 200
    # the RFC 8058 one-click POST has no cookies/Origin: the middleware lets it through (a token-less call is a harmless {ok: false})
    r = client.post("/api/v1/public/unsubscribe")
    assert r.status_code == 200 and r.json() == {"ok": False}
    assert client.post("/api/v1/public/unsubscribe/other").status_code == 403


# ── open redirect ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("bad", [
    "https://evil.example", "http://evil.example/x", "//evil.example", "///evil.example", "/\\evil.example", "\\\\evil.example",
    "evil.example", "javascript:alert(1)", "data:text/html,x", "/%2F%2Fevil.example", "/%5Cevil.example", "/ok\r\nSet-Cookie: x=y",
    "/ok\nx", "/\tevil.example", "%2F%2Fevil.example", "/" + "a" * 600, "@evil.example", "/%0d%0aLocation:%20https://evil.example",
])
def test_open_redirect_next_is_rejected(client, bad):
    r = client.get("/api/v1/auth/login", params={"next": bad})
    assert r.status_code == 400 and r.headers["content-type"].startswith("application/problem+json")
    assert "__Host-apex_oidc" not in set_cookies(r)


@pytest.mark.parametrize("good", ["/", "/portfolio", "/portfolio?tab=holdings&x=1", "/predictions/AAPL#drill", "/a/b/c"])
def test_relative_next_is_preserved_through_the_flow(client, idp, invited, good):
    _, params = start(client, good)
    assert finish(client, idp, params).headers["location"] == good


def test_next_defaults_to_root(client, idp, invited):
    _, params = start(client)
    assert finish(client, idp, params).headers["location"] == "/"


# ── rate limits ──────────────────────────────────────────────────────────────
def test_login_is_limited_to_10_per_minute_per_ip(client):
    codes = [client.get("/api/v1/auth/login").status_code for _ in range(10)]
    assert codes == [302] * 10
    r = client.get("/api/v1/auth/login")
    assert r.status_code == 429 and r.headers["content-type"].startswith("application/problem+json")
    assert int(r.headers["retry-after"]) >= 1 and r.json()["type"] == "urn:apex:problem:rate-limited"


def test_callback_is_limited_to_10_per_minute_per_ip(client):
    codes = [client.get("/api/v1/auth/callback", params={"code": "c", "state": "s"}).status_code for _ in range(10)]
    assert codes == [302] * 10
    assert client.get("/api/v1/auth/callback", params={"code": "c", "state": "s"}).status_code == 429


def test_limits_do_not_leak_between_apps(idp):
    for _ in range(2):
        app = create_app(make_settings(), oidc_transport=idp.transport)
        with _client(app) as c:
            assert c.get("/api/v1/auth/login").status_code == 302


# ── get_ctx / admin dependency ───────────────────────────────────────────────
@pytest.fixture
def probe(app, client, idp):
    router = APIRouter()

    @router.get("/api/v1/_probe/ctx")
    def ctx_probe(ctx: RequestContext = Depends(get_ctx)):
        return {"actor": ctx.actor, "source": ctx.source, "rid": ctx.request_id}

    @router.get("/api/v1/_probe/admin")
    def admin_probe(ctx: RequestContext = Depends(require_admin_dep)):
        return {"actor": ctx.actor}

    app.include_router(router)
    return client


def test_unauthenticated_requests_are_401(probe):
    for path in ("/api/v1/_probe/ctx", "/api/v1/_probe/admin"):
        r = probe.get(path)
        assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")


def test_ctx_owner_comes_only_from_the_session(probe, idp, invited):
    sign_in(probe, idp)
    rid = "ab" * 16
    r = probe.get("/api/v1/_probe/ctx", params={"owner": "owner-mallory", "user_id": "9", "actor": "owner-mallory"},
                  headers={"X-Owner": "owner-mallory", "X-Actor": "owner-mallory", "X-User-Id": "9", "X-Request-ID": rid})
    assert r.status_code == 200
    assert r.json() == {"actor": "owner-alice", "source": "api", "rid": rid}


def test_member_is_403_on_admin_dependency_and_admin_is_200(app, probe, idp):
    auth_users_db.invite_user("root@example.test", owner="owner-root", role="admin")
    auth_users_db.invite_user(EMAIL, owner="owner-alice", role="member")
    sign_in(probe, idp)
    r = probe.get("/api/v1/_probe/admin")
    assert r.status_code == 403 and r.json()["detail"] == "Administrator access required."
    with _client(app) as admin:
        sign_in(admin, idp, email="root@example.test", sub="sub-root")
        assert admin.get("/api/v1/auth/me").json()["role"] == "admin"
        assert admin.get("/api/v1/_probe/admin").json() == {"actor": "owner-root"}


def test_admin_demotion_takes_effect_immediately_on_admin_routes(app, probe, idp):
    auth_users_db.invite_user("root@example.test", owner="owner-root", role="admin")
    with _client(app) as admin:
        sign_in(admin, idp, email="root@example.test", sub="sub-root")
        assert admin.get("/api/v1/_probe/admin").status_code == 200
        auth_users_db.disable_user("root@example.test")
        assert admin.get("/api/v1/_probe/admin").status_code == 403      # is_admin_owner checks enabled=1 on every call


# ── configuration ────────────────────────────────────────────────────────────
def test_login_is_503_when_not_configured():
    app = create_app(make_settings(entra_client_id=None))
    with _client(app) as c:
        r = c.get("/api/v1/auth/login")
        assert r.status_code == 503 and r.headers["content-type"].startswith("application/problem+json")


def test_idp_outage_at_login_is_a_503_not_a_stack_trace(app, idp):
    idp.handler = lambda request: __import__("httpx").Response(500)       # type: ignore[method-assign]
    app.state.oidc._http = __import__("httpx").Client(transport=__import__("httpx").MockTransport(idp.handler))
    with _client(app) as c:
        r = c.get("/api/v1/auth/login")
        assert r.status_code == 503 and "Traceback" not in r.text


def test_prod_refuses_to_boot_half_configured():
    with pytest.raises(RuntimeError, match="missing required settings"):
        create_app(make_settings(env="prod", entra_client_secret=None))
    with pytest.raises(RuntimeError, match="AUTH_REDIRECT_URI must"):
        create_app(make_settings(env="prod", auth_redirect_uri="https://testserver/oauth2callback"))
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"):
        create_app(make_settings(env="prod", allowed_origins=["https://other.example"]))
    create_app(make_settings(env="prod"))                                   # fully configured boots


def test_login_log_lines_carry_no_secrets(client, idp, invited, caplog):
    import logging
    with caplog.at_level(logging.INFO):
        sign_in(client, idp)
        client.get("/api/v1/auth/me")
    text = "\n".join(r.getMessage() for r in caplog.records)
    for leak in (EMAIL, SUB, idp._pending_token, "AT-SECRET", "client-secret-value-xyz", client.cookies.get("__Host-apex_session") or "zzz"):
        assert leak not in text
    assert "owner-alice" in text            # the owner id and a short hash are the only identifiers allowed
