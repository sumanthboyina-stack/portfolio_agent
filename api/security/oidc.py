"""
Entra ID OpenID Connect, authorization-code flow with PKCE (S256), state and nonce. The API is the confidential client; the
browser never sees a code verifier, client secret or any token. Nothing returned by the IdP is stored except the identity claims
the allow-list needs for the one login (issuer, subject, email, display name).

ID-token validation (all must pass, otherwise OidcError and no session is created):
  signature against the IdP's JWKS (RS256 only: `none` and HS256-confusion are rejected), iss == the issuer derived EXACTLY as
  web/auth.py::_expected_issuer() does (metadata URL minus /.well-known/openid-configuration), aud == our client id,
  exp / iat present and valid (60 s leeway), nonce == the one this browser's login transaction carries, sub present.

JWT handling uses joserfc (Authlib's supported JOSE library; authlib.jose is deprecated).
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote, urlencode, urlsplit

import httpx
from joserfc import jwt
from joserfc.errors import InvalidKeyIdError, JoseError
from joserfc.jwk import KeySet
from joserfc.jwt import JWTClaimsRegistry

from api.settings import Settings

log = logging.getLogger("api.oidc")

WELL_KNOWN_SUFFIX = "/.well-known/openid-configuration"
LEEWAY_SECONDS = 60
METADATA_TTL = 3600
JWKS_TTL = 3600
JWKS_MIN_REFETCH = 60  # an unknown `kid` may trigger at most one refetch per minute (key rotation without a DoS lever)
SCOPES = "openid profile email"


class OidcError(Exception):
    """Any sign-in failure. The message is for server logs only; the browser is told only 'sign-in failed'."""


@dataclass(frozen=True)
class IdClaims:
    iss: str
    sub: str
    email: str | None
    name: str | None


def expected_issuer(metadata_url: str) -> str:
    """Identical rule to web/auth.py::_expected_issuer(): Entra's metadata URL is always <issuer> + the well-known suffix."""
    if not metadata_url.endswith(WELL_KNOWN_SUFFIX):
        raise OidcError(f"metadata url does not end with {WELL_KNOWN_SUFFIX!r}")
    return metadata_url[: -len(WELL_KNOWN_SUFFIX)]


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)  # 86 chars, inside RFC 7636's 43-128
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class OidcClient:
    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self._s = settings
        self._clock = clock
        self._http = httpx.Client(transport=transport, timeout=10.0, follow_redirects=False)
        self._lock = threading.Lock()
        self._meta: dict | None = None
        self._meta_at = 0.0
        self._keys: KeySet | None = None
        self._keys_at = 0.0
        self._keys_fetch_attempt = 0.0

    # ── configuration ────────────────────────────────────────────────────────
    @property
    def issuer(self) -> str:
        return expected_issuer(self._s.entra_metadata_url or "")

    def _require_https(self, url: str, what: str) -> str:
        if urlsplit(url).scheme != "https" and self._s.env == "prod":
            raise OidcError(f"{what} is not https")
        return url

    def metadata(self) -> dict:
        with self._lock:
            now = self._clock()
            if self._meta is not None and now - self._meta_at < METADATA_TTL:
                return self._meta
            url = self._require_https(self._s.entra_metadata_url or "", "metadata url")
            try:
                r = self._http.get(url)
                r.raise_for_status()
                meta = r.json()
            except (httpx.HTTPError, ValueError) as e:
                raise OidcError(f"metadata fetch failed: {type(e).__name__}") from e
            for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
                if not isinstance(meta.get(k), str):
                    raise OidcError(f"metadata missing {k}")
                self._require_https(meta[k], k)
            self._meta, self._meta_at = meta, now
            return meta

    def _jwks(self, *, force: bool = False) -> KeySet:
        with self._lock:
            now = self._clock()
            fresh = self._keys is not None and now - self._keys_at < JWKS_TTL
            if fresh and not force:
                return self._keys  # type: ignore[return-value]
            if force and self._keys is not None and now - self._keys_fetch_attempt < JWKS_MIN_REFETCH:
                return self._keys
            self._keys_fetch_attempt = now
        uri = self.metadata()["jwks_uri"]
        try:
            r = self._http.get(uri)
            r.raise_for_status()
            keys = KeySet.import_key_set(r.json())
        except (httpx.HTTPError, ValueError, JoseError) as e:
            raise OidcError(f"jwks fetch failed: {type(e).__name__}") from e
        with self._lock:
            self._keys, self._keys_at = keys, now
        return keys

    # ── flow ─────────────────────────────────────────────────────────────────
    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        q = urlencode({
            "client_id": self._s.entra_client_id, "response_type": "code", "redirect_uri": self._s.auth_redirect_uri,
            "scope": SCOPES, "state": state, "nonce": nonce, "code_challenge": code_challenge,
            "code_challenge_method": "S256", "response_mode": "query",
        }, quote_via=quote)
        return f"{self.metadata()['authorization_endpoint']}?{q}"

    def exchange_code(self, code: str, code_verifier: str) -> str:
        """Redeem the authorization code; returns ONLY the id_token (access/refresh tokens are dropped unread)."""
        secret = self._s.entra_client_secret.get_secret_value() if self._s.entra_client_secret else ""
        try:
            r = self._http.post(self.metadata()["token_endpoint"], data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": self._s.auth_redirect_uri,
                "client_id": self._s.entra_client_id, "client_secret": secret, "code_verifier": code_verifier,
            }, headers={"Accept": "application/json"})
        except httpx.HTTPError as e:
            raise OidcError(f"token request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise OidcError(f"token endpoint returned {r.status_code}")
        try:
            id_token = r.json().get("id_token")
        except ValueError as e:
            raise OidcError("token response is not json") from e
        if not isinstance(id_token, str) or not id_token:
            raise OidcError("token response has no id_token")
        return id_token

    def validate_id_token(self, id_token: str, *, nonce: str) -> IdClaims:
        decoded = None
        for attempt in (0, 1):
            try:
                decoded = jwt.decode(id_token, self._jwks(force=bool(attempt)), algorithms=["RS256"])
                break
            except JoseError as e:
                # An unknown kid after a key rotation: refetch once (rate limited) and retry; anything else is final.
                if attempt == 0 and isinstance(e, InvalidKeyIdError):
                    continue
                raise OidcError(f"id_token rejected: {type(e).__name__}") from e
        if decoded is None:
            raise OidcError("id_token rejected")
        registry = JWTClaimsRegistry(
            now=int(self._clock()), leeway=LEEWAY_SECONDS,
            iss={"essential": True, "value": self.issuer},
            aud={"essential": True, "value": self._s.entra_client_id},
            exp={"essential": True}, iat={"essential": True}, sub={"essential": True},
            nonce={"essential": True, "value": nonce},
        )
        try:
            registry.validate(decoded.claims)
        except JoseError as e:
            raise OidcError(f"id_token claims rejected: {type(e).__name__}") from e
        c = decoded.claims
        sub, iss = c.get("sub"), c.get("iss")
        if not isinstance(sub, str) or not sub or not isinstance(iss, str):
            raise OidcError("id_token has no usable sub/iss")
        email = c.get("email")
        name = c.get("name")
        return IdClaims(iss=iss, sub=sub, email=email if isinstance(email, str) else None, name=name if isinstance(name, str) else None)

    def end_session_url(self) -> str | None:
        """Entra's end-session URL (RP-initiated logout), or None if the IdP doesn't advertise one."""
        try:
            endpoint = self.metadata().get("end_session_endpoint")
        except OidcError:
            return None
        if not isinstance(endpoint, str):
            return None
        redirect = urlsplit(self._s.auth_redirect_uri or "")
        post = f"{redirect.scheme}://{redirect.netloc}/login"
        return f"{endpoint}?{urlencode({'post_logout_redirect_uri': post}, quote_via=quote)}"

    def close(self) -> None:
        self._http.close()
