"""Container healthchecks (stdlib only). `api`: GET /api/v1/health with a Host the TrustedHost middleware accepts. `worker`: the jobs table opens."""
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # run as `python deploy/healthcheck.py`: /app is not on the path otherwise

if sys.argv[1:] == ["api"]:
    host = (os.environ.get("ALLOWED_HOSTS", "localhost").split(",")[0].strip()) or "localhost"
    req = urllib.request.Request(f"http://127.0.0.1:{os.environ.get('API_PORT', '8000')}/api/v1/health", headers={"Host": host})
    sys.exit(0 if urllib.request.urlopen(req, timeout=4).status == 200 else 1)
if sys.argv[1:] == ["worker"]:
    from portfolio_agent.tools import jobs_db

    jobs_db.list_jobs(1)          # raises (-> unhealthy) if the shared SQLite file cannot be opened
    sys.exit(0)
sys.exit(2)
