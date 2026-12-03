# APEX cut-over: Streamlit → React + FastAPI

Target: three containers (`api`, `worker`, `web`) on **Azure Container Apps** (App Service for Containers works the same way), one HTTPS origin, secrets from Key Vault.
Local rehearsal: `cp deploy/.env.example .env`, fill it, `docker compose up --build`, open `https://localhost` (Caddy's internal CA; trust it or accept the warning).

## 1. Topology

| Service | Image | Runs | Notes |
|---|---|---|---|
| `web` | `deploy/Dockerfile.web` (Node build → Caddy) | SPA at `/` with history fallback; `/api/*` → `api:8000` | The only public service. CSP, HSTS, nosniff, Referrer-Policy on every response. |
| `api` | `deploy/Dockerfile.api` | `uvicorn api.main:create_app --factory` | Never published; reachable only from `web`. Non-root, read-only root fs, `cap_drop: ALL`. |
| `worker` | `deploy/Dockerfile.worker` | `python -m worker.runner` | Same `data/` and `logs/` volumes as the API. **Exactly one replica.** |

## 2. Hard constraints (read before scaling anything)

1. **SQLite lives on local disk, one API replica + one worker replica.** SQLite file locking over SMB (Azure Files) is unsafe: put `data/` on a local/managed disk (ACA: ephemeral is not enough; use a single-replica App Service with persistent storage, or a VM-backed disk). **Azure Files is for `logs/` only** (append-only, read by the SSE log tail). API and worker must run on the same host so they share the `data/` volume.
2. Rate limits and sessions' in-memory state are per process: do not run more than one API replica until the shared store (Redis) and PostgreSQL work in §8 exist.
3. HTTPS only: the `__Host-` cookies are `Secure`. Azure terminates TLS; run Caddy with `SITE_ADDRESS=:8080` behind it.
4. **Trusted proxy headers:** the API must trust `X-Forwarded-*` only from the proxy. Set `FORWARDED_ALLOW_IPS` to the web container / ingress address range, never `*` on a network other services can reach (compose uses `*` only because `api` publishes no port). Rate limiting keys on the client IP, so verify `request.client.host` is the real client, not the ingress, before go-live (`api/security/rate_limit.py::key_ip`; open item in `docs/security-debt.md`).

## 3. Configuration and secrets

Settings come from the environment only (`api/settings.py`). Store these in **Key Vault**, referenced by the container app through a **system-assigned managed identity** (role: Key Vault Secrets User); do not put them in the image, compose file or repo:

`ENTRA_CLIENT_SECRET`, `SESSION_SECRET` (≥ 32 random chars), model-provider keys (`GOOGLE_API_KEY`, `ANTHROPIC_API_KEY`, ...), notification credentials.
Plain settings: `ENV=prod`, `ALLOWED_HOSTS=<host>`, `ALLOWED_ORIGINS=https://<host>`, `ENTRA_CLIENT_ID`, `ENTRA_METADATA_URL`, `AUTH_REDIRECT_URI=https://<host>/api/v1/auth/callback`, `LLM_DAILY_CALL_LIMIT`.
`ENV=prod` refuses to boot half-configured (tested in `tests_api/test_auth.py`).

## 4. Entra ID

1. Add the new redirect URI **`https://<host>/api/v1/auth/callback`** (Web platform) to the app registration. Keep the old Streamlit `/oauth2callback` URI until step 7.
2. Use a confidential client (client secret in Key Vault); no implicit/hybrid flows.
3. First real sign-in is **untested** (all tests use a stub IdP): do it on staging with a real invited account, then an uninvited one (must get the one fixed message), then a disabled one.
4. Invite users with the existing admin tooling before cut-over; the first login binds issuer + subject.

## 5. Data and persistence

- `data/portfolio.db` and `logs/` are mounted volumes (`apex-data`, `apex-logs`). The API and worker create/migrate the schema on start; nothing else needs running.
- **Take a backup (`sqlite3 data/portfolio.db ".backup ..."`) before the first container start** on a copy of the production file, and rehearse the restore.
- Streamlit and the new API may both open the same DB file during parallel running (same host only). Keep the Streamlit app read-mostly during that period.

## 6. Pre-flight checklist

- [ ] CI green on the release commit (python, web, schema-drift, e2e, audit, semgrep, gitleaks, zap-baseline, docker-build).
- [ ] `docker compose up --build` serves the SPA and API on one HTTPS origin; `https://<host>/api/v1/health` is 200; the Playwright suite passes against it.
- [ ] Real Entra sign-in works for a member and an admin; an uninvited user is refused; logout ends the session.
- [ ] A real LLM chat turn and a Predict turn stream end to end through the SPA (never exercised with a live model).
- [ ] A Schedule job runs through the worker and its log tails live.
- [ ] Open decisions in `docs/security-debt.md` (Phase 9) answered.
- [ ] Backup taken and restore rehearsed.

## 7. Parallel run (two weeks) and removal

1. Deploy `api`, `worker`, `web` next to the running Streamlit app; give testers the new URL. Streamlit stays the system of record's fallback.
2. During the two weeks: compare Dashboard/Portfolio/Predictions numbers between the apps daily (`docs/parity/*.md` list the checks); watch API logs for 5xx/429; file differences as bugs.
3. Cut over: point the main hostname at `web`, stop the Streamlit process. Keep it stopped but deployable for one more week.
4. **Then remove, in one commit:** `web/` (pages, components, `rendering.py`), `run_web.sh`, `.streamlit/`, the `streamlit` line in `requirements.txt`, the Streamlit-only tests (those importing `web.*`: `tests/test_web_*`, `test_*_page*.py`, `test_chat_action_permission_banner.py`, ...) and `tests/test_no_direct_db_in_web.py`; revoke the old `/oauth2callback` redirect URI in Entra. `web/chat/rendering.py` is the only Streamlit-bound chat file left; the rest already lives in `portfolio_agent/chat/` (moved in Phase 11).

Rollback at any point before step 4 = repoint the hostname at Streamlit; the DB is shared, so no data migration is needed.

## 8. Future changes (not part of this cut-over)

- **PostgreSQL** to replace SQLite: removes the single-writer/single-host constraint, enables multiple API replicas and a shared store for sessions and rate limits (Redis). Separate change with its own migration plan.
- Pin GitHub Actions to commit SHAs; authenticated ZAP scan of the full stack; upgrade the ADK/litellm stack and clear the core-library advisories (see `docs/security-debt.md`).
