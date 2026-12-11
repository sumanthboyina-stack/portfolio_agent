"""Safari will not store Secure cookies on http://localhost, so ENV=dev with a localhost redirect issues plain (unprefixed, non-Secure) cookies.
Every other configuration keeps the hardened __Host- Secure cookies."""
from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app
from api.security import cookie_mode
from tests_api.conftest import make_settings


def _csrf_set_cookie(app, base: str) -> str:
    with TestClient(app, base_url=base, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/auth/me")
        return next(v for v in r.headers.get_list("set-cookie") if "csrf" in v.split("=")[0])


def test_plain_http_localhost_dev_uses_unprefixed_non_secure_cookies():
    try:
        app = create_app(make_settings(env="dev", allowed_hosts=["localhost"], allowed_origins=["http://localhost:5173"],
                                       auth_redirect_uri="http://localhost:5173/api/v1/auth/callback"))
        sc = _csrf_set_cookie(app, "http://localhost")
        assert sc.startswith("csrf=") and "secure" not in sc.lower() and "SameSite=strict" in sc
    finally:
        cookie_mode.configure(env="test", redirect_uri=None)


def test_dev_with_https_redirect_and_every_other_env_keep_host_cookies():
    for env, redirect in (("dev", "https://localhost/api/v1/auth/callback"), ("test", "http://localhost:5173/cb"), ("prod", "https://x.example/api/v1/auth/callback")):
        kw = dict(env=env, auth_redirect_uri=redirect)
        if env == "prod":
            kw.update(allowed_origins=["https://x.example"], allowed_hosts=["x.example"])
        app = create_app(make_settings(**kw))
        sc = _csrf_set_cookie(app, "https://testserver" if env != "prod" else "https://x.example")
        assert sc.startswith("__Host-csrf=") and "secure" in sc.lower(), (env, sc)
    cookie_mode.configure(env="test", redirect_uri=None)
