"""Phase 0: every app-DB connection runs in WAL mode (API, worker and Streamlit share one file)."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from portfolio_agent.tools import db as dbmod


def _mode(conn) -> str:
    return conn.execute("PRAGMA journal_mode").fetchone()[0].lower()


def test_open_connection_enables_wal(tmp_path):
    with closing(dbmod.open_connection(tmp_path / "t.db")) as c:
        assert _mode(c) == "wal"
        assert c.execute("PRAGMA busy_timeout").fetchone()[0] >= 10000


def test_db_conn_enables_wal(tmp_path):
    with dbmod.db_conn(tmp_path / "t.db") as c:
        assert _mode(c) == "wal"


def test_wal_is_persistent_in_file(tmp_path):
    with dbmod.db_conn(tmp_path / "t.db"):
        pass
    with closing(sqlite3.connect(str(tmp_path / "t.db"))) as raw:
        assert _mode(raw) == "wal"


def test_reader_not_blocked_by_open_write_transaction(tmp_path):
    p = tmp_path / "t.db"
    with dbmod.db_conn(p) as w:
        w.execute("CREATE TABLE x(a)")
        w.commit()
        w.execute("INSERT INTO x VALUES (1)")  # uncommitted write
        with dbmod.db_conn(p) as r:
            assert r.execute("SELECT COUNT(*) FROM x").fetchone()[0] == 0
