# Security debt

Deferred or inherited items, each with a reason and the phase that closes it. Phase 0 only moves code (no behaviour
change), so the existing Streamlit authz gaps below are recorded, not fixed, there. The API must not reproduce them.
Full detail and file references: [api-inventory.md](api-inventory.md#cross-cutting-findings-the-api-must-not-inherit).

| Item | Why deferred | Closes in |
|---|---|---|
| Prediction drill-down reads other owners' private forecasts (`_load_ticker_history`, `get_score_change_breakdown`) | Phase 0 forbids behaviour changes; fixed where the API endpoint is built | Phase 3 (two-owner test) |
| Watchlist writes as `LOCAL_OWNER`; Opportunity Engine reads every owner's watchlist | Same | Phase 3/4 |
| Holdings import preview built without caller context | Same | Phase 4 |
| Unscoped price refresh / history repair / backfill; `import_runs` has no owner | Needs a scoping decision | Phase 4 |
| Shared-instrument classification override affects all holders | Needs a product decision (per-owner vs admin) | Phase 4 |
| Missing row versions on most writes (req. 14) | Needs schema/service work | Phase 4 |
| Raw account numbers in selection keys / session state | UI-internal today; API uses opaque ids | Phase 3 |
| Unescaped HTML from user/LLM/DB text in Streamlit | Streamlit stays until cutover; React renders Markdown through DOMPurify | Phase 6/8/9, removed with `web/` in Phase 11 |
| Holdings upload size cap missing | Streamlit path unchanged | Phase 4 |
| Chat: no rate limit, length cap or LLM budget; write-on-read clearance record | Phase 6 scope | Phase 6 |
| Schedule: unchecked `log_file` path read; no audit of who launched a job | Replaced by the jobs table + worker | Phase 5 |
| SQLite WAL over a network filesystem (Azure Files/SMB) is unsafe | Deployment decision, not code | Phase 11: keep `data/` on a local/managed disk, Azure Files for `logs/` only |
| 2 failing tests on a clean tree: `tests/test_scheduler_notifications.py` (`..._count_once_in_validation_...`, `..._cohort_collapse_...`) | Pre-existing, unrelated to Phase 0 | Unowned: needs triage |

## Added in Phases 1-2 (API)

| Item | Why deferred | Closes in |
|---|---|---|
| Rate limiter state is in-memory (slowapi `memory://`): correct for one API process, per-replica when scaled out | One replica at cutover; a shared store (Redis) is infrastructure, not code | Phase 11 `docs/cutover.md`: run one API replica, or add Redis before scaling |
| `api_sessions.ua_hash` is recorded but not enforced (a User-Agent is attacker-copyable and changes on browser updates) | Enforcing it adds forced re-logins for no real protection | Revisit only if session theft is observed |
| Expired `api_sessions` / `api_login_txn` rows are purged opportunistically at login, not by a scheduler | Volume is tiny at this scale | Phase 5 worker can add a periodic purge |
| Service `ValueError` is mapped to a generic 422 with no message (messages can name columns/paths) | The UI needs readable validation messages for writes | Phase 4: client-safe `DomainError` |
| `/auth/me` re-reads the allow-list on every call (stricter than the 300 s window) | Intentional; costs one indexed lookup | none needed |
| A user disabled mid-session keeps non-admin API access for up to 300 s (admin routes are cut immediately: `is_admin_owner` checks `enabled` per call) | This is the specified re-check window | accepted by design |
| Entra `email` claim only (no `preferred_username` fallback), exactly like `web/auth.py` | Parity: binding an account by a mutable claim would be weaker | none needed |
| `joserfc` instead of `authlib.jose` for JWT validation | `authlib.jose` is deprecated upstream; `joserfc` is Authlib's own successor and already installed with it | none needed (pinned) |

## Phase 3 - read endpoints (2026-12-02)

Fixed while building the endpoints (each has a two-owner or repro test in tests_api/):
- Inventory 10: `validation_view._compute_filtered_metrics` treated an empty ticker list as "no filter" (an owner with no book saw the whole
  shared book as "My Portfolio"). It is now `AND 0`.
- Inventory 11: `lookback` was interpolated into SQL text. It is an int, range-checked, and a bound parameter.
- Inventory 16: `/health-card` calls `get_health_view(take_snapshot=False)`. A GET never writes.
- Inventory 19: the predictions list returns an empty page for an empty table (the Streamlit page still crashes; strict xfail stays until Phase 9).
- Prediction drill-down scope gap: `_load_ticker_history` and `get_score_change_breakdown` now take `owner` and return shared rows plus that
  owner's OWN private forecasts only. `dashboard_view` and `attention_view` queries are shared-scope only.
- Dashboard "Discovered signals" excluded tickers on EVERY owner's watchlist; it now uses the viewer's own.
- Opportunity ranking is per viewer (`get_daily_opportunities(holdings=<own book>)`) with `compliance_label` (moved to core:
  services/views/compliance_label.py; engine_tools re-imports it).

Deferred (nothing here is reachable through the API yet):
- `/dashboard` is DB-only. The queue builder, fired feed, live macro strip and trending-opportunity fetch (web/app.py `_build_queue`,
  `_build_fired_feed`, `_macro`) move to core with the Phase 9 dashboard port; macro will be a separate cached public-data endpoint.
- `/performance` (benchmark network calls) and the ledger GETs: Phase 4 / 9.
- Push-setup (the ntfy topic is a secret) is not on any GET; it arrives as an explicit POST in Phase 4.
- Profile has no row version yet, so no ETag until Phase 4 adds it with the write endpoints.
- Still open from the inventory: Streamlit watchlist writes use LOCAL_OWNER; import preview `build_plan` without `context=`.

## Phase 4 - write endpoints and uploads (2026-12-03)

Closed (each with a repro/two-owner test):
- Row versions: `user_profile.version`, `investment_goals.version` (bumped on every update, `expected_version` on the service writers) and
  `expected_version` on `archive_account` / `restore_account` / `delete_account_permanently` / `set_account_lot_method`. A stale `If-Match` is 412.
- Watchlist was keyed by ticker alone, so only ONE owner could watch a ticker (a second owner's add was silently ignored) and the legacy
  writers always wrote `LOCAL_OWNER`. It is now keyed `(owner, ticker)` (idempotent migration), with `add_tickers_for(ctx)` /
  `remove_tickers_for(ctx)`; the ctx-less functions are scoped to `LOCAL_OWNER` only. The Streamlit pages still call those until Phase 11.
- Import preview built its plan without `context=`; the API passes the caller's context to `build_plan` and `commit_plan`.
- Uploads: 10 MiB cap (413 before parsing; a chunked/lying body is cut off), extension allow-list (csv/xlsx/pdf; legacy .xls refused),
  magic bytes must agree with the extension, XLSX zip-bomb guard (entries, uncompressed size, ratio, path traversal), 5000-row cap. Bytes stay
  in memory (nothing is written to disk by us, so there is nothing to clean up or serve back); the client filename is never stored or echoed.
  JSON bodies are capped at 1 MiB. The holdings draft stores parsed rows as JSON (never the file, never pickled), 30 min, single-use,
  bound to its owner, newest 5 per owner.
- Domain conflicts map to 409 and stale versions to 412 with FIXED wording (service messages can carry an account number).

Deliberate exceptions to "PUT/PATCH/DELETE need If-Match" (the record is not versioned and the change is an idempotent per-owner toggle):
notification contacts (add / remove / opt-out / opt-in), routing cells, notification preferences, watchlist and restricted-list rows. They use
POST/DELETE without If-Match. The ledger is append-only: entries are POSTs and a mistake is a void. Investor profile / quiz / reserve are
POST commands over history-style rows (superseded, not updated in place).

Deferred, with the reason:
- Instrument classification override and synthetic-CIT creation: `instruments` is a SHARED table, so one owner's override changes every
  owner's classification. Needs a decision (per-owner override table vs admin-only), so it is NOT exposed. Open since Phase 0.
- Price refresh / repair / backfill triggers: unscoped by nature, they become admin job kinds in Phase 5.
- `/performance` (live benchmark calls) and ledger summary / closures GETs: Phase 9 with their pages.
- Profile `disclaimer_accepted_at`, switch-to-ledger / switch-to-snapshot / reconcile / rebuild: ported with the Portfolio page (Phase 9).
- A per-user upload rate limit; the 10 MiB body cap and the 5-draft cap bound abuse for now.
- Holdings import of Excel/PDF calls the LLM parser (network); the commit uses the stored parsed rows, so preview and commit cannot differ.

## Phase 5 - admin and worker (2026-12-03)
- **Admin gate.** Every `/api/v1/admin/*` route depends on `make_admin_dep` (session + enabled + role=admin). `tests_api/test_admin_matrix.py` walks `app.routes` and asserts member -> 403, anonymous -> 401, and CSRF required on every admin write.
- **Job kinds are an allow-list.** The request carries an enum VALUE; the runner builds a constant argv (`main.py` with fixed flags, or `python -m worker.func <kind>`), `shell=False`. No client string reaches a command line. One queued/running job at a time (409); trigger limit 5/hour/admin.
- **Log tail.** The path comes from the job row only: name regex, resolved path must be a regular file directly under the logs dir, symlinks refused. SSE, 2 h cap, lines truncated at 4000 chars.
- **Admin can attach an owner on invite.** `POST /admin/users` accepts an optional `owner`, i.e. an admin can bind an email to an existing owner's data (needed to claim LOCAL_OWNER data). Audited (email hashed). Accepted risk: admins are trusted with this.
- **Database viewer** accepts a query NAME from a closed set plus validated dates/tier/limit; no client SQL. Predictions are shared-scope only. Holdings are exposed as COUNTS only; an admin cannot browse other owners' positions through the API.
- **Unversioned admin write:** `PUT/DELETE /admin/pipeline-skip/{ticker}` (idempotent shared row, no If-Match), same class as the Phase 4 exceptions.
- **Deferred:** Validation QA exposes models / rolling metrics / outcomes only; the other tabs are ported in Phase 9. `backfill-plans` / sims job kinds with `--since` deferred. Instrument classification override / synthetic-CIT creation not exposed (shared `instruments` table; needs a per-owner vs admin-only decision).
- **Operations.** Jobs run in separate processes (pipeline state is process-global). `python -m worker.runner` must be running for queued jobs to start; `fail_orphans` marks dead-PID jobs failed.

## Phase 6 - chat (2026-12-03)
- **Same engine, no thread + Queue.** `portfolio_agent/chat/orchestration.py` now exposes `chat_agent_run` / `apex_run` as coroutines (the Streamlit entry points `_run_chat_agent_thread` / `_run_apex_thread` still wrap them on a private loop). The API consumes them through `web/chat/stream.iter_events` (async generator; a client disconnect cancels the runner). Blocking tool calls, DB writes and gap-filling run via `asyncio.to_thread`.
- **Owner isolation.** Sessions are owner-scoped in `chat_db`; a foreign or missing id is the same 404. The tool `owner` / `ctx` come from the verified session; the model cannot set them (tests: schemas carry no owner/account params, `_execute_chat_tool` strips them, unknown tool names do nothing). Ticker recognition reads only this caller's watchlist/holdings (`portfolio_agent/chat/tickers.py`); the plan card's "prior prediction" is shared-scope only (the Streamlit page's default includes private rows of every owner).
- **Read-only tools.** Allow-list by name (no write verbs) is test-enforced; `simulate_hypothetical_trades` is a pure what-if. A chat turn is tested to leave positions / accounts / transactions unchanged even when the model requests write-named tools. A predict turn stores a PRIVATE forecast (`owner_scope=user:<owner>`).
- **Caps.** Message 1-4000 chars; 200 messages per conversation and 200 conversations per owner (409); one running turn per conversation (409; a stale marker expires after 10 min); rate limit 20/min/owner; daily budget `LLM_DAILY_CALL_LIMIT` (default 200 units/owner/UTC day; chat turn = 1, analyst panel = 5 per ticker, max 3 tickers) -> 429 with Retry-After, checked BEFORE the stream starts. A refused turn stores nothing and calls no model.
- **Errors.** The client gets a fixed message; the exception goes to the server log only (no provider text, keys or paths).
- **Known gaps.** (a) The budget is spent when a turn starts, including a turn that then fails or is cancelled. (b) The one-turn-per-conversation marker and the rate limiter are in-process (single replica). (c) A cancelled turn stores the user message but no assistant message. (d) `api/` imports `web.chat.*` (no Streamlit in that path, test-enforced); Phase 11 moves it to `portfolio_agent/chat/` when `web/` is deleted. (e) `portfolio_agent/chat/tickers.py` duplicates the helpers in the Streamlit page until then. (f) The predict flow's gap-fill and deliberation are not individually budgeted beyond the 5-unit price. (g) Message text is Markdown from a model: the SPA must sanitize (DOMPurify, Phase 9).

## Phase 7 - public endpoints (2026-12-03)
- **Only three public routes**, test-enforced: `POST /public/access-requests`, `GET /public/unsubscribe`, `POST /public/unsubscribe`. None returns an address, name, owner or reason.
- **Access requests:** always 202 `{"status":"accepted"}` whether the address is new, already pending, already invited, or the queue is full (500 pending cap); storage errors are swallowed so they cannot change the response. Input shape errors are 422 (they say nothing about existence). 3/hour/IP, CSRF + Origin required (the Register dialog gets its token from `GET /auth/me`).
- **Unsubscribe:** GET only checks (`{valid}`) and never opts anyone out (mail scanners fetch links). POST performs it: RFC 8058 form body `List-Unsubscribe=One-Click` with the token in the URL, or JSON `{token}` from the SPA confirm button. Every bad-token case (missing, malformed, oversized, forged, unknown contact, wrong body/content type) returns the same 200 body. Opts out ONE contact; idempotent; audited by the existing service. 10/min/IP on each route.
- **CSRF exemption** is exactly `/api/v1/public/unsubscribe` (both methods; the signed token is the credential). The token is in the query string; the access log records the path only (test-enforced).
- **Email:** `notification_senders.unsubscribe_post_url` + `Message.unsubscribe_post_urls` emit `List-Unsubscribe: <https .../api/v1/public/unsubscribe?token=...>, <page url>` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (https only; otherwise the old header is unchanged).
- **Accepted / open:** (a) the signed token has no expiry or nonce (pre-existing design; it can only stop emails to one address). (b) The rate limiter is per process (single replica). (c) Behind the proxy, IP keying needs the real client IP forwarded (Phase 11: trusted proxy headers, not blindly `X-Forwarded-For`). (d) Anyone can enqueue a request with someone else's email (it only creates a pending row for a human to review; no mail is sent to that address).

## Phase 8 - React scaffold (2026-12-03)
- **Stack pinned exactly** (`web-react/package.json`, `save-exact`, lockfile committed; `npm audit` clean at high). TypeScript is 5.9.x (not 6) because `openapi-typescript` 7 peers `^5`; ESLint is 9.x because `eslint-plugin-jsx-a11y` / `eslint-plugin-react` do not yet support 10. Revisit at upgrade time.
- **Enforced by lint (and a test that proves the rules fire):** no `localStorage`/`sessionStorage` (31); `dangerouslySetInnerHTML`/`innerHTML` only in `src/lib/sanitize.tsx` (32); no raw `fetch` outside `src/api/client.ts` (33).
- **BFF holds:** the SPA never sees a token; sign-in is a full-page navigation to `/api/v1/auth/login`; the session cookie is HttpOnly (the e2e test asserts it is not readable and storage is empty).
- **Dev stub IdP** (`scripts/dev_stack.py`) auto-approves sign-in. It binds to 127.0.0.1 and refuses to start unless `ENV=dev`; it must never be deployed. Real Entra sign-in is still untested (needs the registered redirect URI).
- **Not done yet / for Phase 9:** Plotly (`react-plotly.js`) is not installed until a chart is ported; the self-hosted Material Symbols font is 5.4 MB (subset it to the icons used before cutover); pages are placeholders; Playwright runs Chromium only; the committed `src/api/schema.d.ts` must be regenerated (`npm run gen:api`) whenever a route or model changes (CI check in Phase 10). Nav visibility: Schedule, Validation QA, Database and Restricted List are shown to admins only because their API routes are admin-only; the Streamlit nav showed Schedule and Validation QA to everyone, so Phase 9 must confirm the intended access.

## Phase 9 - pages ported (2026-12-03)
All eleven pages exist in `web-react/src/pages/*` with a checklist each in `docs/parity/` (unchecked items carry their reason). Four agents ported them in parallel; the lead integrated and re-ran every suite.
- **New read endpoints** (all owner-scoped via ctx, two-owner tests each): `portfolio/trend`; `dashboard/queue`, `dashboard/macro`; `predictions-board[/{ticker}[/prices]]`; `validation-board[/history|/plans|/cap-banner]`; `investor/options`, `opportunities/context`; `admin/schedule/{overview,runs}`, `admin/database/dates`, `admin/validation-qa/{meta,trends,calibration,postmortems,versions,roles,instrument-types}`; `chat/ticker-context/{ticker}`.
- **New writes:** `POST /validation-board/cap-mode` (admin only; Streamlit showed it to everyone and errored for members), `POST /profile/disclaimer` (If-Match), `PUT` and `DELETE /investor/allocation` - **unversioned** (per-owner idempotent state, same class as the other investor writes).
- **Upload:** `api.upload` in `src/api/client.ts` (multipart) replaces a per-page helper, so every request still goes through the one wrapper.
- **Nav:** Schedule, Validation QA and Database are admin-only (their Streamlit pages denied members anyway). Restricted List is a personal list, so it is visible to every member (Streamlit hid the entry); its Pipeline Skip section is admin-only.
- **Decisions still open:** (1) classification override and ticker-less fund forms act on the shared `instruments` table (one owner's edit would affect all owners): not exposed. (2) Refresh prices / repair legacy history / estimate missing history are all-owner writers: not exposed (they are admin job kinds). (3) the import-history table is skipped because `import_runs` has no owner column. (4) Validation QA's heavy tabs (baselines, ranking detail, models, FLAT diagnostic, calibration table, equity curve, scoring snapshots) need `build_horizon_reports` or price history: decide on caching before porting.
- **GETs never call the network:** benchmark comparisons, live "% since first flagged" and company names are "—" or omitted; Streamlit made live lookups while rendering. Chat's ticker context no longer writes a policy decision while reading.
- **Chat:** no real LLM stream has run through the SPA; its tests use fixtures and a stubbed POST (`docs/parity/chat.md`). The streaming POST helper carries one documented eslint-disable for `fetch`.
- **Dev seeds** for dashboard/portfolio are not idempotent (a second run fails with DuplicatePosition; the dev stack recreates its database each start), and the portfolio seed classifies tickers through yfinance, so it needs network.
- **Schema names:** the dashboard health-card model was renamed `HealthCardResponse` so the generated TypeScript type is not the mangled `api__schemas__dashboard__HealthResponse`.

## Phase 10 — security verification and CI

**Built:** `tests_api/test_authz_matrix.py` (every route in `app.routes`: anonymous 401 except `/health`, `/auth/*`, `/public/*`; member on `/admin` 403; non-GET without CSRF 403 except the RFC 8058 unsubscribe POST; foreign Origin 403; a user disabled after login is 401 everywhere), `tests_api/test_openapi_drift.py`, `.github/workflows/ci.yml` (python, web, schema-drift, e2e, audit, semgrep, gitleaks, zap-baseline), `.zap/rules.tsv`. The log-redaction tests (`test_logging_filter.py`, `test_auth.py::test_login_log_lines_carry_no_secrets`) and cookie-attribute tests (`test_auth.py::test_session_cookie_attributes` and siblings) already existed from Phase 2 and run in the same suite.

**Fixed here:** API requirements bumped past known advisories (starlette 1.10.0, Authlib 1.9.11, joserfc 1.8.0, python-multipart 0.0.34, cryptography 51.0.0, anyio 4.16.0, pydantic-settings 2.16.4); `pip-audit -r requirements-api.txt` is clean and `npm audit` reports 0. Semgrep (p/python, p/react, p/owasp-top-ten) found 7 md5/sha1 uses, all non-security dedupe/bucketing keys; now `usedforsecurity=False` / `nosemgrep` with a reason. Two time-bombed tests in `tests/test_scheduler_notifications.py` (hard-coded `evaluated_at`) now use today's date; the core suite is fully green.

**Deferred / open (reason):**
- **Core-library dependency advisories** (`pip-audit` on the whole venv: pillow, aiohttp, gitpython, litellm, pyjwt, mcp, filelock, ...). They belong to the pipeline/ADK stack, not the API surface; upgrading litellm/ADK can change model behaviour and needs its own tested change. The CI step reports them (`continue-on-error`) so they stay visible.
- **Declared pin conflicts:** `google-adk 1.33.0` declares `starlette<1` and `pyopenssl` declares `cryptography<49`; both are only metadata conflicts (ADK imports and the full suites pass on the new versions), but `pip check` will complain until ADK is upgraded.
- **Not run locally:** gitleaks, ZAP baseline, and the CI workflow itself (no Docker/GitHub runner here; Semgrep and pip-audit were run). First CI run may need rule tuning (`.zap/rules.tsv`).
- **E2E in CI uses the dev stack**, not docker-compose (that arrives in Phase 11). ZAP scans the API health URL only (passive, unauthenticated); an authenticated scan needs the SPA origin and is a Phase 11 task.
- **Actions pinned to major versions, not commit SHAs** — pin before go-live.
- CI uses Python 3.11 (what the suites ran on); the spec's 3.12 images arrive with the Dockerfiles in Phase 11.

## Phase 11 — deploy and cut over

**Built:** `deploy/Dockerfile.{api,worker,web}`, `deploy/Caddyfile`, `deploy/healthcheck.py`, `deploy/.env.example`, `docker-compose.yml`, `.dockerignore`, `docs/cutover.md`, a `docker-build` CI job, `tests_api/test_runtime_isolation.py`. The Streamlit-free chat engine moved from `web/chat/` to `portfolio_agent/chat/` (only `web/chat/rendering.py`, which needs Streamlit, stays).

**Not verified (no Docker on the dev machine):** the images have never been built and `docker compose up` has never been run; the CI `docker-build` job is the first real check. What was verified: the API boots under `ENV=prod` with the image's uvicorn command, its healthcheck passes with a matching Host and a wrong Host gets 400, the worker healthcheck passes, and the runtime packages import nothing from `web/` or Streamlit. Images use Python 3.12 (the suites ran on 3.11).

**Deferred / open:**
- **`web/`, `run_web.sh`, `.streamlit/` and the Streamlit tests are NOT deleted** (decision: keep the fallback through the two-week parallel run; removal checklist in `docs/cutover.md` §7).
- Strict CSP on the static SPA (same policy as the API) has not been checked against Plotly in a real browser; if charts need more, relax in `deploy/Caddyfile` only.
- `FORWARDED_ALLOW_IPS="*"` in compose is safe only because `api` publishes no port; in Azure set it to the ingress range. Real client IP for rate limiting must be verified behind the real ingress.
- SQLite constraint (single host, local disk; Azure Files for logs only) and the PostgreSQL/Redis path are documented, not built.
- Real Entra sign-in and a live-LLM chat/predict stream remain untested end to end.
