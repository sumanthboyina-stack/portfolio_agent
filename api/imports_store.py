"""
Server-side drafts for the two-step holdings import (preview -> commit). A draft holds the PARSED rows (JSON, never the file, never pickled)
for one owner for 30 minutes and is single-use. Its id is a random 128-bit token; a draft belonging to another owner is indistinguishable from a
missing one.
"""

from __future__ import annotations

import dataclasses
import json
import secrets
import time

from portfolio_agent.tools.db import db_conn
from portfolio_agent.tools.holdings_import import ParsedUpload

TTL_SECONDS = 1800
MAX_DRAFTS_PER_OWNER = 5


def _schema(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS api_import_drafts (
        draft_id TEXT PRIMARY KEY, owner TEXT NOT NULL, payload TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_api_import_drafts_owner ON api_import_drafts(owner)")
    conn.commit()


def _db():
    return db_conn(setup=_schema)


def to_json(parsed: ParsedUpload) -> str:
    d = {"broker": parsed.broker, "securities": parsed.securities, "cash_rows": parsed.cash_rows, "filename": parsed.filename,
         "ticker_less": parsed.ticker_less, "warnings": parsed.warnings,
         "statement": dataclasses.asdict(parsed.statement) if parsed.statement is not None else None}
    return json.dumps(d, default=str)


def from_json(raw: str) -> ParsedUpload:
    d = json.loads(raw)
    st = d.get("statement")
    if st is not None:
        from portfolio_agent.tools.llm_holdings_parser import StatementParse
        from portfolio_agent.tools.pdf_statement import StatementMeta
        st = StatementParse(**{**st, "meta": StatementMeta(**st["meta"])})
    return ParsedUpload(broker=d["broker"], securities=d["securities"], cash_rows=d["cash_rows"], filename=d["filename"], statement=st,
                        ticker_less=d["ticker_less"], warnings=d["warnings"])


def create(owner: str, parsed: ParsedUpload, *, now: float | None = None) -> str:
    now = int(now or time.time())
    draft_id = secrets.token_urlsafe(16)
    with _db() as c:
        c.execute("DELETE FROM api_import_drafts WHERE expires_at < ?", (now,))
        old = c.execute("SELECT draft_id FROM api_import_drafts WHERE owner = ? ORDER BY created_at DESC", (owner,)).fetchall()
        for r in old[MAX_DRAFTS_PER_OWNER - 1:]:                   # keep the newest few; an owner cannot fill the table
            c.execute("DELETE FROM api_import_drafts WHERE draft_id = ?", (r[0],))
        c.execute("INSERT INTO api_import_drafts VALUES (?,?,?,?,?)", (draft_id, owner, to_json(parsed), now, now + TTL_SECONDS))
        c.commit()
    return draft_id


def load(owner: str, draft_id: str, *, now: float | None = None) -> ParsedUpload | None:
    now = int(now or time.time())
    if not draft_id or len(draft_id) > 64:
        return None
    with _db() as c:
        row = c.execute("SELECT payload FROM api_import_drafts WHERE draft_id = ? AND owner = ? AND expires_at >= ?",
                        (draft_id, owner, now)).fetchone()
    return from_json(row[0]) if row else None


def delete(owner: str, draft_id: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM api_import_drafts WHERE draft_id = ? AND owner = ?", (draft_id, owner))
        c.commit()
