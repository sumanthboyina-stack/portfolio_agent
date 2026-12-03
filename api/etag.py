"""ETag for versioned records (requirement 14). The tag is the row version in quotes; Phase 4 parses If-Match back into expected_version."""

from __future__ import annotations

from fastapi import Response


def etag_for(version: int | None) -> str:
    return f'"{int(version or 0)}"'


def set_etag(response: Response, version: int | None) -> None:
    response.headers["ETag"] = etag_for(version)
