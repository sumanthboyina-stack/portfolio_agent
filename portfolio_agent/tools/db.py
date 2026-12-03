"""
Shared SQLite helpers used by all DB modules.

Provides:
  DB_PATH        — canonical path to portfolio.db
  db_conn()      — @contextmanager; calls optional setup(conn) then yields
  migrate_columns(conn, table, cols)  — generic ALTER TABLE helper
  safe_float(v)  — None-safe float that filters NaN
  to_json(v)     — serialize list/dict/str to JSON string (returns "[]" for empty)
  to_json_list(v)    — serialize to JSON list string
  from_json_list(raw) — parse JSON list string, fallback to CSV split
"""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional

DB_PATH: Path = Path(__file__).resolve().parents[2] / "data" / "portfolio.db"


def open_connection(path: Path | None = None, *, check_same_thread: bool = True) -> sqlite3.Connection:
    """
    The one place a SQLite connection to the app DB is opened.

    Enables WAL so the API, the worker and Streamlit can share the file (readers don't block the
    writer). ``journal_mode=WAL`` is persistent in the DB file; re-issuing it per connection is a
    cheap no-op once set. ``busy_timeout`` makes a contended write wait instead of failing at once.
    Row factory is ``sqlite3.Row``.
    """
    p = path or DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
    except sqlite3.DatabaseError:
        conn.close()
        raise
    return conn


@contextmanager
def db_conn(path: Path | None = None, *, setup: Callable[[sqlite3.Connection], None] | None = None):
    """
    Open a SQLite connection to *path* (default: DB_PATH), call *setup(conn)* if
    provided (create schema + migrate), commit, yield, then close.
    """
    conn = open_connection(path)
    if setup:
        try:
            setup(conn)
        except BaseException:
            # A failed setup must not leave this connection open holding a write lock for every other thread.
            try:
                conn.rollback()
            finally:
                conn.close()
            raise
    try:
        yield conn
    finally:
        conn.close()


def migrate_columns(
    conn: sqlite3.Connection,
    table: str,
    cols: list[tuple[str, str]],
) -> None:
    """
    Add any missing columns to *table*.

    *cols* is a list of (column_name, column_definition) pairs, e.g.
        [("model_name", "TEXT"), ("updated_at", "TEXT DEFAULT (datetime('now'))")]
    Silently skips columns that already exist.
    """
    existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col, defn in cols:
        if col not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {defn}")


def update_if_any(conn: sqlite3.Connection, table: str, where: str, update_sql: str, params: tuple | list = ()) -> int:
    """
    Run a one-time rename / backfill UPDATE only when some row matches `where`. These migrations run on EVERY connection, and a bare UPDATE
    takes the database write lock even when it changes nothing, so a connection opened while another holds a write transaction waited out
    the busy timeout (10 s) just to do nothing. The existence check is a plain read. Returns rows changed.
    """
    if conn.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1").fetchone() is None:
        return 0
    return conn.execute(update_sql, list(params)).rowcount


def safe_float(v: Any) -> Optional[float]:
    """Convert *v* to float, returning None for None, non-numeric, or NaN."""
    if v is None:
        return None
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def to_json(v: Any) -> str:
    """
    Serialize *v* to a JSON string.

    - list/dict   → json.dumps
    - falsy       → "[]"
    - valid JSON  → unchanged
    - other str   → json.dumps(str(v))
    """
    if isinstance(v, (list, dict)):
        return json.dumps(v)
    if not v:
        return "[]"
    try:
        json.loads(str(v))
        return str(v)
    except (json.JSONDecodeError, ValueError):
        return json.dumps(str(v))


def to_json_list(v: Any) -> str:
    """
    Serialize *v* to a JSON array string.

    - list        → json.dumps
    - falsy       → "[]"
    - valid JSON  → normalized to list
    - other str   → CSV-split into list
    """
    if isinstance(v, list):
        return json.dumps(v)
    if not v:
        return "[]"
    try:
        parsed = json.loads(str(v))
        return json.dumps(parsed if isinstance(parsed, list) else [str(parsed)])
    except (json.JSONDecodeError, ValueError):
        return json.dumps([s.strip() for s in str(v).split(",") if s.strip()])


def from_json_list(raw: str | None) -> list:
    """
    Parse a JSON list string, falling back to CSV split on decode failure.
    Returns [] for falsy input.
    """
    if not raw:
        return []
    try:
        result = json.loads(raw)
        return result if isinstance(result, list) else [str(result)]
    except (json.JSONDecodeError, ValueError):
        return [s.strip() for s in raw.split(",") if s.strip()]
