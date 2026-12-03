"""
Cursor pagination (requirement 16): `limit` <= 200 and an OPAQUE cursor.

The cursor is `base64url(json{o: offset, f: filter-fingerprint}) . HMAC`, signed with the server secret: a client cannot forge or
edit one, and a cursor minted for one filter set is refused for another (so paging cannot be used to splice two result sets).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Generic, Sequence, TypeVar

from fastapi import Query

from api.errors import BadRequest
from api.schemas.base import ApiModel

T = TypeVar("T")
MAX_LIMIT = 200
DEFAULT_LIMIT = 50


class Page(ApiModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None
    total: int


def limit_query(default: int = DEFAULT_LIMIT):
    return Query(default, ge=1, le=MAX_LIMIT, description="Page size (1-200)")


def cursor_query():
    return Query(None, max_length=256, description="Opaque cursor from a previous page's next_cursor")


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(secret: bytes, body: str) -> str:
    return _b64(hmac.new(secret, b"cursor:" + body.encode(), hashlib.sha256).digest())


def fingerprint(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:12]


def encode_cursor(secret: bytes, offset: int, fp: str) -> str:
    body = _b64(json.dumps({"o": offset, "f": fp}, separators=(",", ":")).encode())
    return f"{body}.{_sig(secret, body)}"


def decode_cursor(secret: bytes, cursor: str | None, fp: str) -> int:
    if not cursor:
        return 0
    try:
        body, sig = cursor.split(".")
        if not hmac.compare_digest(sig, _sig(secret, body)):
            raise ValueError
        data = json.loads(_unb64(body))
        if data.get("f") != fp or not isinstance(data.get("o"), int) or data["o"] < 0:
            raise ValueError
        return data["o"]
    except Exception:
        raise BadRequest("Invalid cursor.") from None


def paginate(items: Sequence[T], *, limit: int, cursor: str | None, secret: bytes, fp: str) -> tuple[list[T], str | None, int]:
    """Slice an already-ordered, already-owner-scoped sequence. Returns (page, next_cursor, total)."""
    offset = decode_cursor(secret, cursor, fp)
    page = list(items[offset: offset + limit])
    nxt = encode_cursor(secret, offset + limit, fp) if offset + limit < len(items) else None
    return page, nxt, len(items)
