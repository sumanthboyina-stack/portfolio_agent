"""
Cookie naming / Secure flag, decided once at app start.

Production (and tests) use the hardened `__Host-` cookies: Secure, Path=/, no Domain. Safari (unlike Chrome and Firefox) will not store a
Secure cookie on plain http://localhost, so the sign-in transaction cookie never arrives and login fails there. For LOCAL DEVELOPMENT ONLY
(ENV=dev AND a localhost redirect URI) the same cookies are issued without the prefix and without Secure. Nothing else about them changes
(HttpOnly, SameSite, signed CSRF token, Origin check, server-side session).
"""

from __future__ import annotations

from urllib.parse import urlsplit

_plain_http_dev = False


def configure(*, env: str, redirect_uri: str | None) -> None:
    global _plain_http_dev
    host = urlsplit(redirect_uri or "").hostname
    _plain_http_dev = env == "dev" and (redirect_uri or "").startswith("http://") and host in ("localhost", "127.0.0.1")


def secure() -> bool:
    return not _plain_http_dev


def name(host_prefixed: str) -> str:
    """'__Host-apex_session' -> 'apex_session' in plain-http local dev; unchanged otherwise."""
    return host_prefixed.removeprefix("__Host-") if _plain_http_dev else host_prefixed
