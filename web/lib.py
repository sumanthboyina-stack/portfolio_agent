"""
Shared web utilities — process health.

No database access lives in web/ (enforced by tests/test_no_direct_db_in_web.py): pages call
portfolio_agent services / views instead.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[1]


def pid_alive(pid: int) -> bool:
    """Return True if the process with *pid* is still running."""
    if not pid:
        return False
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    except OSError:
        return False
