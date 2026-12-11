"""
Server-side sessions (requirement 6-7 of the Phase 2 list; "Sessions" in section 4).

The browser holds only an opaque 32-byte random id in the __Host-apex_session cookie. The database holds ONLY its SHA-256,
so a DB read never yields a usable cookie. No access / ID / refresh token is stored anywhere after login.

  idle timeout     30 min since the last request
  absolute timeout 12 h since login
  allow-list re-check every 300 s against auth_users (a disabled user loses access within that window)
  rotation         login ALWAYS mints a new id (and deletes any id the browser presented): no session fixation
  logout           deletes the row

Also holds the single-use OIDC login transaction (state / nonce / PKCE verifier) keyed by the __Host-apex_oidc cookie, which
binds the callback to the browser that started the flow (login-CSRF defence).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import sqlite3
import time
from dataclasses import dataclass
from typing import Callable

from starlette.responses import Response

from api.security import cookie_mode
from portfolio_agent.domain import AuthUser
from portfolio_agent.services.context import AuthenticationError
from portfolio_agent.tools.db import db_conn

log = logging.getLogger("api.sessions")

SESSION_COOKIE = "__Host-apex_session"
OIDC_COOKIE = "__Host-apex_oidc"
IDLE_TIMEOUT = 30 * 60
ABSOLUTE_TIMEOUT = 12 * 60 * 60
RECHECK_INTERVAL = 300
LOGIN_TXN_TTL = 10 * 60


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def short_hash(value: str | None) -> str:
    """12 hex chars: the only form in which a raw OIDC subject / user-agent may appear in a log or the sessions table."""
    return sha256_hex(value or "")[:12]


def _schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_sessions (
            id_hash       TEXT PRIMARY KEY,
            owner         TEXT NOT NULL,
            auth_user_id  INTEGER NOT NULL,
            sub_hash      TEXT NOT NULL,
            display_name  TEXT NOT NULL DEFAULT '',
            created_at    INTEGER NOT NULL,
            last_seen_at  INTEGER NOT NULL,
            expires_at    INTEGER NOT NULL,
            checked_at    INTEGER NOT NULL,
            ua_hash       TEXT NOT NULL DEFAULT ''
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_api_sessions_owner ON api_sessions(owner)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_login_txn (
            txn_hash       TEXT PRIMARY KEY,
            state          TEXT NOT NULL,
            nonce          TEXT NOT NULL,
            code_verifier  TEXT NOT NULL,
            next_path      TEXT NOT NULL,
            created_at     INTEGER NOT NULL,
            expires_at     INTEGER NOT NULL
        )""")
    conn.commit()


def _db():
    return db_conn(setup=_schema)


@dataclass(frozen=True)
class Session:
    id_hash: str
    owner: str
    auth_user_id: int
    display_name: str
    created_at: int


@dataclass(frozen=True)
class LoginTxn:
    state: str
    nonce: str
    code_verifier: str
    next_path: str


class SessionStore:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock

    def _now(self) -> int:
        return int(self._clock())

    # ── login transaction (state / nonce / PKCE) ─────────────────────────────
    def begin_login(self, *, state: str, nonce: str, code_verifier: str, next_path: str) -> str:
        """Returns the raw txn id for the __Host-apex_oidc cookie. Only its hash is stored."""
        raw = secrets.token_urlsafe(32)
        now = self._now()
        with _db() as c:
            c.execute("DELETE FROM api_login_txn WHERE expires_at < ?", (now,))
            c.execute("INSERT INTO api_login_txn VALUES (?,?,?,?,?,?,?)",
                      (sha256_hex(raw), state, nonce, code_verifier, next_path, now, now + LOGIN_TXN_TTL))
            c.commit()
        return raw

    def consume_login(self, raw: str | None) -> LoginTxn | None:
        """Single use: the row is deleted whether or not the caller goes on to succeed."""
        if not raw or len(raw) > 128:
            return None
        h, now = sha256_hex(raw), self._now()
        with _db() as c:
            row = c.execute("SELECT * FROM api_login_txn WHERE txn_hash = ?", (h,)).fetchone()
            c.execute("DELETE FROM api_login_txn WHERE txn_hash = ?", (h,))
            c.commit()
        if row is None or row["expires_at"] < now:
            return None
        return LoginTxn(row["state"], row["nonce"], row["code_verifier"], row["next_path"])

    # ── sessions ─────────────────────────────────────────────────────────────
    def create(self, user: AuthUser, *, subject: str, display_name: str, user_agent: str | None,
               replacing: str | None = None) -> str:
        """Mint a NEW session id (rotation). `replacing` is the id the browser presented at login, deleted so it can never
        become (or stay) authenticated."""
        raw = secrets.token_urlsafe(32)
        now = self._now()
        with _db() as c:
            c.execute("DELETE FROM api_sessions WHERE expires_at < ?", (now,))
            if replacing:
                c.execute("DELETE FROM api_sessions WHERE id_hash = ?", (sha256_hex(replacing),))
            c.execute("INSERT INTO api_sessions VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (sha256_hex(raw), user.owner, user.id, short_hash(subject), (display_name or "")[:120],
                       now, now, now + ABSOLUTE_TIMEOUT, now, short_hash(user_agent)))
            c.commit()
        return raw

    def validate(self, raw: str | None) -> Session:
        """Return the live session or raise AuthenticationError. Applies idle + absolute expiry and the 300 s allow-list
        re-check, and slides the idle window."""
        from portfolio_agent.tools.auth_users_db import get_user_by_id

        if not raw or len(raw) > 128:
            raise AuthenticationError("no session")
        h, now = sha256_hex(raw), self._now()
        with _db() as c:
            row = c.execute("SELECT * FROM api_sessions WHERE id_hash = ?", (h,)).fetchone()
            if row is None:
                raise AuthenticationError("unknown session")
            if now >= row["expires_at"] or now - row["last_seen_at"] >= IDLE_TIMEOUT:
                c.execute("DELETE FROM api_sessions WHERE id_hash = ?", (h,))
                c.commit()
                raise AuthenticationError("session expired")
            checked_at = row["checked_at"]
            if now - checked_at >= RECHECK_INTERVAL:
                user = get_user_by_id(row["auth_user_id"])
                ok = (user is not None and user.enabled and user.owner == row["owner"]
                      and hmac.compare_digest(short_hash(user.subject), row["sub_hash"]))
                if not ok:
                    c.execute("DELETE FROM api_sessions WHERE id_hash = ?", (h,))
                    c.commit()
                    log.info("session ended by allow-list re-check owner=%s", row["owner"])
                    raise AuthenticationError("access revoked")
                checked_at = now
            c.execute("UPDATE api_sessions SET last_seen_at = ?, checked_at = ? WHERE id_hash = ?", (now, checked_at, h))
            c.commit()
        return Session(h, row["owner"], row["auth_user_id"], row["display_name"], row["created_at"])

    def delete(self, raw: str | None) -> None:
        if not raw or len(raw) > 128:
            return
        with _db() as c:
            c.execute("DELETE FROM api_sessions WHERE id_hash = ?", (sha256_hex(raw),))
            c.commit()


# ── cookies ──────────────────────────────────────────────────────────────────
def session_cookie_name() -> str:
    return cookie_mode.name(SESSION_COOKIE)


def oidc_cookie_name() -> str:
    return cookie_mode.name(OIDC_COOKIE)


def set_session_cookie(response: Response, raw: str) -> None:
    # __Host- requires Secure, Path=/ and NO Domain. HttpOnly keeps it from JS; Lax lets the IdP's top-level GET back in.
    response.set_cookie(session_cookie_name(), raw, max_age=ABSOLUTE_TIMEOUT, path="/", secure=cookie_mode.secure(), httponly=True, samesite="lax")


def set_oidc_cookie(response: Response, raw: str) -> None:
    response.set_cookie(oidc_cookie_name(), raw, max_age=LOGIN_TXN_TTL, path="/", secure=cookie_mode.secure(), httponly=True, samesite="lax")


def clear_cookie(response: Response, name: str, *, httponly: bool = True, samesite: str = "lax") -> None:
    """*name* is the canonical (__Host-) name; the plain-http dev variant is cleared instead when that mode is on."""
    response.delete_cookie(cookie_mode.name(name), path="/", secure=cookie_mode.secure(), httponly=httponly, samesite=samesite)
