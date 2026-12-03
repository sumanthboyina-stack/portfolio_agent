"""
The jobs table: the queue between the API (which only enqueues) and the worker (which runs). Data layer only; services.job_service is the
authorized entry point. A job row is the single source of truth for its log file: the API never takes a path from a client.

  status: queued -> running -> succeeded | failed | cancelled   (queued -> cancelled if cancelled before it starts)
"""
from __future__ import annotations

import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from portfolio_agent.tools.db import db_conn

ACTIVE = ("queued", "running")
LOG_NAME_RE = re.compile(r"^[0-9]{8}_[0-9]{6}_[a-z_]{1,40}\.log$")
_ROOT = Path(__file__).resolve().parents[2]


def logs_dir() -> Path:
    return Path(os.environ.get("APEX_LOGS_DIR") or (_ROOT / "logs"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
        job_id           TEXT PRIMARY KEY,
        kind             TEXT NOT NULL,
        status           TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
        requested_by     TEXT NOT NULL,
        created_at       TEXT NOT NULL,
        started_at       TEXT,
        finished_at      TEXT,
        pid              INTEGER,
        exit_code        INTEGER,
        run_id           TEXT,
        log_name         TEXT,
        cancel_requested INTEGER NOT NULL DEFAULT 0,
        heartbeat_at     TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at)")
    conn.commit()


@contextmanager
def _db():
    with db_conn(setup=_schema) as c:
        yield c


def enqueue(kind: str, requested_by: str) -> dict:
    """Insert a queued job unless one is already queued/running (one at a time, as the Schedule page enforced by disabling the buttons).
    Returns the row, or raises ActiveJob."""
    job_id = secrets.token_hex(16)
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
            c.rollback()
            raise ActiveJob("a job is already queued or running")
        c.execute("INSERT INTO jobs (job_id, kind, status, requested_by, created_at) VALUES (?, ?, 'queued', ?, ?)",
                  (job_id, kind, requested_by, _now()))
        c.commit()
    return get(job_id)


class ActiveJob(RuntimeError):
    pass


def get(job_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id or ""):
        return None
    with _db() as c:
        r = c.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    return dict(r) if r else None


def list_jobs(limit: int = 200) -> list[dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()]


def request_cancel(job_id: str) -> dict | None:
    """queued -> cancelled immediately; running -> the worker sees cancel_requested and stops the process."""
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if r is None:
            c.rollback()
            return None
        if r["status"] == "queued":
            c.execute("UPDATE jobs SET status='cancelled', finished_at=?, cancel_requested=1 WHERE job_id=?", (_now(), job_id))
        elif r["status"] == "running":
            c.execute("UPDATE jobs SET cancel_requested=1 WHERE job_id=?", (job_id,))
        c.commit()
    return get(job_id)


# ── worker side ───────────────────────────────────────────────────────────────
def claim_next() -> dict | None:
    """Atomically take the oldest queued job (queued -> running). Only one worker can win a given row."""
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT job_id FROM jobs WHERE status='queued' ORDER BY created_at, rowid LIMIT 1").fetchone()
        if r is None:
            c.rollback()
            return None
        c.execute("UPDATE jobs SET status='running', started_at=?, heartbeat_at=? WHERE job_id=? AND status='queued'", (_now(), _now(), r["job_id"]))
        c.commit()
    return get(r["job_id"])


def set_started(job_id: str, *, pid: int, run_id: str, log_name: str) -> None:
    if not LOG_NAME_RE.match(log_name):
        raise ValueError("bad log name")
    with _db() as c:
        c.execute("UPDATE jobs SET pid=?, run_id=?, log_name=?, heartbeat_at=? WHERE job_id=?", (pid, run_id, log_name, _now(), job_id))
        c.commit()


def heartbeat(job_id: str) -> bool:
    """Touch the job; returns whether cancel was requested."""
    with _db() as c:
        c.execute("UPDATE jobs SET heartbeat_at=? WHERE job_id=?", (_now(), job_id))
        r = c.execute("SELECT cancel_requested FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        c.commit()
    return bool(r and r["cancel_requested"])


def finish(job_id: str, *, exit_code: int | None, cancelled: bool = False) -> None:
    status = "cancelled" if cancelled else ("succeeded" if exit_code == 0 else "failed")
    with _db() as c:
        c.execute("UPDATE jobs SET status=?, exit_code=?, finished_at=? WHERE job_id=?", (status, exit_code, _now(), job_id))
        c.commit()


def fail_orphans(is_alive) -> int:
    """At worker start: a 'running' job whose process is gone (worker or host died) can never finish; mark it failed."""
    n = 0
    with _db() as c:
        for r in c.execute("SELECT job_id, pid FROM jobs WHERE status='running'").fetchall():
            if not (r["pid"] and is_alive(r["pid"])):
                c.execute("UPDATE jobs SET status='failed', finished_at=? WHERE job_id=?", (_now(), r["job_id"]))
                n += 1
        c.commit()
    return n
