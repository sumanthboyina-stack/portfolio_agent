#!/bin/bash
# Launch the APEX API (FastAPI BFF) on 127.0.0.1:8000. Configuration comes from the environment only (see api/settings.py).
# --no-access-log: uvicorn's access line includes the query string (OIDC code/state); the app logs path-only access lines.
# --proxy-headers: trust X-Forwarded-* only from FORWARDED_ALLOW_IPS (default: the local reverse proxy).
cd "$(dirname "$0")" || exit 1
PY=".venv/bin/python"; [ -x "$PY" ] || PY="python"
exec "$PY" -m uvicorn api.main:create_app --factory \
    --host "${API_HOST:-127.0.0.1}" --port "${API_PORT:-8000}" \
    --no-access-log --no-server-header --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
