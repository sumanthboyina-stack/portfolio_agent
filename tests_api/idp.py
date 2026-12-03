"""A fake Entra ID for tests: real RSA key, real signed id_tokens, served through httpx.MockTransport (no network)."""
from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from joserfc import jwt
from joserfc.jwk import RSAKey

TENANT = "11111111-2222-3333-4444-555555555555"
ISSUER = f"https://login.example.test/{TENANT}/v2.0"
METADATA_URL = f"{ISSUER}/.well-known/openid-configuration"
CLIENT_ID = "apex-client-id"
REDIRECT_URI = "https://testserver/api/v1/auth/callback"


class FakeIdp:
    def __init__(self) -> None:
        self.key = RSAKey.generate_key(2048, parameters={"kid": "k1", "use": "sig"})
        self.next_claims: dict = {}      # overrides merged into the next id_token
        self.omit: set[str] = set()      # claims to drop from the next id_token
        self.alg = "RS256"
        self.kid = "k1"
        self.signing_key = self.key
        self.token_status = 200
        self.requests: list[httpx.Request] = []
        self.last_token_form: dict[str, str] = {}
        self.metadata_hits = 0
        self.jwks_hits = 0
        self.clock = time.time

    # what the browser would carry from /auth/login to /auth/callback
    def parse_authorize(self, url: str) -> dict[str, str]:
        q = parse_qs(urlsplit(url).query)
        return {k: v[0] for k, v in q.items()}

    def id_token(self, *, nonce: str, sub: str = "sub-abc-123", email: str | None = "alice@example.test", name: str = "Alice A") -> str:
        now = int(self.clock())
        claims = {"iss": ISSUER, "aud": CLIENT_ID, "sub": sub, "exp": now + 3600, "iat": now, "nonce": nonce, "name": name}
        if email is not None:
            claims["email"] = email
        claims.update(self.next_claims)
        for k in self.omit:
            claims.pop(k, None)
        return jwt.encode({"alg": self.alg, "kid": self.kid}, claims, self.signing_key)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url == METADATA_URL:
            self.metadata_hits += 1
            return httpx.Response(200, json={
                "issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/oauth2/v2.0/authorize",
                "token_endpoint": f"{ISSUER}/oauth2/v2.0/token", "jwks_uri": f"{ISSUER}/discovery/v2.0/keys",
                "end_session_endpoint": f"{ISSUER}/oauth2/v2.0/logout"})
        if url.endswith("/discovery/v2.0/keys"):
            self.jwks_hits += 1
            return httpx.Response(200, json={"keys": [self.key.as_dict(private=False)]})
        if url.endswith("/oauth2/v2.0/token"):
            self.last_token_form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"id_token": self._pending_token, "access_token": "AT-SECRET", "refresh_token": "RT-SECRET",
                                             "token_type": "Bearer", "expires_in": 3600})
        return httpx.Response(404)

    _pending_token = ""

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
