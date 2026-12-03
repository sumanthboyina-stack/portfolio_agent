"""
Local dev / e2e stack: the real API (ENV=dev) plus a tiny STUB identity provider, in one process, on a throw-away SQLite file.

    .venv/bin/python scripts/dev_stack.py            # API :8000, stub IdP :9100, Vite (npm run dev) proxies /api -> :8000

The stub stands in for Entra ID ONLY for local development and the Playwright tests: it auto-approves the authorize request as the "current
user" (default alice, set with POST :9100/_as {"email": ...}), signs a real RS256 id_token and serves metadata / JWKS / end-session.
It binds to 127.0.0.1 and refuses to start unless ENV is dev. Nothing here is used in production.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if os.environ.get("ENV", "dev") != "dev":
    raise SystemExit("dev_stack.py only runs with ENV=dev")

import uvicorn
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

IDP_PORT = int(os.environ.get("IDP_PORT", "9100"))
API_PORT = int(os.environ.get("API_PORT", "8000"))
WEB_ORIGIN = os.environ.get("WEB_ORIGIN", "http://localhost:5173")
TENANT = "dev-tenant"
ISSUER = f"http://127.0.0.1:{IDP_PORT}/{TENANT}/v2.0"
CLIENT_ID = "apex-dev-client"
CLIENT_SECRET = "dev-client-secret-not-a-real-secret"

KEY = RSAKey.generate_key(2048, parameters={"kid": "dev1", "use": "sig"})
USERS = {"alice@example.test": ("sub-alice", "Alice Anders", "member", "dev-alice"),
         "admin@example.test": ("sub-admin", "Ada Admin", "admin", "dev-admin")}
state = {"email": "alice@example.test", "codes": {}}


async def metadata(_: Request) -> Response:
    return JSONResponse({"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/oauth2/v2.0/authorize", "token_endpoint": f"{ISSUER}/oauth2/v2.0/token",
                         "jwks_uri": f"{ISSUER}/discovery/v2.0/keys", "end_session_endpoint": f"{ISSUER}/oauth2/v2.0/logout"})


async def jwks(_: Request) -> Response:
    return JSONResponse({"keys": [KEY.as_dict(private=False)]})


async def authorize(request: Request) -> Response:
    q = request.query_params
    code = secrets.token_urlsafe(16)
    state["codes"][code] = q.get("nonce", "")
    return RedirectResponse(f"{q['redirect_uri']}?{urlencode({'code': code, 'state': q.get('state', '')})}", status_code=302)


async def token(request: Request) -> Response:
    form = await request.form()
    nonce = state["codes"].pop(str(form.get("code")), None)
    if nonce is None or form.get("client_secret") != CLIENT_SECRET:
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    sub, name, _role, _owner = USERS.get(state["email"], ("sub-other", "Someone", "member", "x"))
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": CLIENT_ID, "sub": sub, "email": state["email"], "name": name, "nonce": nonce, "iat": now, "exp": now + 3600}
    return JSONResponse({"id_token": jwt.encode({"alg": "RS256", "kid": "dev1"}, claims, KEY), "token_type": "Bearer"})


async def logout(request: Request) -> Response:
    return RedirectResponse(request.query_params.get("post_logout_redirect_uri") or WEB_ORIGIN + "/login", status_code=302)


async def set_user(request: Request) -> Response:
    state["email"] = str((await request.json()).get("email", "alice@example.test"))
    if state.get("app") is not None:
        state["app"].state.limiter.reset()   # dev/e2e only: a suite signs in far more than 10x/min from one IP
    return JSONResponse({"as": state["email"]})


idp = Starlette(routes=[
    Route(f"/{TENANT}/v2.0/.well-known/openid-configuration", metadata), Route(f"/{TENANT}/v2.0/discovery/v2.0/keys", jwks),
    Route(f"/{TENANT}/v2.0/oauth2/v2.0/authorize", authorize), Route(f"/{TENANT}/v2.0/oauth2/v2.0/token", token, methods=["POST"]),
    Route(f"/{TENANT}/v2.0/oauth2/v2.0/logout", logout), Route("/_as", set_user, methods=["POST"])])


def seed() -> None:
    import portfolio_agent.tools.db as db_module
    from portfolio_agent.tools import auth_users_db

    path = os.environ.get("APEX_DEV_DB") or str(Path(tempfile.mkdtemp(prefix="apex-dev-")) / "dev.db")
    db_module.DB_PATH = Path(path)
    for email, (_sub, _name, role, owner) in USERS.items():
        auth_users_db.invite_user(email, owner=owner, role=role)
    from scripts.dev_seed import seed_all

    seed_all({"member": "dev-alice", "admin": "dev-admin"})
    print(f"dev database: {path}")


async def main() -> None:
    seed()
    from api.main import create_app
    from api.settings import Settings

    settings = Settings(env="dev", allowed_hosts=["localhost", "127.0.0.1"], allowed_origins=[WEB_ORIGIN], entra_client_id=CLIENT_ID,
                        entra_client_secret=CLIENT_SECRET, entra_metadata_url=f"{ISSUER}/.well-known/openid-configuration",
                        auth_redirect_uri=f"{WEB_ORIGIN}/api/v1/auth/callback", session_secret=secrets.token_urlsafe(48))
    app = create_app(settings)
    state["app"] = app
    servers = [uvicorn.Server(uvicorn.Config(idp, host="127.0.0.1", port=IDP_PORT, log_level="warning")),
               uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=API_PORT, log_level="warning", access_log=False))]
    print(f"stub IdP http://127.0.0.1:{IDP_PORT}  |  API http://127.0.0.1:{API_PORT}  |  sign in as alice@example.test / admin@example.test")
    await asyncio.gather(*(s.serve() for s in servers))


if __name__ == "__main__":
    asyncio.run(main())
