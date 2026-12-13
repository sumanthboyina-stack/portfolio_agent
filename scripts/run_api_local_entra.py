"""Run the real API locally against YOUR data/portfolio.db with real Microsoft (Entra) sign-in, reading the Entra settings from the environment / .env.

    .venv/bin/python scripts/run_api_local_entra.py          # API on 127.0.0.1:8000 (secrets are read, never printed)
    cd web-react && npm run dev -- --host localhost          # SPA on http://localhost:5173, proxies /api to the API

One-time setup in Entra (App registrations -> your app -> Authentication -> Web): add the redirect URI
    http://localhost:5173/api/v1/auth/callback
Use Chrome or Firefox: Safari refuses Secure cookies on http://localhost.
Local use only: production takes these values from the environment / Key Vault (docs/cutover.md).
"""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
_REQUIRED = ("ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "ENTRA_METADATA_URL")
_missing = [k for k in _REQUIRED if not os.environ.get(k)]
if _missing:
    sys.exit("Set these in .env or the environment: " + ", ".join(_missing))
web = os.environ.get("WEB_ORIGIN", "http://localhost:5173")
env = {
    **os.environ,
    "ENV": "dev",                                    # prod insists on an https redirect URI; dev allows http://localhost (and serves /docs). Local use only.
    "ALLOWED_HOSTS": "localhost,127.0.0.1",
    "ALLOWED_ORIGINS": web,
    "ENTRA_CLIENT_ID": os.environ["ENTRA_CLIENT_ID"],
    "ENTRA_CLIENT_SECRET": os.environ["ENTRA_CLIENT_SECRET"],
    "ENTRA_METADATA_URL": os.environ["ENTRA_METADATA_URL"],
    "AUTH_REDIRECT_URI": f"{web}/api/v1/auth/callback",
    # A new random secret each start: restarting signs everyone out (fine locally). Set SESSION_SECRET to keep sessions across restarts.
    "SESSION_SECRET": os.environ.get("SESSION_SECRET") or secrets.token_urlsafe(48),
}
print(f"API on http://127.0.0.1:8000 (real Entra, redirect {env['AUTH_REDIRECT_URI']}); data: {ROOT / 'data' / 'portfolio.db'}")
os.chdir(ROOT)
os.execvpe(sys.executable, [sys.executable, "-m", "uvicorn", "api.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000",
                            "--no-access-log", "--no-server-header"], env)
