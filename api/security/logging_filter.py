"""
Log redaction (requirement 29). Logs may carry the owner id, short hashes and the request id -- never tokens, cookies,
secrets, e-mail addresses or raw OIDC subjects. A LogRecord factory (not a handler filter) is used so it covers every
logger in the process, including uvicorn's and portfolio_agent's, whatever handlers they use.
"""

from __future__ import annotations

import logging
import re

from api.security.request_id import request_id_var

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]*"), "[jwt]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}"), r"\1 [redacted]"),
    (re.compile(r"(?i)\b(set-cookie|cookie|authorization)\b(['\"]?\s*[:=]\s*['\"]?)[^\r\n'\"]+"), r"\1\2[redacted]"),
    (re.compile(r"__Host-[A-Za-z0-9_\-]+=[^;\s'\"]+"), "__Host-[redacted]"),
    # OIDC callback / token query parameters
    (re.compile(r"(?i)([?&](?:code|state|session_state|id_token|access_token|refresh_token|token|nonce|client_secret|code_verifier)=)[^&\s]+"), r"\1[redacted]"),
    # key=value / key: value secrets
    (re.compile(
        r"(?i)\b(client_secret|session_secret|password|passwd|api[_-]?key|secret|id_token|access_token|refresh_token|code_verifier|token)\b(['\"]?\s*[:=]\s*['\"]?)[^&\s'\",;}]+"
    ), r"\1\2[redacted]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[email]"),
]


def redact(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text


_installed = False
_FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"


def install_log_redaction() -> None:
    """Idempotent: wrap the process-wide record factory so every record is redacted and tagged with the request id."""
    global _installed
    if _installed:
        return
    base = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = base(*args, **kwargs)
        try:
            record.msg = redact(record.getMessage())
            record.args = None
            if record.exc_info and not record.exc_text:
                record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        except Exception:  # never let redaction break logging
            record.msg, record.args = "[unloggable message]", None
        record.request_id = request_id_var.get()
        return record

    logging.setLogRecordFactory(factory)
    _installed = True


def configure_logging(level: int = logging.INFO) -> None:
    install_log_redaction()
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
    root.setLevel(level)
