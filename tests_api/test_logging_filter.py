"""Requirement 29: logs never carry tokens, cookies, secrets, e-mail addresses; they do carry the request id."""
from __future__ import annotations

import logging

import pytest

from api.security.logging_filter import install_log_redaction, redact
from api.security.request_id import request_id_var

JWT = "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhYmMxMjMiLCJlbWFpbCI6ImFAYi5jb20ifQ.c2lnbmF0dXJlLXZhbHVl"


@pytest.mark.parametrize("raw,secret", [
    (f"id_token {JWT}", JWT),
    (f"Authorization: Bearer abcDEF123456789xyz", "abcDEF123456789xyz"),
    ("Cookie: __Host-apex_session=AbCdEf0123456789; __Host-csrf=zzzz1111", "AbCdEf0123456789"),
    ("set-cookie: __Host-apex_session=AbCdEf0123456789; Path=/; HttpOnly", "AbCdEf0123456789"),
    ("GET /cb?code=SECRETCODE123&state=STATEVALUE9 HTTP/1.1", "SECRETCODE123"),
    ("GET /cb?code=SECRETCODE123&state=STATEVALUE9 HTTP/1.1", "STATEVALUE9"),
    ("client_secret=hunter2hunter2", "hunter2hunter2"),
    ("{'password': 'p4ssw0rd-long'}", "p4ssw0rd-long"),
    ("refresh_token: r3fr3sh-abc", "r3fr3sh-abc"),
    ("login by sumanth.boyina@example.com ok", "sumanth.boyina@example.com"),
    ("x-api-key=AKIA1234567890ABCDEF", "AKIA1234567890ABCDEF"),
    ("code_verifier=VERIFIERVALUE123", "VERIFIERVALUE123"),
])
def test_redact_removes_secret(raw, secret):
    assert secret not in redact(raw)


@pytest.mark.parametrize("text", ["owner=u_1a2b3c4d hash=9f2c1e77 request done", "error code: 404 on /api/v1/health", "tokens used: 15"])
def test_redact_leaves_benign_text_alone(text):
    assert redact(text) == text


def test_record_factory_redacts_args_exc_and_adds_request_id(caplog):
    install_log_redaction()
    install_log_redaction()  # idempotent
    log = logging.getLogger("apex.test")
    tok = request_id_var.set("a" * 32)
    try:
        with caplog.at_level(logging.INFO, logger="apex.test"):
            log.info("user %s logged in with token=%s", "a@b.com", "tok-123456789")
            try:
                raise RuntimeError("failed for b@c.org with password=hunter2hunter2")
            except RuntimeError:
                log.exception("boom")
    finally:
        request_id_var.reset(tok)
    text = "\n".join(r.getMessage() + (r.exc_text or "") for r in caplog.records)
    for leak in ("a@b.com", "tok-123456789", "b@c.org", "hunter2hunter2"):
        assert leak not in text
    assert all(r.request_id == "a" * 32 for r in caplog.records)


def test_access_log_never_contains_the_query_string(client, caplog):
    with caplog.at_level(logging.INFO, logger="api.access"):
        client.get("/api/v1/health?code=SECRETCODE123&state=abc")
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "/api/v1/health" in msgs and "SECRETCODE123" not in msgs and "?" not in msgs
