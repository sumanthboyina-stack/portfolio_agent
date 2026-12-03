"""
Public "request access" intake. It must look identical whatever the address is (new, already requested, already invited), so the caller can
never use it to learn who has an account. Returns nothing; a human reviews pending rows.
"""

from __future__ import annotations

import re

from portfolio_agent.tools import access_requests_db as ardb
from portfolio_agent.tools import auth_users_db as udb

MAX_PENDING = 500                      # a flood of requests cannot grow the review queue without bound
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,24}$")


def valid_email(email: str) -> bool:
    return bool(_EMAIL.match(email or "")) and len(email) <= 254


def request_access(name: str, email: str, message: str = "") -> None:
    email_l = email.strip().lower()
    try:
        if any(u.email.lower() == email_l for u in udb.list_users()):
            return                                              # already has access: stay silent
        pending = ardb.list_requests("pending")
        if len(pending) >= MAX_PENDING or any(r.email.lower() == email_l for r in pending):
            return
        ardb.submit_request(name, email, message)
    except Exception:
        return                                                  # storage trouble must not change the response either
