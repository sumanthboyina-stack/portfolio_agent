"""
Job runner (replaces subprocess.Popen from the Streamlit Schedule page). It polls the jobs table, runs one job at a time as a child process with a
CONSTANT argv built from the job kind's spec (never from a client value, never through a shell), streams stdout+stderr to
logs/YYYYMMDD_HHMMSS_<label>.log, honours cancel requests, and records the exit status.

    python -m worker.runner            # forever
    python -m worker.runner --once     # drain the queue then exit (tests, cron)
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from portfolio_agent.services.job_kinds import KindSpec, spec_for
from portfolio_agent.tools import jobs_db as jdb

ROOT = Path(__file__).resolve().parents[1]
POLL_SECONDS = 2.0
HEARTBEAT_SECONDS = 5.0
KILL_GRACE_SECONDS = 15.0


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def build_argv(spec: KindSpec) -> list[str]:
    """Constant argv. CLI kinds run main.py with the spec's fixed flags; function kinds run worker.func with the enum VALUE."""
    if spec.cli is not None:
        return [sys.executable, "-u", str(ROOT / "main.py"), *spec.cli]
    return [sys.executable, "-u", "-m", "worker.func", spec.kind.value]


def run_one(job: dict, *, registry=spec_for, argv_builder=build_argv, now=datetime.now) -> None:
    spec = registry(job["kind"])
    ts = now().strftime("%Y%m%d_%H%M%S")
    run_id = f"{ts}_{spec.log_label}"
    log_name = f"{run_id}.log"
    logs = jdb.logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PIPELINE_RUN_ID": run_id, "PIPELINE_TRIGGER": "web"}
    with open(logs / log_name, "w", buffering=1) as log:
        proc = subprocess.Popen(argv_builder(spec), cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, env=env, shell=False)
        jdb.set_started(job["job_id"], pid=proc.pid, run_id=run_id, log_name=log_name)
        if sys.platform == "darwin" and os.path.exists("/usr/bin/caffeinate"):   # keep a Mac awake for the job's life (asyncio timeouts stall across sleep)
            try:
                subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(proc.pid)])
            except OSError:
                pass
        cancelled, last_beat, term_at = False, 0.0, None
        while proc.poll() is None:
            time.sleep(0.2)
            if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
                last_beat = time.monotonic()
                if jdb.heartbeat(job["job_id"]) and term_at is None:
                    cancelled, term_at = True, time.monotonic()
                    proc.terminate()
            if term_at is not None and time.monotonic() - term_at > KILL_GRACE_SECONDS:
                proc.kill()
        jdb.finish(job["job_id"], exit_code=proc.returncode, cancelled=cancelled)


def drain(**kw) -> int:
    n = 0
    while (job := jdb.claim_next()) is not None:
        try:
            run_one(job, **kw)
        except Exception:                                     # a bad job must never take the worker down
            jdb.finish(job["job_id"], exit_code=None)
        n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    jdb.fail_orphans(pid_alive)
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    if "--once" in argv:
        drain()
        return 0
    while not stop["now"]:
        if not drain():
            time.sleep(POLL_SECONDS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
