APEX Re-engineering — Master Prompt for Claude Code

How to use: save this file in the repo as docs/claude/APEX_REENGINEERING_PROMPT.md. In Claude Code (VS Code), start a session at the repo root and type:

Read docs/claude/APEX_REENGINEERING_PROMPT.md completely. Then run Phase 0 only. Stop when its acceptance criteria pass and report back.

For later phases: Continue with Phase N of docs/claude/APEX_REENGINEERING_PROMPT.md.

1. Your role and the goal

You are a senior full-stack engineer and application-security engineer working in the portfolio_agent repository (product name APEX). Today APEX is a Python app with a Streamlit web UI (web/) on top of a domain/services library (portfolio_agent/), authenticated with Microsoft Entra ID through st.login("entra") and an invite-only allow-list.

Re-engineer it into:

api/: a FastAPI REST API that is also the Backend-for-Frontend (BFF). It owns authentication and exposes every feature the Streamlit pages have today.
web-react/: a React + TypeScript single-page app with the same features, the same security guarantees and the same look as the Streamlit UI.
worker/: a job runner that replaces the subprocess.Popen pipeline triggers in the Schedule page.

portfolio_agent/ stays the core library. The API and the worker both import it. It must never import FastAPI, React or Streamlit.

Streamlit keeps running until React reaches feature parity. Delete web/ only in the final phase.

2. What already exists — keep it, don't rewrite it

Read these before writing any code:

portfolio_agent/services/context.py defines Identity (unforgeable, minted only through a private proof object), RequestContext (identity + source + request_id), require_context, and identity_from_verified_login(owner). Every private service call requires a RequestContext. This stays the authorization backbone.
portfolio_agent/tools/auth_users_db.py: the invite-only allow-list. resolve_login(iss, sub, email) binds (issuer, subject) on first login. Roles are admin and member. is_admin_owner().
portfolio_agent/services/investor_service.py: require_admin(ctx) and the NotAdmin exception.
web/auth.py: the current login gate. It derives the expected issuer from server_metadata_url, re-checks the allow-list every 300 s, logs only hashed identifiers, and shows a generic "not invited" message for every failure reason. It also renders the landing page and the "Request access" dialog (access_requests_db.submit_request).
Optimistic concurrency: services take expected_version (for example account_service.set_position).
Audit: services record audit events with ctx.actor, ctx.source and ctx.request_id.
web/pages/14_✉️_Unsubscribe.py plus notification_service.unsubscribe_with_token: a signed-token unsubscribe flow that needs no login.
Owner-scoping tests: tests/test_privacy_multi_owner.py, tests/test_trusted_context_scoping.py, tests/test_portfolio_tools_owner_scoping.py, tests/test_web_auth_wiring.py, tests/test_chat_action_permission_banner.py. All existing tests must stay green throughout.
OpenSpec is set up (.claude/commands/opsx/*, openspec/). For each phase, create an OpenSpec change (/opsx:propose) before implementing, if the user asks you to work that way.

Streamlit pages to port (all of them):

Streamlit file	Purpose	Access
web/auth.py (landing + Register dialog)	Pre-login landing, request access	Public
web/app.py	Daily Command Center dashboard	Member
web/pages/5_💼_Portfolio.py	Overview/wealth, holdings, watchlist, accounts, ledger, imports, rebalance scenario	Member
web/pages/7_🔮_Predictions.py	Predictions cards, per-ticker drill-down	Member
web/pages/6_🎯_Validation.py	User-facing accuracy scorecard	Member
web/pages/9_🎯_Opportunity_Engine.py	Ranked picks + screener feed	Member
web/pages/8_🚫_Restricted_List.py	Personal restricted list; admin phase-skip list	Member + admin part
web/pages/12_👤_Profile.py	Profile, investor profile, notifications; admin users + access requests	Member + admin part
web/pages/4_🤖_Chat.py + web/chat/*	Chat sessions, streamed answers, APEX analysis	Member
web/pages/2_🗓️_Schedule.py	Run pipeline jobs, view live logs	Admin
web/pages/11_🔬_Validation_QA.py	Engine diagnostics	Admin
web/pages/1_📊_Database.py	Pipeline-output browser	Admin
web/pages/14_✉️_Unsubscribe.py	Email unsubscribe	Public (signed token)
3. Target architecture
Browser (React SPA) --HTTPS, same origin--> Reverse proxy (Caddy)
    "/"      -> static React build
    "/api/*" -> FastAPI BFF (api/)
FastAPI BFF --OIDC code flow + PKCE (confidential client)--> Entra ID
FastAPI BFF --RequestContext--> portfolio_agent services --> SQLite (data/portfolio.db), market data, LLM APIs
worker/ ------RequestContext/system_context--> portfolio_agent pipeline

Repository layout to create:

api/
  main.py                # create_app() factory, middleware, routers under /api/v1
  settings.py            # pydantic-settings (env / Azure Key Vault)
  errors.py              # RFC 9457 problem+json handlers
  security/
    oidc.py              # Entra login / callback / logout (Authlib)
    sessions.py          # server-side sessions + cookie handling
    csrf.py              # double-submit token + Origin check
    deps.py              # get_ctx(), require_admin_dep(), rate limiter
    headers.py           # security headers middleware
    logging_filter.py    # redact secrets / emails / tokens
  routers/               # auth, dashboard, portfolio, accounts, ledger, watchlist, imports,
                         # predictions, validation, opportunities, restricted, profile,
                         # notifications, chat, admin_jobs, admin_users, admin_qa,
                         # admin_database, public
  schemas/               # Pydantic v2 request/response models
worker/
  runner.py              # polls the jobs table, runs pipeline functions
web-react/
  src/api/               # generated OpenAPI types + fetch wrapper
  src/auth/              # AuthProvider, RequireAuth, RequireAdmin
  src/routes/            # one folder per page
  src/components/  src/charts/  src/styles/  src/lib/
deploy/
  Dockerfile.api  Dockerfile.worker  Dockerfile.web  Caddyfile  docker-compose.yml
tests_api/               # API + security tests (pytest + httpx)
docs/
  api-inventory.md  parity/<page>.md  security-debt.md  cutover.md

Tech stack (use these; don't substitute without asking):

API: Python 3.11+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, Authlib (already a dependency), httpx, slowapi (rate limits), sse-starlette (Server-Sent Events), python-multipart. Tests: pytest + httpx AsyncClient/TestClient.
Frontend: Vite, React 18+, TypeScript strict + noUncheckedIndexedAccess, React Router, TanStack Query, React Hook Form + Zod, Plotly.js via react-plotly.js (the app already uses Plotly), DOMPurify, openapi-typescript. Lint: ESLint (typescript-eslint, react-hooks, jsx-a11y, react/no-danger), Prettier. Tests: Vitest + Testing Library, Playwright.
Pin every dependency version. API deps go in requirements-api.txt, and requirements.txt is left unchanged until cutover.
4. Security requirements — NON-NEGOTIABLE

Apply these in every phase. If a requirement conflicts with a feature, stop and ask.

Authentication (BFF pattern, per RFC 10017 "OAuth 2.0 for Browser-Based Applications", §6.1)

The API is the OIDC confidential client for the existing Entra app registration. It uses the authorization-code flow with PKCE, state and nonce. Settings: ENTRA_CLIENT_ID, ENTRA_CLIENT_SECRET, ENTRA_METADATA_URL, AUTH_REDIRECT_URI, SESSION_SECRET, ALLOWED_ORIGINS, ENV.
Validate the ID token: signature against JWKS, iss equal to the issuer derived exactly as web/auth.py::_expected_issuer() does (metadata URL minus /.well-known/openid-configuration), aud, exp/iat with small leeway, and nonce.
Then call auth_users_db.resolve_login(iss, sub, email). If there is no row, redirect to /login?error=not_invited, with the same message for every failure reason.
No access, ID or refresh token ever reaches the browser. Don't store tokens at all after login unless a feature needs them; if one does, keep them server-side only.
Sessions: a 32-byte random opaque id. Store only its SHA-256 in a new api_sessions table (id_hash, owner, sub_hash, created_at, last_seen_at, expires_at, ua_hash). Cookie __Host-apex_session: HttpOnly; Secure; SameSite=Lax; Path=/, no Domain. Rotate the id at login. Idle timeout 30 min, absolute timeout 12 h. Re-check the allow-list every 300 s (a disabled user loses access within that window). Logout deletes the row, clears cookies and returns the Entra end-session URL.
GET /api/v1/auth/login?next=: next must be a relative path that starts with a single /. Reject anything else, so there are no open redirects.

Authorization 7. api/security/deps.py::get_ctx() is the only new caller of identity_from_verified_login(session.owner). Update services/context.py docstrings and tests/test_web_auth_wiring.py so the allowed callers are exactly web/auth.py (legacy, until cutover) and api/security/deps.py. 8. Never accept an owner id, user id, role or actor from a path, query string, body, header or LLM output. Owner always comes from the session through ctx. 9. Admin endpoints depend on a FastAPI dependency that calls investor_service.require_admin(ctx). React's <RequireAdmin> only hides UI; the API is the enforcement point. 10. When a resource belongs to another owner, return 404 (not 403), so the API doesn't reveal that it exists.

CSRF, CORS, origin 11. Serve the SPA and the API from one origin (Vite dev proxy locally; Caddy in production). CORS stays disabled. 12. Every POST/PUT/PATCH/DELETE requires an X-CSRF-Token header that equals the readable __Host-csrf cookie (double submit), and an Origin header that is in ALLOWED_ORIGINS. Exception: the RFC 8058 one-click unsubscribe POST, which is token-protected.

Input, output, data 13. Every request and response body is a Pydantic model with model_config = ConfigDict(extra="forbid") and explicit length, range and regex limits. No raw dicts and no pandas objects in responses. 14. Optimistic concurrency: responses for versioned records include an ETag (the row version). PUT/PATCH/DELETE require If-Match. Pass the value as expected_version. Return 428 when the header is missing, 412 on a version mismatch, and 409 on a domain conflict. 15. Mask account numbers exactly as web/data/portfolio.py::masked_account_number does. 16. Lists that can exceed 200 rows are paginated (limit ≤ 200, opaque cursor). 17. Every error is RFC 9457 application/problem+json, with no stack traces, SQL or file paths. Map AuthenticationError→401, NotAdmin→403, version conflicts→409/412, service ValueError→422.

Uploads (holdings import CSV/XLSX/PDF; ledger CSV imports) 18. Maximum 10 MB. Allow-list extensions and verify magic bytes. Write to a private temp dir with a random name and delete it in finally. Never serve uploaded files back. Keep the two-step preview → commit flow from web/components/holdings_import.py. Guard against XLSX zip bombs (openpyxl read-only, cap uncompressed size and row count).

Jobs and admin tools 19. Replace subprocess.Popen + caffeinate with a jobs table and worker/runner.py. Job kinds are an enum mapped to Python functions in portfolio_agent.pipeline (morning, intraday, evening, daily, daily_force_all, fundamentals, research, news, weekly). Never build shell strings or argv from input. 20. The log streaming endpoint resolves the path from the job row only and verifies that it stays under logs/ (no path traversal). 21. The Database viewer exposes fixed, named read-only queries only. No SQL from the client.

Chat / LLM 22. The owner passed to chat orchestration (_run_apex_thread(owner=...)) and to every chat tool is ctx.actor, never model output. 23. Chat tools stay read-only. A tool that would change data returns a proposal that the user confirms through a normal CSRF-protected endpoint (preserve what test_chat_action_permission_banner.py checks). 24. Messages are capped at 4,000 characters. Rate limit: 20/min/user. Add a configurable per-user daily LLM-call budget (LLM_DAILY_CALL_LIMIT) and return 429 when it's exhausted. 25. Assistant output is returned as Markdown text. React renders it with a Markdown renderer and DOMPurify, never raw HTML.

Rate limits (slowapi, keyed by IP for public routes and by owner for authenticated ones) 26. Login and callback: 10/min/IP. Access requests: 3/hour/IP. Unsubscribe: 10/min/IP. Chat: 20/min/owner. Job triggers: 5/hour/admin.

Headers and transport 27. Middleware sets Strict-Transport-Security: max-age=31536000; includeSubDomains, Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self', X-Content-Type-Options: nosniff, Referrer-Policy: same-origin, Permissions-Policy (deny camera, mic, geolocation), and Cache-Control: no-store on authenticated API responses. Add TrustedHost middleware. OpenAPI docs are served only when ENV=dev.

Secrets and logging 28. Secrets come from env / Key Vault through api/settings.py. Never hard-code them; never read .env or .streamlit/secrets.toml from your own tools. 29. Keep the existing rule: logs contain only the owner id, short hashes and the request id. Never log tokens, cookies, secrets, emails or raw OIDC subjects. Add a logging filter and a test that proves redaction. 30. Request IDs: accept an incoming X-Request-ID only if it matches ^[0-9a-f]{32}$; otherwise generate one. Echo it in the response and pass it into RequestContext.request_id.

Frontend 31. No tokens or personal data in localStorage/sessionStorage. All requests use credentials: 'same-origin'. 32. dangerouslySetInnerHTML is forbidden except inside src/lib/sanitize.tsx (DOMPurify). Enforce this with an ESLint rule. 33. One fetch wrapper (src/api/client.ts) adds X-CSRF-Token on non-GET requests and If-Match when a version is given. It parses problem+json into a typed ApiError and sends the user to /login on 401.

5. Working rules for you (Claude Code)
Work one phase at a time. At the start of a phase, show a short plan (files to create or change, tests to add) and wait for approval, unless the user said to proceed.
Keep routers thin: validate input → ctx = Depends(get_ctx) → call one service or view function → map the result to a response model. If logic lives in a Streamlit page, move it into portfolio_agent/services (or portfolio_agent/services/views/) first, with a ctx-based signature.
Don't change portfolio_agent behavior unless a phase says to. When you must, add or adjust tests first.
After every phase, run: pytest -q (existing), pytest tests_api -q, and in web-react/: npm run lint && npm run typecheck && npm test. Fix failures before you report the phase as done.
Commit at the end of each phase with a message like feat(api): phase 2 - BFF authentication. Don't push unless asked.
Never delete web/ or Streamlit dependencies before Phase 11.
If something in the codebase contradicts this prompt, stop and ask. Don't guess.
At the end of each phase, report: what was built, the test results, anything deferred (also logged in docs/security-debt.md), and the exact prompt to start the next phase.
6. Phases and acceptance criteria
Phase 0: Inventory and safety net
Read every file in web/ (app, pages, components, data, chat, auth, styles, lib).
Write docs/api-inventory.md. For each page and component, list every read and write, the portfolio_agent function called, the access level, any direct SQL or file I/O, subprocess use, uploads, unsafe_allow_html use, and caching.
Move business logic out of pages into portfolio_agent/services (keep Streamlit working by calling the moved functions).
Turn on SQLite WAL mode in portfolio_agent/tools/db.py (PRAGMA journal_mode=WAL once per connection setup), because the API, the worker and Streamlit will share the DB.
Done when: the inventory exists, no page calls the DB directly, WAL is on, and all existing tests pass.
Phase 1: API skeleton
api/main.py create_app(), settings, problem+json errors, the request-id middleware, the security-headers middleware, TrustedHost, GZip, the logging filter, GET /api/v1/health (no auth), run_api.sh, requirements-api.txt.
Done when: tests_api/test_skeleton.py covers headers, problem+json shape, no docs outside dev, and request-id validation, and passes.
Phase 2: Authentication and sessions (requirements 1–12, 26–30)
/api/v1/auth/login, /auth/callback, /auth/logout (POST), /auth/me (returns {email_masked, role, display_name} and sets the CSRF cookie).
api_sessions table, cookie handling, idle and absolute expiry, the 300 s allow-list re-check, get_ctx(), the admin dependency, CSRF + Origin middleware, rate limits.
Done when: tests_api/test_auth.py (with a mocked IdP and JWKS) covers: happy path; wrong iss, aud, nonce or state; expired token; not invited; disabled mid-session → 401/403 after the re-check; session fixation (id changes at login); logout invalidates; missing/wrong CSRF → 403; bad Origin → 403; open-redirect next rejected; rate limit hit. All of them pass.
Phase 3: Read endpoints
Dashboard, attention/nudges, health card, wealth overview, holdings, accounts, cash, watchlist, predictions (list + /{ticker}), validation scorecard, opportunities + screener, profile, notification view.
Done when: every endpoint has a response model, pagination where needed, and a two-owner test (via _mint_identity_for_tests) proving owner B gets 404 or an empty result, never owner A's data.
Phase 4: Write endpoints and uploads (requirements 13–18)
Accounts (create, rename, archive/restore, delete permanently, type, retirement details), positions (add/set/remove), cash, instrument classification, synthetic CIT instruments, position price, watchlist, restricted list, investor profile, risk quiz, notification contacts/routing/settings, ledger entries; holdings import and ledger CSV import (preview → commit).
Done when: tests prove CSRF is required on every write, If-Match is enforced (428/412), cross-owner writes → 404, audit rows carry the request id, and bad uploads (oversized, wrong type, renamed extension, XLSX zip bomb) are rejected.
Phase 5: Admin endpoints and the worker (requirements 9, 19–21)
jobs table, worker/runner.py, POST/GET /api/v1/admin/jobs, GET /api/v1/admin/jobs/{id}/log (SSE), admin users (invite/list/disable), access requests (list/approve/reject), pipeline phase-skip list, Validation QA data, Database viewer named queries.
Keep the existing log filename format (YYYYMMDD_HHMMSS_<kind>.log) so history still parses.
Done when: tests_api/test_admin_matrix.py iterates over app.routes and asserts that a member gets 403 on every /api/v1/admin/* route; job-kind injection and log path traversal are tested and rejected.
Phase 6: Chat with streaming (requirements 22–25)
GET/POST/DELETE /api/v1/chat/sessions, GET /chat/sessions/{id}/messages, and POST /chat/sessions/{id}/messages streaming SSE events plan | step | token | prediction | done | error.
Replace the thread + Queue pattern in portfolio_agent/chat/orchestration.py with an async generator, using anyio.to_thread for blocking model calls. Session titles are auto-generated as today, and predictions are still auto-saved.
Done when: tests cover owner isolation of sessions, the read-only tool guarantee, message caps, the rate limit and the daily budget (429).
Phase 7: Public endpoints
POST /api/v1/public/access-requests (always 202 with an identical body); GET /api/v1/public/unsubscribe?token= → {valid}; POST /api/v1/public/unsubscribe → performs it. Support the RFC 8058 one-click POST and emit List-Unsubscribe-Post: List-Unsubscribe=One-Click from notification_senders.
Done when: tests show no public route returns personal data, every invalid-token reason gets identical responses, and rate limits work.
Phase 8: React scaffold
Create web-react/ with the stack in §3, strict TS, ESLint/Prettier, Vitest, Playwright, and npm run gen:api (openapi-typescript from the API's schema).
src/api/client.ts (requirement 33), TanStack Query setup, AuthProvider (calls /auth/me), <RequireAuth>, <RequireAdmin>, app shell with the top nav and account menu matching web/styles.py::top_nav (admin links hidden for members).
Port the design tokens from web/styles.py (colors such as PRIMARY and WARNING, typography, radius, Material icons) into src/styles/tokens.css. Port brand_mark_svg and web/static/apex_mark.*.
/login: rebuild _render_login_screen (hero, stylized previews, feature strip, footer) and the Register dialog (React Hook Form + Zod → /public/access-requests). /unsubscribe: one-click confirm page.
vite.config.ts proxies /api → http://localhost:8000.
Done when: login → dashboard placeholder → logout works end-to-end in Playwright against the dev stack, and lint, typecheck and tests pass.
Phase 9: Port every page

Work in this order: Dashboard → Portfolio (all sections) → Predictions → Validation → Opportunity Engine → Restricted List → Profile → Chat → Schedule → Validation QA → Database. For each page:

Read the Streamlit page and its components. List every section, control, chart, table, empty state, error and success message.
Rebuild it with the Phase 3–7 endpoints only (if you need a new endpoint, add it to the API with tests first).
Keep labels, number, currency and percent formatting, and color meanings identical. Show 409/412 as "This changed since you loaded it — reload".
Chat: stream with fetch + ReadableStream (POST SSE). Render the plan card and steps as today. Markdown through DOMPurify.
Schedule: an EventSource log tail with auto-scroll; job buttons disabled while a job runs.
Add Vitest component tests and one Playwright flow per page. Write docs/parity/<page>.md with every item checked.
Done when: every parity checklist is complete.
Phase 10: Security verification
.github/workflows/ci.yml: pytest (both suites), npm lint/typecheck/test, Playwright against docker-compose, pip-audit, npm audit --audit-level=high, Semgrep (p/python, p/react, p/owasp-top-ten), gitleaks, and an OWASP ZAP baseline scan.
tests_api/test_authz_matrix.py: for every route in app.routes, assert unauthenticated → 401 (except /health, /auth/* and /public/*), member on admin → 403, and non-GET without CSRF → 403. New routes are covered automatically.
A log-redaction test, and a cookie-attributes test.
Done when: CI is green and any deferred items are listed in docs/security-debt.md with a reason.
Phase 11: Deploy and cut over
deploy/Dockerfile.api and Dockerfile.worker (python:3.12-slim, non-root, no dev deps, healthcheck), Dockerfile.web (Node build stage → Caddy serving static files), a Caddyfile (SPA at / with history fallback, /api/* → api:8000, security headers), docker-compose.yml (api, worker, web; volumes for data/ and logs/).
docs/cutover.md: Azure Container Apps (or App Service) for the three services, secrets from Key Vault through managed identity, Azure Files volume for data/ and logs/, HTTPS only, the new Entra redirect URI https://<host>/api/v1/auth/callback, two weeks of parallel running, then removal of web/, Streamlit packages, run_web.sh, .streamlit/ and the old /oauth2callback redirect URI.
Note PostgreSQL migration as a future change (don't do it here).
Done when: docker compose up serves the full app on one HTTPS origin locally and the cutover doc is complete.
7. Endpoint map (proposal — confirm or adjust in Phase 0)

All paths are under /api/v1.

Area	Endpoints
Auth	GET /auth/login, GET /auth/callback, POST /auth/logout, GET /auth/me
Dashboard	GET /dashboard, GET /attention, GET /health-card
Wealth / portfolio	GET /wealth, GET /holdings?scope=, GET /performance
Accounts	GET/POST /accounts, GET/PATCH/DELETE /accounts/{id}, POST /accounts/{id}/archive, POST /accounts/{id}/restore, GET/POST /accounts/{id}/positions, PATCH/DELETE /positions/{id}, PUT /accounts/{id}/cash
Instruments	PATCH /instruments/{id}/classification, POST /instruments/synthetic, PUT /positions/{id}/price, GET/PUT/DELETE /instruments/{id}/manual-breakdown
Ledger	GET/POST /accounts/{id}/ledger, POST /accounts/{id}/ledger/import (preview), POST /accounts/{id}/ledger/import/{preview_id}/commit
Imports	POST /imports/holdings (preview), POST /imports/holdings/{preview_id}/commit, GET /imports
Watchlist	GET/POST /watchlist, DELETE /watchlist/{ticker}
Predictions	GET /predictions, GET /predictions/{ticker}
Validation	GET /validation/scorecard
Opportunities	GET /opportunities, GET /screener
Restricted list	GET/POST /restricted-list, DELETE /restricted-list/{id}
Profile	GET/PUT /profile, GET/PUT /investor-profile, POST /risk-quiz
Notifications	GET /notifications, GET/POST/DELETE /notifications/contacts, PUT /notifications/routing, PUT /notifications/settings
Chat	GET/POST /chat/sessions, DELETE /chat/sessions/{id}, GET /chat/sessions/{id}/messages, POST /chat/sessions/{id}/messages (SSE)
Admin	GET/POST /admin/jobs, GET /admin/jobs/{id}, GET /admin/jobs/{id}/log (SSE), GET/POST /admin/users, POST /admin/users/{id}/disable, GET /admin/access-requests, POST /admin/access-requests/{id}/approve and /reject, GET/PUT /admin/phase-skips, GET /admin/validation-qa/{view}, GET /admin/database/{named_view}, GET/PUT /admin/notifications
Public	POST /public/access-requests, GET/POST /public/unsubscribe
8. Definition of done (whole project)
[ ] Every Streamlit feature works in React (all docs/parity/*.md checked).
[ ] No token ever reaches the browser; the session cookie is __Host-, HttpOnly, Secure, SameSite=Lax.
[ ] The authorization matrix, two-owner, CSRF, If-Match, upload, rate-limit and redaction tests all pass.
[ ] No endpoint accepts an owner, role or user id from the client.
[ ] Jobs run through the enum-based worker; no subprocess built from input.
[ ] No dangerouslySetInnerHTML outside sanitize.tsx; CSP has no inline scripts.
[ ] CI security scans are clean, or the gaps are documented in docs/security-debt.md.
[ ] docker compose up runs api + worker + web on one origin.
[ ] Streamlit removed after the parallel run.