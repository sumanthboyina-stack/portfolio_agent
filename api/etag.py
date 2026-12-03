"""ETag for versioned records (requirement 14). The tag is the row version in quotes; Phase 4 parses If-Match back into expected_version."""

from __future__ import annotations

import re

from fastapi import Header, Response

from api.errors import BadRequest, PreconditionRequired


def etag_for(version: int | None) -> str:
    return f'"{int(version or 0)}"'


def set_etag(response: Response, version: int | None) -> None:
    response.headers["ETag"] = etag_for(version)


_IF_MATCH = re.compile(r'^(?:W/)?"([0-9]{1,12})"$')


def if_match_version(if_match: str | None = Header(None, alias="If-Match", max_length=40)) -> int:
    """Dependency for PUT/PATCH/DELETE on a versioned record: the ETag the client last saw, as expected_version.
    Missing -> 428. Malformed (or '*', which would mean "any version") -> 400. A STALE value -> the service raises VersionConflict -> 412."""
    if if_match is None or not if_match.strip():
        raise PreconditionRequired("This change needs the version you loaded (If-Match header).")
    m = _IF_MATCH.match(if_match.strip())
    if not m:
        raise BadRequest("If-Match must be an ETag previously returned by the API.")
    return int(m.group(1))
