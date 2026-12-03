# APEX API inventory (Phase 0)

Source of truth for porting the Streamlit UI (`web/`) to the FastAPI BFF + React SPA. One section per page,
component or data module: access level, reads, writes, direct SQL/file I/O, subprocess/uploads/`unsafe_allow_html`,
caching, proposed endpoint(s) and findings. Sections were produced by reading each file in full (four parallel read-only
passes); the findings marked **verified** were re-checked against the code by hand. Everything else is reported, not yet
re-verified: re-check before relying on it in the phase that builds the endpoint.

State at the end of Phase 0: **no module under `web/` opens a database connection or runs SQL**
(`tests/test_no_direct_db_in_web.py`). The moved logic lives in `portfolio_agent/services/views/`. The only file I/O left
in `web/` is the Schedule page's logs, checkpoint file and `subprocess.Popen` (replaced in Phase 5).

## Where logic moved in Phase 0

| Was | Now |
|---|---|
| `web/data/attention.py` | `portfolio_agent/services/views/attention_view.py` |
| `web/data/predictions.py` (+ drill-down rows, research version) | `.../predictions_view.py` |
| `web/data/validation.py` | `.../validation_view.py` |
| `web/data/performance.py` | `.../performance_view.py` |
| `web/app.py::_load` | `.../dashboard_view.py::load_dashboard` |
| Database page SQL | `.../database_view.py` (fixed, named, read-only queries) |
| Schedule page SQL | `.../pipeline_runs_view.py` |
| DB-backed chat tool bodies | `.../chat_tool_data.py`; ticker allow-list and news rows in `chat_context_view.py` |
| `web/lib.py::db_conn`, 4 raw `sqlite3.connect` sites | one `portfolio_agent.tools.db.open_connection()` (WAL + busy_timeout) |

Note: `web/app.py::_build_queue` / `_build_fired_feed` (attention queue) are still pure-Python inside `web/app.py`; they
consume `load_dashboard`'s dict and must move to a view before the API serves `/attention` (Phase 3).

## Cross-cutting findings the API must not inherit

Severity is for the API port: these exist today (pre-existing) and the new endpoints must be owner-scoped from day one.

| # | Finding | Status | Where it is handled |
|---|---|---|---|
| 1 | Prediction drill-down (`_load_ticker_history`, `get_score_change_breakdown`) has no scope/owner filter: another owner's private chat forecasts for the same ticker are visible | **verified** | Phase 3: scope like `_load_predictions`, two-owner test |
| 2 | Watchlist: `add_tickers` writes as `LOCAL_OWNER`; Opportunity Engine / valuation watchlist read every owner's list. An owner-scoped `load_watchlist_tickers_for(ctx)` already exists | **verified** | Phase 3/4: use the `ctx` variants only |
| 3 | Holdings import preview: `build_plan` called without `context=` (only `commit_plan` uses the caller) | **verified** | Phase 4 |
| 4 | Portfolio page calls unscoped writers: `refresh_holding_prices`, `backfill_missing_price_snapshots`, `repair_legacy_history` (all portfolios); `import_runs` has no owner column | reported | Phase 4: owner-scope or make admin-only |
| 5 | `set_instrument_classification` updates a shared instrument row: one member's override affects every holder | reported | Phase 4: decide per-owner override vs admin-only |
| 6 | `expected_version` is passed only for set/remove position and position price; rename, type, retirement details, classification, archive/restore/delete, ledger and watchlist writes have no version | reported | Phase 4: requirement 14 needs a row version on each; add one or stop and ask |
| 7 | Raw account numbers flow through the `account_id` key (`"{broker}:{number}"`), session state and display fallbacks; only `masked_account_number` masks | reported | Phase 3: API exposes opaque ids and masked numbers only |
| 8 | Unescaped HTML (XSS-relevant): watchlist ticker card (user-typed ticker + company name, incl. a `title=""` attribute); LLM/DB/tool text in Chat cards and status logs, Database detail cards, Schedule progress notes, `opp["why"]`, reasoning and panel verdicts | reported (card checked) | Phase 6/8/9: Markdown + DOMPurify; API returns text, never HTML |
| 9 | Holdings upload has no server-side size cap for CSV/Excel (PDF 25 MB, ledger CSV 5 MB / 20k rows only); unrecognised files go to an LLM extractor | reported | Phase 4: 10 MB cap, magic bytes, zip-bomb guard |
| 10 | `validation_view`: an empty ticker list means "no filter" and returns every shared row (the page guards it) | reported | Phase 3: guard in the service layer |
| 11 | `_compute_filtered_metrics` interpolates `lookback` into SQL | reported | Phase 3: validate as int |
| 12 | Database page reads all owners' holdings and other users' private forecasts / challenger rows (admin-only page) | reported | Phase 5: admin dependency + named queries only |
| 13 | Chat: `owner=None` in `chat_tool_data` means a global read; "apex" lookup in portfolio summary is not visibility-filtered; chat ticker allow-list reads all owners' watchlists/portfolios | reported | Phase 6: owner always `ctx.actor`, never None |
| 14 | Chat has no rate limit, message cap or LLM accounting; `fill_data_gaps` writes shared tables on any member's request; `render_action_permission_and_fit` writes a clearance record on every render (write-on-read) | reported | Phase 6 |
| 15 | Schedule: `log_file` path from the DB is read with no containment check; PID tracked only in `st.session_state`; no audit of which admin launched a job | reported | Phase 5 |
| 16 | `get_health_view` writes a snapshot by default: a GET would have a side effect | reported | Phase 3: read-only variant |
| 17 | Render-time network calls: drill-down price chart (yfinance), valuation "Look up any ticker" (EDGAR/yfinance compute, writes a shared table) | reported | Phase 3/9: never on GET |
| 18 | Probable unit bug: QA predicted-vs-actual scatter treats a percent as a decimal (x axis ~100x) | reported | Phase 9 (verify first) |
| 19 | **Latent crash:** Predictions page raises `KeyError: 'recommendation'` when the `predictions` table exists but is empty (`_load_predictions` returns a column-less frame). Pinned by an `xfail(strict)` smoke test | **verified** | fix with the Phase 3 response model |

## Endpoint map: adjustments to prompt §7

The prompt's map is a proposal. The passes found features with no endpoint there. Add (final names settle in Phase 3/4):

- **Portfolio:** rebalance scenario; owner-scoped price refresh / history repair / backfill; history coverage; transaction void;
  tax lots, realized gains, activity, reconcile; ledger switch and switch-back; lot method; ledger CSV mapping and export;
  history-file import; health detail; own-plan GET/PUT; instrument and company search.
- **Admin:** `POST /admin/jobs/{id}/cancel`; checkpoint and schedule reads; Database counts and available-dates endpoints.
- **Chat:** a decision-context read for chat cards; owner-plan write.
- **Chat SSE:** current orchestration emits `info, tool, result, warn, delta, reset, text, digests, model_used, done, error`.
  Mapping to `plan | step | token | prediction | done | error`: `plan` and `prediction` are produced by the page today, not the
  orchestration, and `reset` needs a flag on `token`. Both move into the orchestration generator in Phase 6.

## Schedule jobs (for the Phase 5 enum)

See the Schedule section for the button -> flag -> entrypoint table. Today: `argv = ["python","-u",main.py] + shlex.split(flag)`,
env `PIPELINE_RUN_ID`, `PIPELINE_TRIGGER=web`, `caffeinate -i -w <pid>`, logs `logs/<YYYYMMDD_HHMMSS>_<label>.log`. Phase 5
keeps the log filename format and replaces argv construction with an enum.

---

# Per-file inventory

## Part A: app, auth, profile, notifications

# API inventory A — app shell, auth, styles, Restricted List, Profile, Unsubscribe, notifications, investor profile

Endpoint references are to docs/claude/APEX_REENGINEERING_PROMPT.md §7 (all under /api/v1). Line numbers refer to the files as read on 2026-12-02.

**Cross-cutting findings (read first)**
1. Brief said web/app.py "now calls" attention_view. It does NOT. app.py calls only `dashboard_view.load_dashboard(owner)`; `_build_queue()` and `_build_fired_feed()` (queue/feed ranking rules, ~250 lines) still live inside web/app.py. `attention_view.get_critical_nudge_items(owner, limit=3)` is called only by web/pages/4_🤖_Chat.py:427 (hero nudge). The `/dashboard` + `/attention` endpoints must port both builders out of app.py into a view/service; the nudge function is a separate (critical tier only) implementation that duplicates part of `_build_queue` (drift risk).
2. Admin gating is UI-only for three groups of writes with NO service-layer `require_admin`: `auth_users_db.invite_user/disable_user/list_users`, `access_requests_db.list_requests/approve_request/deny_request`, `restricted_list_db.add_pipeline_skip/remove_pipeline_skip/list_pipeline_skip`. Only gate is `if current_user().is_admin:` in the page. (Investor/engine/notification-settings writes DO call `require_admin(ctx)` -> `is_admin_owner` live DB check, enabled+role=admin.) The API must add `require_admin(ctx)` dependency for all of these (spec rule 9).
3. `current_user().is_admin` / `.enabled` come from the session_state cache (up to 300 s stale); service-level `is_admin_owner(owner)` hits the DB live. Role demotion/disable therefore takes up to 300 s to affect UI gating but is immediate for service-checked writes.
4. Owner for every scoped call is `current_context(source).actor`, derived from `AuthUser.owner` (allow-list row), never from a form. Exception: Profile admin forms accept an admin-typed `owner` string (defaults `LOCAL_OWNER`) for invite/approve — that is a legitimate admin-supplied mapping target but is unvalidated (no registry; `invite_user` doesn't check it). API: validate against a pattern, and keep it admin-only.
5. Dashboard data leaks across owners (see app.py / dashboard_view findings): predictions queries have no scope filter, `load_watchlist_tickers()` is unscoped, opportunity engine judges fit against a non-owner book and is cached globally.
6. Streamlit page/session artifacts the API must replace: `st.session_state["profile_flash"]` (flash after rerun -> toast/response message), tile open/closed state `tile_open_<key>` (client-only UI state; do not persist server-side).
7. CSP impact: `inject_global_css()` `@import`s Google Fonts (fonts.googleapis.com CSS, fonts.gstatic.com font files) for Inter and Material Symbols Rounded. §7/prompt rule 27 CSP `default-src 'self'` / `style-src 'self' 'unsafe-inline'` would break these: self-host the fonts or add the two origins to style-src/font-src.

---

### web/auth.py — login gate (Entra ID via Streamlit OIDC + auth_users allow-list), landing page, Register dialog
- **Access:** Public (landing page + register dialog render for unauthenticated visitors); gate for everything else.
- **Reads:**
  - Session identity -> `st.user.is_logged_in`, `st.user.get("iss"|"sub"|"email")` (Streamlit's OIDC client; token signature/state/nonce verified by Streamlit, not by this module).
  - Allow-list check -> `portfolio_agent.tools.auth_users_db.resolve_login(issuer: str, subject: str, email: str | None) -> AuthUser | None`.
  - Expected issuer -> `st.secrets["auth"]["entra"]["server_metadata_url"]` minus `/.well-known/openid-configuration`.
  - Context mint -> `portfolio_agent.services.context.identity_from_verified_login(owner)` + `web_context(identity, source)`; `current_context(source)` returns a `RequestContext` (actor = `AuthUser.owner`).
- **Writes:**
  - Landing Register dialog -> `portfolio_agent.tools.access_requests_db.submit_request(name: str, email: str, message: str = "") -> AccessRequest` (inserts `access_requests` row status 'pending'; unauthenticated; no audit event, no rate limit, no dedupe, no length cap, no email-format check, no CAPTCHA).
  - `resolve_login` itself writes: binds (issuer, subject) to the invited row on first login; updates `last_login_at` on every re-check (every 300 s of activity). No audit event for either.
- **Direct SQL / file I/O:** none in web/auth.py. (SQL inside tools/auth_users_db.py and tools/access_requests_db.py: `db_conn`; `auth_users` table creates itself via `CREATE TABLE IF NOT EXISTS` on first call.)
- **Subprocess / uploads / unsafe_allow_html:** no subprocess, no uploads. `unsafe_allow_html=True` x 19 call sites in `_render_login_screen` (1 `<style>` badge CSS, brand bar, divider, hero badge, h1, p, spacer, helper note, 4 `_preview_card(...)` blocks, spacer, feature strip loop x6 cards via 1 call each, divider, footer). All content is hardcoded string literals or module constants (`PRIMARY`, `WARNING`, `brand_mark_svg()` from a static file, `icon_html(icon,...)` with literal icon names). Nothing is user/LLM/DB-controlled -> not XSS-relevant. React: render as normal JSX, no `dangerouslySetInnerHTML`. Prediction/portfolio preview cards are static mock data ("NVDA ... TRIM", "$4,200", etc.), not live.
- **Caching:** `@st.cache_resource _expected_issuer()` (process-lifetime, no key). Session state: `auth_user = {"sub", "user": AuthUser, "checked_at": time.time()}` (the 300 s allow-list cache). `auth_logout_<label>` button keys. `landing_signin_hero`, `landing_register_open`, `landing_access_request` form keys.
- **Proposed API endpoint(s):** `GET /auth/login` (starts OIDC auth-code + PKCE, sets state/nonce, redirect to Entra), `GET /auth/callback` (verify state, nonce, id-token signature/`iss`/`aud`/`exp`, then run `resolve_login`, mint server-side session cookie `__Host-`, HttpOnly, Secure, SameSite=Lax), `POST /auth/logout`, `GET /auth/me` (returns email, role, is_admin; never owner id/subject — §8 says no owner from client). `POST /public/access-requests` for the Register dialog (§7 "Public"). Adjustments: add server-side rate limit + body limits (name <=100, email RFC-valid <=254, message <=1000), duplicate-pending suppression, and uniform 202 response (to avoid enumerating existing invites; today the page always shows the same success text, keep that).
- **Findings:**
  - **Login flow (steps):** (1) `require_login()` runs after `st.set_page_config()` on every page, before any data access. (2) `if not st.user.is_logged_in` -> `_render_login_screen()` + `st.stop()`. (3) Missing `iss` or `sub` claim -> error "Sign-in didn't return the expected identity claims." + Sign-out button + stop. (4) `iss != _expected_issuer()` -> "Sign-in came from an unexpected identity provider." + Sign-out + stop (issuer derived from server_metadata_url, works for workforce and CIAM tenants). (5) If `session_state["auth_user"]` exists with the same `sub` and `now - checked_at < 300` -> reuse cached AuthUser (if `cached["user"].enabled` is False -> "Your access has been disabled." + stop; note `resolve_login` never returns a disabled user, so this branch is effectively dead; it only matters if a cached user was somehow disabled). (6) Otherwise call `resolve_login(iss, sub, email)`; None -> generic "Your account isn't invited. Ask the admin." + Sign-out + stop. (7) Cache `{sub, user, checked_at}` and continue. `sign_out()` pops `auth_user` then `st.logout()`.
  - **resolve_login semantics (must be replicated):** lookup by (issuer, subject) first; bound+enabled -> OK, bump `last_login_at`; bound+disabled -> None. Not bound: need email claim (missing -> None); match `auth_users.email` case-insensitively; row missing or disabled -> None; row already bound to another subject -> None and `logger.warning("auth: login for email=%s denied — already bound to a different identity", sha256(email.strip().lower())[:12])`; else bind (issuer, subject) to the row (first login). All denial reasons return the same `None` and the same UI message "Your account isn't invited. Ask the admin." (never reveal unknown / disabled / bound-elsewhere). Email is only the invite key; after binding, identity is (issuer, subject) only.
  - **Session/cookie:** entirely Streamlit's own (`st.login("entra")`, `st.user`, `st.logout()`, redirect_uri `/oauth2callback`, `auth.cookie_secret` in .streamlit/secrets.toml, scope "openid profile email" per secrets.toml.example). This module sets no cookie. The API must implement its own session (new redirect URI `/api/v1/auth/callback` per cutover doc), and must re-check the allow-list on a <=300 s cadence (or per request; per-request is cheaper and stricter) using the same `resolve_login`. No idle/absolute timeout is configured here (Streamlit's cookie default ~30 days) — define one.
  - **Allow-list re-check:** `_RECHECK_SECONDS = 300`, per browser session, keyed on `sub` match. A disabled user retains access up to 300 s (and is only evicted at the next re-check, because the cached branch does not re-read the DB).
  - **Logging:** web/auth.py itself logs nothing. `_hash_subject()` (sha256 hex[:12]) is defined but UNUSED (dead code; the docstring promises "a short hash of the OIDC subject" in logs but no call site exists). The only log line on the auth path is the `resolve_login` warning above, which logs hashed email only (`_hash_email`), never subject/token/raw email. Module docstring: no token, client secret or full `st.user` mapping is ever logged. API: keep hashed-identifier logging, add the owner id and hashed sub for success/deny events, still never the raw email/sub/tokens.
  - **Landing page content:** brand bar (APEX + `brand_mark_svg()`), badge "One conviction score, built from many signals", h1 "Portfolio intelligence that reasons deeper than one model.", pitch paragraph, two CTA buttons ("Sign in" -> `st.login("entra")`; "First time user? Register" -> opens dialog), note "Private workspace — access is by invitation only"; four stylized preview cards (Today's Priorities, Pre-Trade Clearance, Predictions — AAPL, Today's Opportunities), six feature tiles (Multi-signal scoring, Horizon-aware weighting, Risk-aware sizing, Pre-trade clearance, Ask APEX anything, Tracked accuracy), footer "APEX — internal use only. Not investment advice." Deliberately avoids describing the internal multi-role architecture — keep this copy rule in React.
  - **Register dialog** (`@st.dialog("First time user? Register")`, form key `landing_access_request`, `clear_on_submit=True`): fields `Name` (text, required), `Email` (text, required), `What would you like access for? (optional)` (textarea, height 80). Validation in UI: after `.strip()`, name and email non-empty else error "Name and email are required." Server (`submit_request`) re-strips, raises `ValueError("name and email are required")`, stores `message.strip()`. NO email-format validation, no max length, no rate limit, no duplicate check. Success text: "Request sent — an admin will follow up once it's reviewed." The submit exception (ValueError) is not caught in the dialog.
  - `current_user()` raises RuntimeError if called before `require_login()` succeeded; `current_context(source)` takes a free-text `source` label (e.g. "dashboard", "web:profile") stored in audit events as `ctx.source`. API should set a fixed `source` ("api") and carry `request_id`.
  - The stated Phase-0 rule (tests/test_web_auth_wiring.py) that only web/auth.py may call `identity_from_verified_login` becomes `api/security/deps.py::get_ctx()` — see prompt rule 7.

---

### web/lib.py — process-liveness helper
- **Access:** n/a (library; no UI, no auth).
- **Reads:** `pid_alive(pid: int) -> bool` using `os.waitpid(pid, WNOHANG)` then `os.kill(pid, 0)` fallback. Imported by the Schedule/Database pages (outside this scope).
- **Writes:** none (note: `os.waitpid` reaps a finished child as a side effect when pid is a child of the Streamlit process).
- **Direct SQL / file I/O:** none (no SQL; `_ROOT` Path constant unused).
- **Subprocess / uploads / unsafe_allow_html:** none, but it is the liveness check for Popen-launched pipeline subprocesses elsewhere.
- **Caching:** none.
- **Proposed API endpoint(s):** none directly. Superseded by the job table + worker (`GET /admin/jobs/{id}` returns status; no PID exposed to the client).
- **Findings:** Entire module is 31 lines. Docstring confirms `tests/test_no_direct_db_in_web.py` enforces no DB access under web/. Don't expose PIDs via the API.

---

### web/styles.py — design tokens, top_nav, brand mark, HTML helpers, global CSS (scoped read: tokens, top_nav, brand_mark_svg, every unsafe_allow_html)
- **Access:** n/a (library). `top_nav()` -> `_account_menu()` requires `current_user()` so only renders after `require_login()`.
- **Reads:**
  - `current_user()` (web.auth) -> email, role, is_admin for the account popover.
  - `brand_mark_svg()` -> reads `web/static/apex_mark.svg` (file I/O).
  - `ticker_label(ticker, max_len=40)` -> `portfolio_agent.tools.company_names.get_company_name(ticker) -> str | None` (SEC name map cache, file-backed).
- **Writes:** none (sign-out via `web.auth.sign_out()`).
- **Direct SQL / file I/O:** no SQL. File read: `_STATIC_DIR / "apex_mark.svg"` in `brand_mark_svg()`. Company-name map load inside `company_names._load_name_map()` (file/cache).
- **Subprocess / uploads / unsafe_allow_html:** 12 `unsafe_allow_html=True` call sites in styles.py (grep count):
  1. `inject_global_css` (line 922): one static `<style>` block, no interpolation (not an f-string). Contains `@import` of Google Fonts (CSP note above).
  2-6. `top_nav`: brand block (interpolates `brand_mark_svg()` = file content, static), active primary tab (`icon_html(icon,...)` + `label` from the hardcoded `_NAV_PRIMARY` list), divider, active secondary tab (same, `_NAV_SECONDARY`), `nav-underline`.
  7-9. `_account_menu`: two hairline dividers and the active admin menu item (label/icon from hardcoded `_NAV_ADMIN`; `color` = `DANGER` constant). Note: `user.email` and `user.role` are rendered through `st.caption(...)` and the popover `help=`, NOT through unsafe HTML (Streamlit markdown without raw HTML) -> safe.
  10. `card(html, ...)` (line 1100): takes an arbitrary `html` string from callers and renders it unescaped. XSS-relevant: safe only if every caller escapes. Callers in scope: Profile status strip (all static or `badge_html` or integers/dates; `notif_data.summary_line` returns only fixed labels + int), `render_investor_profile` (escaped with `html.escape`). Callers elsewhere must be audited separately.
  11. `page_header(title, subtitle, icon)` (1116): `title` and `subtitle` interpolated raw. Callers in scope pass literals. XSS-relevant if a caller ever passes DB/user text.
  12. `section_title(text, badge_text, badge_color)` (1191): `text` and `badge_text` interpolated raw. Profile passes literals. XSS-relevant helper.
  Helper functions `badge_html`, `status_dot_html`, `icon_html`, `rec_badge_html`, `score_bar_html`, `stat_card_html` return raw HTML strings consumed by callers' unsafe_allow_html — interpolate `text`/`label`/`value`/`delta` unescaped; `section_tile` strips `<...>` tags from title/badge with a regex and renders via markdown (no unsafe flag), which is NOT a sanitizer for markdown/entities but has no raw-HTML path.)
  - `ticker_label` returns `"TICKER — Company Name"` with the SEC name (external-source text) and callers embed it in unsafe HTML (app.py does) -> SEC company names are not escaped (low risk but unescaped external data).
- **Caching:** `@st.cache_data brand_mark_svg()` (no args, process-lifetime). `section_tile` state in `st.session_state["tile_open_<key>"]`.
- **Proposed API endpoint(s):** none (pure presentation). For React: tokens below go into a CSS-variable/theme file; `top_nav` info comes from `GET /auth/me` (email, role, is_admin) — admin-only nav entries Database and Restricted List are hidden for non-admins, and the API must still enforce (see Restricted List / Database findings).
- **Findings:**
  - **Design tokens** (hex): PRIMARY #2563EB, PRIMARY_LIGHT #EFF6FF, PRIMARY_DARK #1D4ED8, SUCCESS #059669, SUCCESS_LIGHT #ECFDF5, WARNING #D97706, WARNING_LIGHT #FFFBEB, DANGER #DC2626, DANGER_LIGHT #FEF2F2, PURPLE #7C3AED, PURPLE_LIGHT #F5F3FF, NEUTRAL #6B7280, NEUTRAL_LIGHT #F9FAFB, PAGE_BG/CARD_BG #FFFFFF, BORDER #E5E7EB, TEXT_PRIMARY #111827, TEXT_SECONDARY #6B7280, SIDEBAR_BG #111827. REC_STYLES: STRONG_BUY (#059669,#ECFDF5,"STRONG BUY"), BUY (#16A34A,#F0FDF4), HOLD (WARNING,WARNING_LIGHT), SELL (DANGER,DANGER_LIGHT), STRONG_SELL (#B91C1C,#FEE2E2,"STRONG SELL"). PRED_COLORS: BULLISH/NEUTRAL/BEARISH -> SUCCESS/WARNING/DANGER pairs. Font Inter 300-800, Material Symbols Rounded icons, `font-variant-numeric: tabular-nums` globally, max content width 1360 px, top padding 4.4rem, sidebar bg #111827.
  - **Shared threshold logic embedded in styles (React must replicate):** `score_color` (>=7 SUCCESS, >=5 WARNING, else DANGER, None NEUTRAL), `accuracy_color` (>55 SUCCESS, >45 WARNING, else DANGER), `brier_color` (<0.22 SUCCESS, <0.25 WARNING, else DANGER), `concentration_color` (>20 DANGER, >15 WARNING, else PRIMARY), `freshness_color(date, warn_days)` ("missing"/DANGER if empty; "today"/SUCCESS; "Nd ago"/WARNING if <=warn_days; else DANGER), `fmt_money` ($X,XXX.XX, `-` sign for negatives, optional `+`), `fmt_pct` (X.XX%, optional signed). `fmt_*` default dash "—". These formatting/threshold rules are presentation logic only; the API should return raw numbers, not formatted strings.
  - **top_nav structure:** brand (APEX + mark); primary tabs: Today (home, app.py), Opportunity Engine (rocket_launch, 9), Predictions (insights, 7), Portfolio (work, 5); divider; secondary: Validation (track_changes, 6), Chat (smart_toy, 4); account popover (account_circle icon, tooltip = user.email) showing email, "Role: <role>", then menu: Profile (member), Schedule (member), Validation QA (member), Database (ADMIN ONLY), Restricted List (ADMIN ONLY); admin-only items hidden entirely for non-admins and colored DANGER; "Sign out" button. Active tab rendered as filled icon, non-active tabs as `st.page_link`. Note: only Database and Restricted List are `admin_only=True`; Schedule and Validation QA are shown to every member in the nav (their own pages have to apply their own gating; not in this scope but React `<RequireAdmin>` mapping should be confirmed). The Restricted List page is visible to all members only if they know the URL (see that page: member part works for any logged-in user; admin-only part is hidden inside).
  - Nav item keys: dashboard, opportunity_engine, predictions, portfolio, validation, chat, profile, schedule, validation_qa, database, restricted.
  - `page_header`/`section_title` accept raw HTML in params; do not carry that API into React (use text props).

---

### web/app.py — Today / Daily Command Center (dashboard home)
- **Access:** Member (any enabled invited user); data scoped to session owner except the shared items flagged below.
- **Reads:**
  - Dashboard data -> `portfolio_agent.services.views.dashboard_view.load_dashboard(owner: str) -> dict` via `@st.cache_data(ttl=120) _load(owner)`; called with `current_context("dashboard").actor`. Returns: `holdings` (ticker, shares, value, n_unvalued, n_rows, cost_basis, oldest_sync, newest_sync, oldest_price, weight_pct), `total_value`, `total_cost`, `n_positions`, `n_unvalued`, `unreal_pct`, `holding_set`, `holding_map`, `imported_at`, `price_as_of`, `data_stale`, `sync_date`, `risk_flags` (from `risk_flags_db.get_active_flags(owner, None)` filtered to held tickers), `events` (trigger_events last 48 h, LIMIT 25), `hpreds` (latest non-challenger prediction per held ticker), `rec_changes` (last 3 d, LIMIT 10), `validation` (metrics_rolling latest per horizon, lookback 90 d, fallback any), `wl_opps` (BUY/STRONG_BUY, conf>=7, not held, LIMIT 5), freshness dates `news_latest/res_latest/fund_latest/val_latest`, `last_run` (pipeline_runs latest), `discovered_signals` (universe_db signals, score>=2, not on watchlist, 10). `{"no_db": True}` if the DB file is missing (page then renders mostly empty; `d.get(...)` everywhere).
  - Trending opportunities -> `portfolio_agent.tools.opportunity_engine.get_daily_opportunities(top_n: int = 8)` via `@st.cache_data(ttl=1800) _trending_opportunities(top_n)`; NO owner argument.
  - Macro strip -> `@st.cache_data(ttl=3600) _macro()`: `portfolio_agent.macro.fred_client.get_latest_value("DGS10"|"DGS2"|"FEDFUNDS"|"BAMLH0A0HYM2")`, `get_yoy_change("CPIAUCSL")`, and `yfinance.Ticker("^VIX").info["regularMarketPrice"]` (direct yfinance call from the page; computes regime: VIX>25 "HIGH VOL", spread<0 "INVERTED", VIX<15 "RISK-ON", else "NEUTRAL"; exceptions swallowed -> `{}`).
  - Portfolio Health card -> `web.components.portfolio_health.render_health_home_card(ctx)` -> `portfolio_agent.services.health_service.get_health_view(ctx, *, take_snapshot=True)` (exceptions swallowed; card hidden).
  - Ticker display -> `web.styles.ticker_label` -> `company_names.get_company_name`.
- **Writes:** none from the page itself. BUT `get_health_view(ctx)` defaults `take_snapshot=True`, so merely loading the home page can write a Portfolio Health snapshot (`_snapshot_for_owner(..., actor, source, request_id)`; subject to the admin setting `health_snapshot_enabled`). A GET /health-card endpoint with a write side effect is wrong: call with `take_snapshot=False` or make snapshotting a separate POST/job.
- **Direct SQL / file I/O:** no SQL in web/app.py. `load_dotenv()` (reads .env), `sys.path.insert`, static PNG path for page_icon. Raw SQL remains inside `portfolio_agent/services/views/dashboard_view.py` via `db_conn()`: `PRAGMA table_info(holdings)`, holdings by `portfolio_id` (scoped), `trigger_events`, `predictions`, `metrics_rolling`, `pipeline_runs`, freshness `MAX(...)` on `news_daily_update/research/fundamentals/metrics_rolling` (f-string table/column names, hardcoded values only, no injection). Flag: this is Phase-0 "views" SQL, acceptable under the rule only because it is in portfolio_agent, but see scoping findings.
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads. `unsafe_allow_html=True` x 15 call sites by grep (sticky-column `<style>`, command strip, "What Fired" body, attention queue header counts, "YOUR PORTFOLIO" band, group headings, per-item "why" body, "→ See" link, "NEW INVESTMENT OPPORTUNITIES" band, group heading, per-item "why" body + link, empty states, sticky right-hand block). Interpolated values — XSS-relevant:
  - `_f["title"]`, `item["why"]`, `item["title"]` (in expander labels it goes through markdown not unsafe): built from `ev["summary"]` (trigger_events.summary: news-derived/LLM-summarised text), `rd.get("summary")` / `rf["summary"]` (risk_flags raw_json: LLM/specialist text), `rc["reasoning"][:120]` (prediction reasoning = LLM output), `td["why"]` (opportunity engine text), `td.get("summary")` — ALL rendered inside `unsafe_allow_html` f-strings with NO `html.escape`. These are LLM/DB-controlled and unescaped -> stored-XSS vector (e.g. a news headline containing `<img onerror=...>` that flows into an event summary). Streamlit sanitizes unsafe HTML to some extent (no script execution), but the React port must treat all of these as plain text. `ev['event_type']`, `sig['signals_json']` list items and `ticker_label()` (SEC name) also interpolated unescaped; `rec["ticker"]`/`_op["ticker"]` come from DB.
  - `_op["call"]`, `_sub` (APEX score text), `p['recommendation']`, `rf['source']`: DB strings, unescaped.
  - `run.get("job_type").title()` and `run_la` (DB strings) in command strip, unescaped.
  - Values like `regime`, `macro` numbers, colors (`DANGER`, etc.), `fmt_pct/fmt_money` outputs are server-computed and safe.
  - `PAGE_URL` link targets are hardcoded.
- **Caching:** `_load(owner)` ttl=120 (owner in key: yes, owner is the positional arg); `_macro()` ttl=3600, no args (global/shared, appropriate); `_trending_opportunities(top_n)` ttl=1800, key = `top_n` only (owner NOT in key — fine only because the function takes no owner, but see finding); `top_nav`/`brand_mark_svg` cached. Section tile state `tile_open_home_fired`, `home_queue`, `home_health`, `home_portfolio_health`.
- **Proposed API endpoint(s):** `GET /dashboard` (return the `load_dashboard` payload shaped as typed models: holdings summary, events, recs, validation, freshness, last_run, plus macro and trending opportunities), `GET /attention` (the queue from `_build_queue`: items {priority critical|watch|opportunity|discovery, ticker, title, why, action_page, requires_action} AND the "What Fired" feed from `_build_fired_feed`: urgency-sorted top 12 {urgency, kind, ticker, title, action_page}; move both builders out of app.py into a service so the API and Chat nudge share one rule set; also decide whether `get_critical_nudge_items` becomes `GET /attention?tier=critical&limit=3`), `GET /health-card` (-> `health_service.get_health_view(ctx, take_snapshot=False)` top 3 ACTION checks + counts). Macro/regime can be `GET /dashboard` sub-object or its own cached endpoint. Responses must carry plain-text strings (no HTML). `GET /opportunities` (§7) already covers the trending list; the dashboard should call the same service. Adjustment: add `GET /dashboard` ETag/Cache-Control private (data is 120 s cacheable per owner), key cache by owner.
- **Findings:**
  - **Unscoped reads in `load_dashboard` (owner-leak risk, fix before API):** (a) `predictions` queries (`hpreds`, `rec_changes`, `wl_opps`) filter only `ticker` and `not_challenger_sql()` — no `scope`/`owner_scope` filter. `prediction_db` has `owner_scope` and private chat forecasts (scope != 'shared_market', owner_scope = owner) share the table; "latest per ticker" can pick another owner's private row or the viewer's own private chat forecast over the shared one, and `rec_changes`/`reasoning` text from another owner could show. Should filter `scope IN SHARED_SCOPES` (or add `owner_scope = owner OR scope = shared`). (b) `discovered_signals` uses `watchlist_db.load_watchlist_tickers()` which the module docstring marks "Unscoped" (all owners' watchlists). Must be `load_watchlist_tickers_for(ctx)`; today another owner's watchlist suppresses a discovery from this user. (c) `trigger_events`, `metrics_rolling`, `pipeline_runs`, freshness tables are global/market-level by design (acceptable, but `pipeline_runs.trigger_source`/`job_type` exposure to non-admins is a minor info leak — only `job_type`, `started_at`, `status` are displayed). (d) `risk_flags_db.get_active_flags(owner, None)` is correctly scoped (own 'risk' rows + shared 'technical').
  - **Opportunity Engine cross-owner coupling:** `get_daily_opportunities(top_n)` is called with `holdings=None`, which per its own docstring "keeps the single-portfolio / system-wide read" (`portfolio_tools.get_portfolio_holdings()` with no owner). Correlation/concentration fit and "why" text are therefore judged against a non-owner book and cached globally for 1800 s and shared by all users. The docstring says per-request callers should pass the signed-in owner's holdings. In multi-user API this must be owner-parameterized (`get_daily_opportunities(top_n, holdings=<owner holdings>)`), with the owner in the cache key.
  - `_build_queue` is called with `macro` but never uses it; `PRIORITY_STYLE`/`PAGE_MAP` (`PAGE_MAP` unused) are UI constants.
  - Business rules the API must replicate (in `_build_queue`): CRITICAL = unprocessed severity-3 event on a held ticker (deduped per ticker), SELL/STRONG_SELL on held, single-name weight > 20%, risk-flag source 'risk' (sector>25%, issuer>15%, |beta_vs_spy|>1.5); WATCH = technical flag with momentum BEARISH, recommendation change (deduped, reasoning truncated at 120 chars), 5d accuracy < 45% with n>=30 (requires_action False), stale holdings data (> 10 days basis), weight 15-20% (FYI), processed severity-3 event; OPPORTUNITY = held BUY/STRONG_BUY with weight < 10% and confidence >= 7, up to 3 watchlist BUY opps; DISCOVERY = opportunity-engine call == BUY. `_build_fired_feed` urgency: unprocessed sev-3 = 100, processed = 55, SELL 85 / STRONG_SELL 92, BUY 50 / STRONG_BUY 58, other change 40, risk flag 70 + min(score,10)*2, technical flag 55, discovered signal 30 + min(score,10)*3; top 12 by urgency. Held-ticker events fire as material events (memory: decided 2026-11-21) and the alert shows stance, not trade instructions — the copy "Open Chat and ask APEX to analyze ..." is advisory text.
  - Command strip tile semantics: "Imported securities value" (cash excluded; `n_positions - n_unvalued` of `n_positions` valued; "prices as of" = oldest price date), Unrealized P&L (`(tv-tc)/tc*100`), Review Queue (critical+watch counts), New Discoveries, Regime, Last Run.
  - `_fmt_val` (>= $1M shows `$X.XXM`), `PAGE_URL` map: chat->Chat, predictions->Predictions, portfolio->Portfolio, validation->Validation, opportunity_engine->Opportunity_Engine; React routes need the same destinations.
  - `st.cache_data` on a function returning dict with `set` values (`holding_set`) works in Streamlit (pickled); API JSON must convert sets to lists.
  - app.py page order: `inject_global_css()` before `require_login()` (CSS leaks to the login screen intentionally); the `set_page_config` precedes it.
  - External network calls from a Streamlit render path (yfinance `Ticker.info`, FRED via requests) with a bare `except Exception: return {}` — API needs timeouts, circuit breaker and stale-while-revalidate; SSRF is not a concern (fixed hosts).

---

### web/pages/8_🚫_Restricted_List.py — Restricted List Manager (personal list) + admin pipeline skip list
- **Access:** Member + admin part. The "My Restricted Tickers" tile is for every logged-in member (personal, own-owner only). The "Pipeline Skip" tile is Admin only (`if current_user().is_admin:`). Nav shows the page only to admins (`admin_only=True`) but the page itself has no `is_admin` gate for the personal list — any member can open `/Restricted_List` by URL and it works. Decide: nav hides it from members but the personal list is a member feature (`GET/POST /restricted-list` in §7 is not admin-gated); keep that mapping.
- **Reads:**
  - Own restricted list -> `portfolio_agent.tools.restricted_list_db.list_restricted_for(ctx) -> list[dict]` (ctx = `current_context("web:restricted")`; rows {ticker, reason, added_at} where owner = ctx.actor).
  - Pipeline skip list (admin) -> `restricted_list_db.list_pipeline_skip() -> dict[ticker, {phases, reason}]` (global).
- **Writes:**
  - Remove own ticker -> `restricted_list_db.remove_restricted(ticker: str, owner: str)` with `owner = ctx.actor`; no `expected_version`/concurrency; no audit event; best-effort `compliance_notifications.notify_restricted_change(owner, ticker, added, reason)` AFTER commit if a row was deleted.
  - Add own ticker -> `restricted_list_db.add_restricted(ticker: str, reason: str | None, owner: str)` (upsert `ON CONFLICT(owner, ticker) DO UPDATE SET reason`); ticker `.strip().upper()` by the page, reason `.strip() or None`; notification only for a NEW restriction (changing the reason is not news). No audit event, no ticker format validation (any non-empty string accepted, no regex/length check), no reason length cap.
  - Admin: `add_pipeline_skip(ticker: str, phases: list[str], reason: str | None)` (upsert; phases from multiselect ["news","research","fundamentals","all"], at least one required by page) and `remove_pipeline_skip(ticker: str)`. Global shared config, NO service-layer `require_admin`, no audit, no expected_version.
- **Direct SQL / file I/O:** none in the page (SQL inside restricted_list_db; the module also migrates a legacy YAML file `*.yaml` -> `.migrated` rename on first import).
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads. `unsafe_allow_html=True` x 1 (sidebar heading, static literal) -> safe. Ticker and reason rendered via `st.markdown(f"**{entry['ticker']}**")` and `st.write(reason)` — Streamlit markdown without raw HTML: markdown injection possible (user's own data, self-XSS only), not HTML-injectable. Button key `rm_restricted_<ticker>`.
- **Caching:** none (no st.cache); session keys `rm_restricted_*`, `rm_skip_*`, `skip_ticker`, `skip_phases`, `skip_reason`, form keys `add_restricted_form`, `add_skip_form`, tile keys `restricted_1`, `restricted_2`. Page always `st.rerun()`s after a write.
- **Proposed API endpoint(s):** member: `GET /restricted-list` (-> `list_restricted_for(ctx)`), `POST /restricted-list` body {ticker, reason?}; `DELETE /restricted-list/{id}` per §7 — NOTE the current table is keyed (owner, ticker) with no surrogate id, so either add an id column and return 404 for another owner's id (rule 10), or change the path to `DELETE /restricted-list/{ticker}` (mirrors watchlist). Admin: add to §7 `GET/POST /admin/phase-skips` + `DELETE /admin/phase-skips/{ticker}` (§7 lists `GET/PUT /admin/phase-skips`; the page does per-ticker add/remove, so either keep PUT of full list with `If-Match` or add POST/DELETE per ticker). Adjustments: ticker regex `^[A-Z0-9.\-^]{1,12}$` + uppercase normalization; reason <= 500 chars; audit event for each change (compliance data); pipeline-skip writes admin-only with audit and ETag.
- **Findings:**
  - Compliance semantics: restricted list is PERSONAL only (module docstring: "no shared/global scope"; `_require_owner(owner)` raises if owner empty); checked by the clearance agent before every trade call (`is_restricted(ticker, owner)`); the owner comes only from `ctx.actor`, never from the form. Good: API must keep owner from session.
  - `remove_restricted`/`add_restricted` take a raw `owner` string (not ctx) — the page passes `ctx.actor`, but nothing in the function proves identity (service-layer authorization gap; `list_restricted_by_owner(owner)` is also "Unauthenticated-by-design"). API must call these only with `ctx.actor`.
  - Pipeline-skip is a global, admin-intended list but is not enforced server-side (finding 2 in the cross-cutting section).
  - Restricted-list changes fire a notification (`COMPLIANCE` category) to the same owner if they hold the ticker — the API should preserve this best-effort post-commit hook.
  - Duplicate-add behaviour is upsert (reason overwritten, no error); API should return 200/201 accordingly.

---

### web/pages/12_👤_Profile.py — Profile (identity, mandate limits, compliance, horizons, investor profile, notifications) + admin sections (users, access requests, investor settings, notification settings)
- **Access:** Member + admin part. Everything down to and including `render_notifications(_ctx, _nview)` is for every enabled member (own data only). The `if current_user().is_admin:` block (line 305) contains the Admin-only sections: `render_investor_admin(ctx)`, `render_notifications_admin(ctx)`, Users, Access Requests. Nav shows Profile to all members.
- **Reads:**
  - Own profile -> `portfolio_agent.tools.user_profile_db.get_user_profile_for(ctx) -> UserProfile` (ctx = `current_context("web:profile")`; auto-provisions the owner's row on first call).
  - Effective policy -> `portfolio_agent.tools.portfolio_policy.get_effective_policy(ctx)` (limits_source, max_sector/issuer/candidate/position, profile name).
  - Notifications view -> `web.data.notifications.load_user_view(ctx)` (see that module).
  - Investor profile section -> `web.components.investor_profile.render_investor_profile(ctx, profile)`.
  - Admin: `auth_users_db.list_users() -> list[AuthUser]` (all users: email, owner, role, enabled, bound/pending, last_login_at), `access_requests_db.list_requests(status="pending")`.
  - Constants: `portfolio_agent.domain.ALL_HORIZON_LABELS`, `LOCAL_OWNER`; local `_GICS_SECTORS` (11 sectors, UI constant, `accept_new_options=True` for custom exclusions).
- **Writes:**
  - Save profile -> `user_profile_db.update_user_profile_for(ctx, display_name, base_currency, timezone, max_sector_pct, max_issuer_pct, max_per_candidate_pct_of_cash, max_post_trade_position_pct, sector_exclusions, employer, pre_clearance_required, blackout_start, blackout_end, disclaimer_accepted_at, preferred_horizons)`. Owner-scoped UPDATE `WHERE owner = ctx.actor`; unknown field names rejected with ValueError; `limits_source` validated; **no `expected_version`** (last-write-wins); **no audit event** (compliance-relevant fields: pre_clearance_required, blackout window, disclaimer acceptance); `updated_at` bumped. When `limits_source == "profile"` the form's four limit inputs are disabled and the page re-sends the stored values.
  - Admin invite -> `auth_users_db.invite_user(email: str, owner: str, role: str = "member")` (upsert on email; re-invite re-enables and updates owner/role, keeps issuer/subject bound); admin `disable_user(email: str) -> bool`. No audit, no `require_admin`, `owner` is a free text input defaulting to LOCAL_OWNER, no validation of owner against any registry or email format.
  - Admin approve/deny -> `access_requests_db.approve_request(request_id: int, owner: str, role: str = "member")` (invites the request's email then marks 'approved'; raises ValueError if missing or not pending; the two steps are separate transactions) and `deny_request(request_id: int)` (only if pending). No audit, no `require_admin`.
  - Writes in the sub-components (see below): `notification_service.*`, `investor_service.*`.
- **Direct SQL / file I/O:** none in the page.
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads. `unsafe_allow_html=True` x 5 direct (sidebar heading, 2 spacers, flash-free) plus 4 status-strip `card()` calls (each is an unsafe sink via styles.card): bodies (static labels + `badge_html("Required"/"Disabled"/"active today")` + `window_txt` (blackout dates: user-entered via date_input, ISO strings, `parse`-validated by `_parse_date` only for the badge but `window_txt` is built from `profile.blackout_start/end` raw DB strings — `date.isoformat()` values written by the page itself, so safe unless the DB is edited) + `notif_data.summary_line(_nview)` (fixed labels + int) + `_fmt_ts(profile.updated_at)` (formatted datetime or raw string on parse failure: `return str(raw)` falls back to unescaped raw text), and one spacer. `card()` bodies are unescaped HTML. Low XSS exposure (own data, server-written), but `_fmt_ts` fallback and `blackout_*` could reflect stored raw text. Admin table rendering uses `st.dataframe` (safe); admin access-request `req.name`, `req.message`, `req.email` (UNAUTHENTICATED, user-supplied from the public Register form) are rendered via `st.markdown(f"**{req.name}**")` and `st.caption(req.email / req.message)` — markdown path, NOT raw HTML, so no HTML injection in Streamlit, but this is attacker-controlled text shown to admins: React must render as plain text (stored XSS if ever put through `dangerouslySetInnerHTML`/markdown with HTML enabled). `st.dataframe` of emails/owners — safe.
- **Caching:** none (`st.cache_*` not used). Session keys: `profile_flash` (success banner popped after rerun), `admin_disable_select`, `admin_disable_btn`, `req_owner_<id>`, `req_role_<id>`, `req_approve_<id>`, `req_deny_<id>`, tile keys `profile_1/2/3/5` (native expanders), `admin_users`, `admin_requests`, `profile_notifications`, `admin_notifications`, `admin_investor`.
- **Proposed API endpoint(s):** `GET/PUT /profile` (identity, mandate limits, compliance, horizons; add `ETag`/`If-Match` = `updated_at` or a new `version` column; add audit event); `GET/PUT /investor-profile` + `POST /risk-quiz` (investor section); `GET /notifications`, `GET/POST/DELETE /notifications/contacts`, `PUT /notifications/routing`, `PUT /notifications/settings` (notification section; note §7 names `PUT /notifications/settings` for the member preferences AND `GET/PUT /admin/notifications` for the admin settings — keep that split); `GET/POST /admin/users`, `POST /admin/users/{id}/disable` (the page uses email-keyed disable; use the row `id`), `GET /admin/access-requests`, `POST /admin/access-requests/{id}/approve` (body {role} — and owner? see below), `POST /admin/access-requests/{id}/reject` (page calls it "deny"; §7 says reject — align names). Admin investor settings -> `GET/PUT /admin/...` (not enumerated in §7: add `GET/PUT /admin/investor-settings/{portfolio|risk-profiles/{name}|quiz|engine/...}` with `If-Match` on each `version`). Adjustments: (1) the admin invite/approve `owner` field: either remove it from the client body and map owner = a generated internal owner id per new user, or keep it as an explicit admin-only field with strict validation (pattern, must match an existing owner or LOCAL_OWNER) — "no endpoint accepts an owner ... from the client" (§8) conflicts with the current form; resolve in Phase 0. (2) All `/admin/*` routes `require_admin(ctx)`; add audit events for invite/disable/approve/deny.
- **Findings:**
  - Validation rules to replicate server-side (`_validate`, UI-only today; the DB layer validates only `limits_source` and field names): `max_sector_pct` and `max_issuer_pct` in [0,100]; `max_per_candidate_pct_of_cash` and `max_post_trade_position_pct` in [0,1] (fractions); `base_currency` exactly 3 alphabetic chars (uppercased); `timezone` must be a valid IANA name (`ZoneInfo`); `blackout_start <= blackout_end` when both set; at least one preferred horizon, each in `ALL_HORIZON_LABELS`. API must re-validate (Pydantic) — `update_user_profile_for` accepts anything.
  - Unit inconsistency to preserve/translate: profile stores sector/issuer limits as percent (e.g. 25.0) but candidate-share and post-trade position as fractions (0.40, 0.15), whereas `get_effective_policy` exposes `max_candidate_pct_of_cash`/`max_position_pct` as percents; the page divides by 100 when showing the locked policy values. Defaults 25 / 15 / 0.40 / 0.15 match the optimizer fallbacks. Choose one unit in the API.
  - `limits_source` ('profile' | 'custom'): when 'profile' the four limit inputs are read-only (show the profile's numbers) and the save keeps stored values; changed via the Investor Profile "Concentration limits" tile (`investor_service.set_limits_source`).
  - Disclaimer: on first tick stamp `disclaimer_accepted_at = now(UTC) isoformat`, keep the original stamp while ticked, clear when unticked (server should own this logic).
  - `sector_exclusions` free-form list (custom names allowed), stripped; `employer` optional; `display_name` stripped or None.
  - Timezone drives blackout "active today" and quiet hours; `_fmt_ts` converts `updated_at` to the profile timezone (`%b %d, %Y %H:%M %Z`).
  - No concurrency control on profile save (two tabs -> last write wins); admin settings use `expected_version` (see components).
  - Access-request `approve_request` is two separate transactions: invite then status update; a crash between leaves the request pending with an invited user (idempotent re-approve works because invite upserts). API should do both in one transaction.
  - `deny` and `approve` buttons for each request are in the same row loop; `Deny` button is outside the column and has no column assignment (layout nit only).
  - Admin table exposes emails and owner ids to admins (expected). `status`: "bound" if `u.subject` else "pending first login".

---

### web/pages/14_✉️_Unsubscribe.py — public one-click-confirm unsubscribe landing page (no login)
- **Access:** Public (no `require_login()`; only `inject_global_css()`). Authority = signed token in `?token=`.
- **Reads:** `st.query_params.get("token")` (list -> first element). No data shown about the person ("shows no address, name or anything else").
- **Writes:** `portfolio_agent.services.notification_service.unsubscribe_with_token(token: str, *, env: dict | None = None) -> {"ok": bool}` -> verifies HMAC token (`senders.verify_unsubscribe_token(token, key)`; key = env var named by `notification_settings.unsubscribe_signing_key_env`), then in one unit of work `cdb.set_opted_out(owner, contact_id, True)` and (only when it wasn't already opted out) `repo.record_audit_event(actor=owner, source="email-unsubscribe-link", request_id=None, operation="opt_out_notification_contact", before/after=_safe(contact), reason="one-click unsubscribe")`. Idempotent. Opt-out applies to that ONE contact only (not the account). No `expected_version`.
- **Direct SQL / file I/O:** none in the page.
- **Subprocess / uploads / unsafe_allow_html:** none; no unsafe_allow_html (page uses `page_header` literals and `st.error/success/write`). `page_header` here is called with literals only.
- **Caching:** none. Session key `unsub_done = <token>` (page remembers the token that just succeeded, so a rerun shows "Done"). Button key `unsub_confirm`.
- **Proposed API endpoint(s):** `GET /public/unsubscribe?token=` (renders nothing sensitive: validate token shape only and return 204/200 `{valid: true|false}` WITHOUT side effects — scanners/link previewers fetch GET) and `POST /public/unsubscribe` body {token} (performs the opt-out; also satisfies RFC 8058 `List-Unsubscribe-Post: List-Unsubscribe=One-Click` which the page's docstring says Streamlit can't serve). Adjustments: rate-limit by IP (tokens are HMAC so brute force is infeasible, but cap abuse), `Cache-Control: no-store`, `Referrer-Policy` (token is in the URL query string -> leaks via Referer; prefer the React page to POST it and strip it from history with `history.replaceState`), no CSRF token needed for the POST but must not use cookies/session.
- **Findings:**
  - The UI deliberately requires one click to confirm (mail scanners must not unsubscribe people on GET). The API must keep GET side-effect-free.
  - Every failure shows one message ("This link isn't valid, or it has expired.") and never reveals why a token was bad. (Note: tokens in this implementation carry no expiry — `verify_unsubscribe_token` checks only HMAC; the "expired" wording is aspirational. A missing token shows the different message "This link isn't valid.")
  - `unsubscribe_with_token` returns `{"ok": False}` also for an unknown contact id (`ContactNotFound`) and when the signing key env var is unset.
  - Token payload = base64url(json {"o": owner, "c": contact_id}) + "." + base64url(HMAC-SHA256(key, payload)). The token therefore contains the internal owner id in clear (base64, not encrypted) — leaks the owner id string to anyone holding an email link (it is their own mail, but forwarded mail leaks it). Consider opaque tokens in the API.
  - No unsubscribe/opt-in audit when the contact was already opted out (idempotent no-op).
  - Opt back in is only possible logged-in (Profile -> Notifications).

---

### web/components/notifications.py — Profile Notifications section (member) + admin Notification settings
- **Access:** Member (`render_notifications`: own contacts/routing/preferences/tests/history) + Admin (`render_notifications_admin`: global settings, env status, outbox/retry; call sites gated by `is_admin` on the Profile page AND server-side `require_admin(ctx)` in the service; `load_admin_view` raises `NotAdmin`, caught and shown).
- **Reads:** (via `web.data.notifications`, see next section) `load_user_view(ctx)`, `load_admin_view(ctx)`.
- **Writes** (all via `portfolio_agent.services.notification_service` as `ns`, ctx-scoped, audited in the same transaction with `ctx.actor`, `ctx.source`, `ctx.request_id`; addresses/topics never in audit events):
  - `ns.opt_out(ctx, contact_id)`, `ns.opt_in(ctx, contact_id)`; `ns.remove_contact(ctx, contact_id)` (not allowed for the LOGIN contact).
  - `ns.start_email_verification(ctx, contact_id)` (emails a 6-digit code; cooldown `CODE_COOLDOWN_SECONDS = 60`), `ns.confirm_email_code(ctx, contact_id, code: str)` (UI limits input to 6 chars; max attempts + TTL from settings `verification_max_attempts`, `verification_code_ttl_minutes`); `VerificationError(ValueError)`.
  - `ns.add_alternate_email(ctx, address: str)` (one alternate email per person).
  - `ns.setup_push(ctx)` (creates ntfy topic), `ns.regenerate_push_topic(ctx)`, `ns.confirm_push_received(ctx)` (window `PUSH_CONFIRM_WINDOW_MINUTES = 15`).
  - `ns.set_routing(ctx, category: str, channel: str, enabled: bool)` called once per changed cell (loop of calls inside one `_call` lambda, not one transaction: partial application possible if a later call fails).
  - `ns.update_preferences(ctx, content_level: 'BRIEF'|'DETAILED', quiet_hours_mode: 'DEFER'|'SUPPRESS', digest_time: 'HH:MM', quiet_hours_start|end: 'HH:MM'|None, min_severity_threshold: int 1-5, min_conviction_threshold: int 0-10|None)`.
  - `ns.send_test(ctx, channel: 'EMAIL'|'PUSH')` (cooldown `TEST_COOLDOWN_SECONDS = 30`; sends directly, tells the person whether it worked).
  - Admin: `ns.update_settings(ctx, expected_version=s["version"], email_enabled, push_enabled, smtp_host, smtp_port, smtp_use_tls, email_from_address, email_from_name, smtp_username_env, smtp_password_env, unsubscribe_signing_key_env, ntfy_base_url, ntfy_token_env, app_base_url, max_messages_per_user_per_hour, retry_max_attempts, retry_backoff_seconds, verification_code_ttl_minutes, verification_max_attempts, dry_run)` — uses `expected_version` (raises `SettingsVersionConflict`, shown as a message), `require_admin`, audited (before/after of changed keys); `ns.reset_settings(ctx)` (no expected_version; audited); `ns.admin_requeue(ctx, row_id)` (FAILED -> queue; audited).
- **Direct SQL / file I/O:** none. The module imports `cdb` and `sdb` but does not use them (dead imports).
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads. `unsafe_allow_html=True` x 5: `_badge(...)` HTML from `badge_html(label, color, bg)` where `label` comes from `contact_badge` (fixed strings: "Opted out", "Verified", "Not verified yet"), from the push badge (same), and "present"/"missing"/channel labels (`CHANNEL_LABELS` constants) -> safe; one block injects `push["qr_svg"]` (SVG generated by the `segno` library from `https://ntfy.../<topic>` where `topic` is a server-generated random secret and `ntfy_base_url` is an ADMIN-set setting) wrapped in a div with unsafe HTML. XSS-relevant: the SVG string includes the QR path data only (encodes `base + topic` as data, not as markup), so it is safe unless `segno` embeds the text in `<title>` (it does not by default); still, React should render the QR client-side or return a data-URI/`<img>`, not raw SVG. All other dynamic strings (`row['address']`, `row['recipient']` masked, `row['error']`, step text which embeds the admin-set `ntfy_base_url`) go through `st.markdown`/`st.caption`/`st.code` without raw HTML.
- **Caching:** none; `view` loaded once per Profile page run. Session keys: `profile_flash`, per-contact `nt_optin_<id>`, `nt_optout_<id>`, `nt_remove_<id>`, `nt_code_<id>`, `nt_sendcode_<id>`, `nt_verify_<id>`, `nt_alt_email`, `nt_add_alt`, `nt_push_setup`, `nt_push_confirm`, `nt_push_regen`, `nt_route_<category>_<channel>`, form `nt_routing`, `nt_prefs`, `nt_test_email`, `nt_test_push`, `nt_retry_<id>`, tile `profile_notifications`, `admin_notifications`, form `admin_notification_settings`.
- **Proposed API endpoint(s):** `GET /notifications` (the user view incl. contacts, grid, preferences, push setup, can_test, recent), `GET/POST/DELETE /notifications/contacts` (+ sub-actions: `POST /notifications/contacts/{id}/opt-out|opt-in|verify/start|verify/confirm`, `POST /notifications/contacts/push` (setup), `POST /notifications/contacts/push/regenerate`, `POST /notifications/contacts/push/confirm`), `PUT /notifications/routing` (accept the changed set in ONE request and apply in one transaction), `PUT /notifications/settings` (member preferences), `POST /notifications/test` {channel}; admin: `GET/PUT /admin/notifications` (settings with `If-Match` = `version`; `POST /admin/notifications/reset`; `GET /admin/notifications/outbox`; `POST /admin/notifications/outbox/{id}/requeue`). §7 has `GET/POST/DELETE /notifications/contacts`, `PUT /notifications/routing`, `PUT /notifications/settings` and `GET/PUT /admin/notifications`; the verify/opt/push/test/outbox actions need adding.
- **Findings:**
  - Authorization already server-side (service re-checks admin; contact ops are `ctx.actor`-scoped and 404/ContactNotFound-style for others). `_PERSON_ERRORS = (ValueError, PermissionError)` — service error messages are safe to display (never contain address/secret). API error mapping: `VerificationError`/`ContactError`/validation ValueError -> 422, `NotAdmin`/`PermissionError` -> 403, `SettingsVersionConflict` -> 412/409.
  - Policy behaviors to replicate: phone push is always BRIEF with no amounts; DETAILED applies to email only; push topic "works like a password" (show only to its owner; warn if `ntfy_base_url` host is public ntfy.sh); digest is an email, off until switched on; WhatsApp and SMS shown disabled "Coming later" (ACTIVE_CHANNELS = EMAIL, PUSH); a channel a category doesn't use (digest has no push) is disabled "n/a"; rate-limited messages go to the digest (`RATE_LIMITED`, `max_messages_per_user_per_hour`).
  - Admin env-var tab: settings hold env var NAMES (`smtp_username_env`, `smtp_password_env`, `unsubscribe_signing_key_env`, `ntfy_token_env`), never values; `env_presence()` reports present/missing only. The text inputs accept arbitrary names — an admin could point a setting at any env var name (e.g. `AWS_SECRET_ACCESS_KEY`) to use it as SMTP password; presence-only display doesn't leak the value but the SMTP/ntfy senders would transmit it. API: allow-list the env var name pattern (e.g. `^APEX_[A-Z0-9_]+$`).
  - `app_base_url`/`ntfy_base_url`/`smtp_host` are admin-set outbound destinations (SSRF-adjacent for ntfy POST): validate scheme (https), block link-local/metadata/loopback hosts in the API.
  - Admin outbox lists FAILED rows with MASKED recipients and scrubbed errors + `owner_tag` (short hash); counts are system-wide.
  - Routing save applies N separate `set_routing` calls (not atomic).

---

### web/components/investor_profile.py — Investor profile (member) + Investor settings (admin, 11 tabs)
- **Access:** Member (`render_investor_profile`) + Admin (`render_investor_admin`; every write calls `investor_service` which runs `require_admin(ctx)`; the Profile page also wraps the call in `is_admin`).
- **Reads (member):**
  - `portfolio_agent.services.investor_service.get_investor_state(ctx) -> dict` (profile, source DEFAULT|QUIZ|PICKED, cap_profile, above_cap, above_cap_acknowledged, emergency_reserve_amount/source, custom_allocation, quiz_version).
  - `portfolio_agent.tools.portfolio_policy.get_effective_policy(ctx)` (target_allocation, allocation_source).
  - `portfolio_agent.tools.investor_settings_db`: `get_risk_profile_settings()` (all three profiles' display names, descriptions, limits, allocation bands; GLOBAL), `get_portfolio_settings()["default_emergency_reserve_amount"]`, `get_quiz_settings()` (questions/options, no answer key shown but option point values are inside the stored JSON — see findings).
  - `investor_service.list_goals(ctx, *, include_done=True)`.
  - `portfolio_agent.tools.risk_quiz.is_above_cap(pick, cap_profile)`.
- **Writes (member):** `investor_service.set_emergency_reserve(ctx, amount: float | None, *, reason)`, `take_quiz(ctx, answers: dict)`, `pick_profile(ctx, profile, *, acknowledge_above_cap: bool, reason)` (raises `AcknowledgmentRequired` if riskier than the cap and not acknowledged), `set_custom_allocation(ctx, allocation: dict, *, reason)`, `clear_custom_allocation(ctx, *, reason)`, `set_limits_source(ctx, 'profile'|'custom', *, reason)`, `add_goal(ctx, goal_type, name, target_amount, target_date)`, `update_goal(ctx, goal_id, status="DONE")`, `remove_goal(ctx, goal_id)`. All owner-scoped, audited (`_audit(ctx, conn, operation, before/after snapshot, reason)`, one transaction with the write, `reason` strings are page labels like "set on Profile page"). No `expected_version` on user-scoped writes (single-user rows, last-write-wins). Reason strings are hardcoded by the page; API should record `source`.
- **Reads (admin):** `sdb.get_portfolio_settings()`, `sdb.get_risk_profile_settings()`, `sdb.get_quiz_settings()`, `sdb.HEALTH_SETTINGS_SPEC`, `portfolio_agent.tools.engine_settings_db.get_engine_settings()` (+ `get_trade_plan_settings(es)`, `get_sim_settings(es)`, `get_chat_synthesis_tier(es)`, `CADENCE_RULES/LABELS`, `SIM_GUARDRAIL_MODES`, `CHAT_SYNTHESIS_TIERS`), `portfolio_agent.tools.fund_data_db` (`_ensure_once()` — a PRIVATE function called from the UI, `list_issuer_sources()`, `list_fund_staleness()`). These reads are direct tool calls, NOT admin-checked (anyone could call them; only the UI hides them) — the API must put `require_admin` on every `GET /admin/...`.
- **Writes (admin; all `require_admin`, audited, `expected_version` where marked):**
  - `update_portfolio_settings(ctx, expected_version=ps["version"], <fields>)` — fields: default_emergency_reserve_amount; etf_data_ttl_hours, mutual_fund_data_ttl_hours, lookthrough_min_coverage_pct, lookthrough_max_depth, high_expense_ratio_pct, health_snapshot_enabled, statement_price_max_age_days, default_lot_method, sec_fund_ids_refresh_days, nport_requests_per_second, nport_http_timeout_seconds, openfigi_enabled (sent as 1.0/0.0 floats), openfigi_batch_size, mapping_refresh_days, openfigi_max_ids_per_refresh; health_* thresholds (health_action_band_multiple, health_watch_limit_fraction, health_unknown_share_tolerance_pct, health_min_effective_n_watch/action, health_max_avg_correlation_watch/action, health_unpriced_action_pct, health_stale_fund_data_multiple, health_exclude_unvested as 1.0/0.0); fund_provider_order (list of 'issuer_csv'|'nport'|'yfinance'), issuer_csv_max_age_days, nport_max_age_days, yfinance_max_age_days, fund_holdings_complete_pct. `reset_portfolio_settings(ctx)` (no expected_version).
  - `update_risk_profile_settings(ctx, profile_name, expected_version=cur["version"], display_name, description, allocation, max_position_pct, max_issuer_pct, max_sector_pct, max_candidate_pct_of_cash, max_leveraged_inverse_pct, allowed_instrument_types)`; `reset_risk_profile_settings(ctx, profile_name | None)`.
  - `update_quiz_settings(ctx, expected_version=q["version"], questions, cap_rules, preference_thresholds)` (three raw JSON text areas parsed with `json.loads`; JSON error becomes ValueError "not valid JSON: ..."); `reset_quiz_settings(ctx)`.
  - `update_instrument_type_horizons(ctx, horizons: dict[str, list[int]], expected_version=es["version"])`, `reset_instrument_type_horizons`; `update_horizon_bucket_edges(ctx, edges, expected_version)`/`reset_horizon_bucket_edges`; `update_horizon_cadence(ctx, cadence, expected_version)`/`reset_horizon_cadence`; `update_trade_plan_settings(ctx, patch, expected_version)`/`reset_trade_plan_settings`; `update_sim_settings(ctx, patch, expected_version)`/`reset_sim_settings`; `update_chat_synthesis_tier(ctx, tier, expected_version)`/`reset_chat_synthesis_tier`. (Engine-settings writes share one `es["version"]`: saving one tab bumps it for all tabs; a second admin tab with a stale version gets a conflict.)
  - `upsert_fund_issuer_source(ctx, ticker, issuer, url, enabled, notes=, expected_version=src["version"])` (admin-set https issuer holdings-file URL; "seeded disabled; the URL must be https on the issuer's own site").
  - `refresh_fund_data_now(ctx)` -> re-fetches every held fund (network calls to issuers/SEC/OpenFIGI/yfinance; returns {funds, counts}); a long synchronous call in the UI thread -> should be an async admin job in the API (`POST /admin/jobs`).
- **Direct SQL / file I/O:** none in this file (table access is inside investor_settings_db / engine_settings_db / fund_data_db). It calls the private `fdb._ensure_once()` (schema bootstrap from the UI).
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads (admin quiz settings are JSON typed in a text area, not files). `unsafe_allow_html=True` x 1 direct site (line 631) plus one `card()` call (also an unsafe sink): (1) `card(...)` "Your profile" (unsafe sink via styles.card) with `html.escape` applied to `current["display_name"]`, `_source_note`, `current["description"]` (the display name/description are ADMIN-editable DB text; escaped -> safe) and `allocation_bars_html(policy.target_allocation)` (class labels escaped; numbers formatted `:.0f`; `_BAR_COLORS` constants; `band["target"]` etc. are numeric from the DB — if a non-numeric were stored `:.0f` would raise, not inject) ; `flag` badge static. (2) the direct site, line 631 (admin "Issuer holdings files"): `u1.markdown(f"**{src['ticker']}**<br><small>{src['issuer']}</small>", unsafe_allow_html=True)` — `src['ticker']` and `src['issuer']` come from the `fund_issuer_sources` table (seeded rows but ADMIN-editable on this same screen via `upsert_fund_issuer_source(ticker, issuer, ...)`), interpolated with NO `html.escape` -> **XSS-relevant** (admin-controlled stored value; low risk, admin-only audience, but still a stored-XSS sink if a bad actor/compromised admin sets an issuer name with markup; fix by escaping or plain text). Goals: `html.escape(g['name'])` then rendered via `st.markdown` (no unsafe flag; escaping there is redundant and would double-encode in React - do not copy it). Quiz question text/options (`q['text']`, labels) are rendered by `st.radio` (plain) -> safe.
- **Caching:** none; `st.session_state` keys: `profile_flash`, `reserve_amount`, `reserve_save`, `reserve_reset`, `quiz_<qid>` radios, `quiz_submit`, `pick_profile`, `pick_ack`, `pick_submit`, `ca_t_/ca_lo_/ca_hi_<class>`, `ca_save`, `ca_clear`, `limits_source_choice`, `limits_source_save`, `goal_done_<id>`, `goal_rm_<id>`, form `goal_add`, admin keys `admin_profile_pick`, `ap_t_/ap_lo_/ap_hi_<profile>_<class>`, `hz_<type>`, `be_f/g/s_<h>`, `cad_<h>`, `tp_*`, `sim_*`, `chat_tier_pick`, `src_order_<i>`, `is_url_<ticker>`, `is_on_<ticker>`.
- **Proposed API endpoint(s):** member: `GET /investor-profile` (state + effective policy + profile descriptions + quiz questions + goals), `PUT /investor-profile` (discriminated body: pick profile {profile, acknowledge_above_cap}, reserve {amount|null}, custom allocation {bands}|null, limits source) — or finer: `PUT /investor-profile/reserve`, `/profile`, `/allocation`, `/limits-source`; `POST /risk-quiz` {answers} (already in §7); goals `GET/POST /investor-profile/goals`, `PATCH/DELETE /investor-profile/goals/{id}` (not in §7: add). Admin (not in §7: add): `GET/PUT /admin/investor-settings/portfolio`, `/risk-profiles/{name}`, `/quiz`, `/engine/{type-horizons|bucket-edges|cadence|trade-plan|simulation|chat-tier}`, `GET/PUT /admin/fund-sources`, `PUT /admin/fund-sources/issuers/{ticker}`, `GET /admin/fund-data/staleness`, `POST /admin/jobs` (kind=refresh_fund_data). Each PUT: `If-Match` = row `version` (-> `expected_version`; 428 if missing, 412 on mismatch); each `reset` as `POST .../reset`.
- **Findings:**
  - Defaults the API must keep: everyone starts MODERATE (source DEFAULT) with a $3,000 emergency reserve (global default; per-user override with reset), the quiz is optional, skipped questions count as the middle answer; first question caps risk by time horizon, you get the more careful of cap vs preference; picking a riskier-than-cap profile requires explicit acknowledgement (`above_cap_acknowledged`; badge "above your quiz result"). Custom allocation: targets sum to 100, each band min <= target <= max (service raises ValueError). Only cash in taxable and cash accounts counts toward the reserve (not 401k/IRA) — copy text.
  - `sdb.get_quiz_settings()` is called for ALL users and returns the full stored quiz (questions, options with point values, `cap_rules`, `preference_thresholds`?) — page only uses `questions` (ids, text, option keys/labels). The API should return only text/labels, not point values or cap rules, to keep scoring server-side (avoids gaming the quiz).
  - `render_investor_profile` is called with the Streamlit `profile` (UserProfile) to show limits-source table; mixes percent and fraction units (profile fractions x100).
  - Disclaimer text: "APEX is an educational tool, not investment advice. Profiles, targets and reserves are starting points you can change — they do not take into account your full financial situation." (legal copy — keep).
  - `openfigi_enabled` and `health_exclude_unvested` are stored as REAL 1.0/0.0 via the numeric-settings path; API should expose booleans and convert.
  - Admin `refresh_fund_data_now` makes outbound HTTP to SEC/issuers/OpenFIGI synchronously inside a Streamlit rerun; env-only secrets `EDGAR_USER_AGENT`, `OPENFIGI_API_KEY` (never stored; never displayed).
  - Admin forms have no per-field max (e.g. text area description unbounded); API models need limits.
  - Admin reads (`sdb.get_*`) are not admin-gated at the function level (the Profile page is the only gate).

---

### web/data/notifications.py — Notifications screen data shaping (no UI)
- **Access:** Member (`load_user_view(ctx)`) + Admin (`load_admin_view(ctx)` raises `NotAdmin` for non-admins).
- **Reads:**
  - `load_user_view(ctx, *, recent_limit: int = 50) -> dict` -> `ns.get_notification_state(ctx)` (contacts, routing, preferences, channels reasons), `sdb.get_notification_settings()` (GLOBAL settings row, read directly without admin check, used only for `ntfy_base_url`; the row also contains SMTP host/from address/env var NAMES — must not be returned to members by the API), `sdb.effective_channel_enabled(settings, "EMAIL"|"PUSH")` (can_test), `ns.list_my_notifications(ctx, limit)` (own rows, no addresses/error text). Shapes: `contact_rows` (title, badge/tone, `address` shown ONLY for EMAIL channel — "your own email is yours to see"; push topic address is not returned in `contact_rows` but IS exposed in `push["topic"]` / URL / QR for the owner), `routing_grid` (category x [EMAIL, PUSH, WHATSAPP, SMS] with enabled/editable/note), `push_setup(settings, topic)` ({topic, url, app_url `ntfy://host/topic`, server, qr_svg via optional `segno`, public_server, steps}), `recent_rows` (labelled When/Type/Channel/Status/Message), `summary_line(view)`.
  - `load_admin_view(ctx)` -> `ns.get_settings_admin(ctx)` (settings, env presence, channel deliverability) + `ns.admin_outbox_overview(ctx)` (counts system-wide; failed rows with masked recipients, scrubbed errors, `owner_tag`). Both `require_admin`.
  - Constants from `portfolio_agent.domain` (ACTIVE_CHANNELS, ALERT_CATEGORIES, Channel) and `tools.notification_routing_db.ALLOWED_CHANNELS`, `notification_contacts_db.display_mask`.
- **Writes:** none here. `routing_changes(routing, submitted)` is a pure diff (ignores non-editable cells even if a client sent them); `validate_preferences(values)` is a pure validator (UI-side; the service validates again).
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none (no Streamlit import). `qr_svg(text)` returns an inline SVG string (from `segno`, `xmldecl=False, svgns=True`) that the component injects with unsafe_allow_html (see above).
- **Caching:** none.
- **Proposed API endpoint(s):** these functions are the response-shaping layer for `GET /notifications` and `GET /admin/notifications`. Keep them (move to `portfolio_agent/services/views/notifications_view.py`); return JSON models; labels (`CATEGORY_LABELS`, `CHANNEL_LABELS`, `STATUS_LABELS`, `REASON_TEXT`, `SUPPRESS_TEXT`) could be served as static config or live in the React client. Alert categories: MARKET_EVENT ("Market events on tickers I hold or watch"), PORTFOLIO_HEALTH, COMPLIANCE ("approvals, restricted list"), DAILY_DIGEST, SYSTEM.
- **Findings:**
  - Web-layer logic that must become service/view logic: grid/edit rules, `routing_changes`, `validate_preferences` (quiet start/end both-or-neither; severity 1-5; conviction 0-10 only when floor applied; content_level BRIEF|DETAILED; quiet_hours_mode DEFER|SUPPRESS), `summary_line` (a channel is "on" only with a verified, non-opted-out contact AND at least one category routed to it; otherwise "ready, no alerts routed" / "opted out" / "not verified" / "not set up").
  - Data exposure: `load_user_view` returns `state["contacts"]` rows including the push topic address; `contact_rows` hides non-email addresses but `push_setup(...)` returns the topic in clear to its owner (intended). The raw `address` of the user's own email is returned. The API response must not include other users' data (it doesn't) and should omit the global SMTP host / from address from member responses.
  - The `settings` row read in `load_user_view` is unscoped by design (global), no owner filter needed, but is fetched by every member's page load.
  - Statuses: PENDING, DEFERRED, SENDING, SENT, FAILED, SUPPRESSED; suppress reasons: QUIET_HOURS, RATE_LIMITED, OPTED_OUT, ROUTING_OFF, CHANNEL_DISABLED, NO_CONTACT, UNVERIFIED, EMPTY_DIGEST, RATE_LIMITED_DIGESTED, CHANNEL_NOT_ACTIVE.

---

### portfolio_agent/services/views/dashboard_view.py — Daily Command Center data load (`load_dashboard(owner)`)
- **Access:** Member (called with the session owner).
- **Reads:** `load_dashboard(owner: str) -> dict` (no ctx argument — takes a raw owner string; authorization is entirely the caller's). Uses `holdings_db.get_portfolio_by_owner(owner)`, `risk_flags_db.get_active_flags(owner, None)`, `universe_db.get_latest_signal_date()/get_signals(date, min_score=2)`, `watchlist_db.load_watchlist_tickers()` (UNSCOPED), raw SQL via `db_conn()` on `holdings` (portfolio_id scoped), `trigger_events`, `predictions`, `metrics_rolling`, `news_daily_update`, `research`, `fundamentals`, `pipeline_runs`. Returns `{"no_db": True}` if `_dbmod.DB_PATH` does not exist.
- **Writes:** none.
- **Direct SQL / file I/O:** yes — raw SQL (`PRAGMA table_info(holdings)`, multiple SELECTs with `?` params; f-string only for `price_col`, `ph` placeholders list and table/column names that are hardcoded) in the views layer; no injection path found (ticker values are bound parameters). DB file existence check on `DB_PATH`.
- **Subprocess / uploads / unsafe_allow_html:** none (no Streamlit import).
- **Caching:** none inside; the page caches 120 s keyed by owner.
- **Proposed API endpoint(s):** backs `GET /dashboard`. Needs `ctx` (not a raw owner) in the signature: `load_dashboard(ctx)` using `require_context(ctx)` and `ctx.actor`.
- **Findings:** (see app.py findings for the details) predictions queries lack scope filters (can surface private chat forecasts of any owner and shadow the shared row); `load_watchlist_tickers()` unscoped; global tables (`trigger_events`, `metrics_rolling`, `pipeline_runs`) are shared by design; the holding-scoped `trigger_events` filter is applied only in Python (`ev["ticker"] in hset`) after fetching the 25 most-severe events of ALL tickers (LIMIT 25 across all tickers, ordered by severity then recency): a user's held-ticker severity-3 event can be cut out of the 25-row window by other tickers' events -> missed critical item. Hold-sets for rec changes/predictions are correctly filtered by `ticker IN (held)` in SQL. `data_stale` = oldest price (or newest import) older than 10 days; no portfolio for owner -> empty dashboard (never another owner's). `holdings.price_as_of` column optional (feature-detected).

---

### portfolio_agent/services/views/attention_view.py — critical-item nudge for Chat (`get_critical_nudge_items(owner, limit=3)`)
- **Access:** Member (Chat hero screen, `web/pages/4_🤖_Chat.py:427` calls `get_critical_nudge_items(current_context("web:chat").actor, limit=3)`).
- **Reads:** `get_critical_nudge_items(owner: str, limit: int = 3) -> list[dict]` -> `holdings_db.get_portfolio_by_owner(owner)`, raw SQL on `holdings` (portfolio_id scoped), `predictions` (latest per held ticker, `not_challenger_sql`; no scope filter), `trigger_events` (severity 3, processed = 0, last 48 h, ALL rows, filtered in Python to held tickers), `risk_flags_db.get_active_flags(owner, None)` ('risk' source on held tickers). Items: {ticker, title, query}; `query` is a ready-made Chat prompt string (e.g. "There's an unprocessed severity-3 event on X -- analyze it ..." ).
- **Writes:** none.
- **Direct SQL / file I/O:** yes (views-layer raw SQL, parameterized).
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none inside (the Chat page may cache; not in scope).
- **Proposed API endpoint(s):** `GET /attention?tier=critical&limit=3` (merge with the app.py queue builder), used by the Chat hero screen. Take `ctx` not raw owner.
- **Findings:** Mirrors only the CRITICAL tier of `web/app.py::_build_queue` (events, SELL, >20% concentration, risk flags). Differences vs `_build_queue`: SQL weights use `SUM(COALESCE(current_value,0))` (unvalued positions count as $0, whereas the dashboard excludes them from the base); `preds` have no scope filter; the 48 h cut-off uses `datetime.now().isoformat()` local-time (vs SQLite `datetime('now')` UTC in dashboard_view) -> timezone mismatch between the two surfaces; no dedupe per ticker for events (dashboard dedupes). Order is fixed (events, SELL, concentration, risk) and truncated to `limit` with no severity re-sort. The module docstring still says web/app.py has `_build_queue` ("Mirrors") — true; this is duplicated logic.

## Part B: portfolio

# API inventory B — Portfolio page and its components/data modules

Conventions: `ctx` = `web.auth.current_context(source)` (owner minted from the verified login via `identity_from_verified_login`). All files read in full. Endpoint map = `docs/claude/APEX_REENGINEERING_PROMPT.md` §7 (line 198). "Unscoped" = the portfolio_agent function takes no ctx/owner and reads/writes across all portfolios.

## Cross-cutting findings (read first)

1. **Unscoped / system-wide functions called from a Member page (highest priority).** Called with no ctx and no owner, from web/pages/5:
   - `holdings_prices.refresh_holding_prices()` (reprices EVERY holding of EVERY portfolio via `get_holdings()` with no portfolio_id; audit actor is `system_context("price_refresh")`, not the user).
   - `holdings_prices.backfill_missing_price_snapshots()` (same, global).
   - `holdings_db.repair_legacy_history()` (global history rewrite).
   - `holdings_db.get_history_coverage()` (reads `get_holdings()` unscoped plus all of `portfolio_price_history`; shows other owners' counts and dates).
   - `holdings_db.get_holdings_version()` (global fingerprint SQL over `holdings`; used as a staleness key).
   - `holdings_db.get_import_runs(limit=50)` (`import_runs` has NO portfolio/owner column, so Import history lists everyone's filenames, accounts and statement dates). `account_service.list_import_runs_for(ctx, limit)` exists but only authenticates; it still returns unscoped rows.
   - `watchlist_db.load_watchlist_tickers()`, `add_tickers(to_add, cap=70)`, `remove_tickers(to_remove)`, `watchlist_db_status(tickers)`: unscoped. `add_tickers` stamps `LOCAL_OWNER`, and the cap of 70 is global. An owner-scoped `load_watchlist_tickers_for(ctx)` exists but the web layer re-exports only the unscoped ones. Delete removes by ticker across all owners.
   - Also unscoped but harmless-by-nature (shared market data): `company_names.*`, `universe_db.get_sectors`, `yfinance_tools.get_closes_in_range`, `market_data.fetch_last_closes`.
   - API implication: these must become either owner-scoped service calls (take ctx, filter by portfolio_id) or admin-only jobs (`/admin/jobs`). Do not expose them as Member endpoints as-is.
2. **Import preview is built against the LOCAL owner, not the caller.** `holdings_import.render_import_flow` calls `build_plan(parsed, labels, options=...)` WITHOUT `context=`; `build_plan` then uses `local_context("import")` (`verify_identity()` = configured local owner). Only `commit_plan(..., context=current_context("web:import"))` uses the caller. Added/updated/removed diff and `ledger_managed` flags are therefore computed for the wrong portfolio in multi-user mode. The API must pass ctx into both preview and commit, and commit should recompute (or verify) the plan server-side rather than trust a client-held plan.
3. **Shared-instrument write.** `set_instrument_classification` (Accounts panel "Save override") requires the actor to hold the instrument but updates the SHARED `instruments` row (docstring: "applies wherever it is held"), so one member's manual override changes classification for every other owner holding that ticker. Same for `proxy_ticker`. Needs a per-owner override table or an admin-only edit. `expected_version` is not passed (service supports it).
4. **Optimistic concurrency is only half-used.** Used: `set_position`, `remove_position`, `set_position_price` (all with `expected_version=h.get("version")` from the page-load snapshot; `VersionConflict` surfaced as flash). Not used (service accepts it, page passes nothing): `rename_account`, `set_account_type`, `set_retirement_details`, `set_instrument_classification`. No version at all: `archive_account`, `restore_account`, `delete_account_permanently`, `create_account`, `add_position`, `create_synthetic_instrument`, all ledger_service verbs (record_*, void_transaction, set_account_lot_method, switch_to_ledger/snapshot, imports), fund_data_service breakdown set/clear, watchlist. Per the prompt (rule 14), PATCH/PUT/DELETE need If-Match; the missing ones need versions exposed (`accounts.version`, `instruments.version`) or documented as last-write-wins. Ledger is append-only (void), so If-Match is not needed for ledger writes but is for lot-method and switch.
5. **Full account numbers leak into non-masked places.** Masking function: `web/data/portfolio.py::masked_account_number(n)` = strip; `""` if empty; `"···" + last 4` if len > 4; else the number unchanged (so a <=4-char number or a manual account's number (= its name) is shown whole). Leaks found: (a) `account_id()` string = `"{broker}:{account_number}"` is the scope selector value, `st.session_state["scope_account"]`, dataframe group key, and widget keys; in React it would end up in URLs/query strings, so use the numeric `accounts.account_id` instead. (b) Display fallbacks use the raw number when there is no name: page 5 `_account_label`, holdings table `account` column (`account_name or account_number`), group header, edit-form heading, accounts_panel card title (`account_name or account_number`), archived list (`display_name or account_number`), restore flash, ledger_panel account picker names, `trade` flows. (c) Import preview `a.label` (account label) and `Import into` select labels use `display_name or account_number`. The API must return `masked_account_number` always and never the raw number (except possibly an explicit reveal endpoint); `display_name` first, else masked.
6. **GET with side effect.** `health_service.get_health_view(ctx, take_snapshot=True)` default writes a daily snapshot (and may notify) on read. `GET /health-card` / health endpoints should either pass `take_snapshot=False` or be a POST/worker.
7. **Stale links.** `portfolio_health.render_health_home_card` links to `/Portfolio_Health` (page folded into the Portfolio "Health" section); `portfolio_health._load` message says "Accounts page"; `web/data/ledger.py` docstring references deleted `web/data/performance.py` (now `services/views/performance_view.py`). Wealth overview uses `st.page_link("pages/12_👤_Profile.py")`.
8. **Unescaped HTML interpolation (XSS-relevant) — one real hit:** page 5 Watchlist card (`_render_ticker_card`, lines 940-957) interpolates `{ticker}` and `names.get(ticker)` into HTML (including a `title="..."` attribute) with NO escaping. `ticker` is the watchlist row, which is user-typed text (`add_tickers` only does `str(t).upper()`; no regex validation), so a ticker like `"><img src=x onerror=...>` is stored XSS in the app (Streamlit's markdown sanitiser limits scripts, but attribute/HTML injection and layout break are possible). Company name comes from the SEC map (external data; the `title="{...}"` attribute is also unescaped). All other `unsafe_allow_html` interpolations in scope are escaped (see per-file). API: validate tickers with `^[A-Z0-9.\-^=]{1,15}$` server-side, and render as text in React.
9. **Server-side limits absent on holdings upload.** No `maxUploadSize` in `.streamlit/config.toml` (Streamlit default 200 MB). `parse_upload` has no byte limit for CSV/Excel; only PDF is capped (`pdf_statement.MAX_PDF_BYTES` = 25 MB), LLM prompt text is truncated (`MAX_PROMPT_CHARS=15_000`, `STATEMENT_MAX_CHARS=60_000`), ledger CSV is capped (`ledger_csv_import.MAX_BYTES` = 5 MB, `MAX_ROWS` = 20000). Unrecognised CSV and all Excel go to an LLM extractor (file content sent to an external model; LLM output is untrusted and is escaped on display via `esc`). No temp files anywhere (all bytes in memory; `io.BytesIO` for pdfplumber/pandas). No subprocess in scope.
10. **Session-held import state.** `st.session_state["import_flow_<key>"]` stores the whole `ParsedUpload` (all rows, possibly the statement) across reruns; the API needs a server-side `preview_id` with TTL and owner binding (§7 already proposes `/imports/holdings` + `/{preview_id}/commit`).
11. **Formatting rules the React port must keep** (single source `web/styles.py`):
    - `fmt_money(v, decimals=2, signed=False)`: `None`/non-numeric -> `—`; `-$1,234.56` for negatives (minus BEFORE the dollar sign); `+$` only when `signed` and v > 0; thousands separators; never `$0.00` for unknown.
    - `fmt_pct(v, decimals=2, signed=False)`: `None` -> `—`; `X.XX%`; signed uses `+`/`-`.
    - Unknown is never 0: unvalued positions, unknown cost basis, missing cash ("cash unknown" / "Not reported" / `—`), lots with unknown basis (shown "unknown", excluded from gain totals), return `None` gaps (chart `connectgaps=False`).
    - Shares: `_fmt_shares` = `f"{v:,.2f}"` stripping trailing zeros; table column format `%.3f`; ledger qty `_fmt_qty` = `f"{q:,.6f}"` stripped.
    - Table column formats: avg cost/price `$%.2f`; value/cost/gain `$%,.2f`; gain pct `%.2f%%`; leverage `%.1fx`, blank when factor == 1.
    - Chart money axis: compact `$1.23M` / `$12.3k` / `$1,234` (`_compact_money`), y-axis `.3~s`; hover `$%{y:,.0f}`.
    - Gain/loss color: SUCCESS if >= 0 else DANGER; table coverage text always states "N of M valued".
    - Two different unrealized-gain rules exist: Holdings summary (`domain.summarize_holdings`) computes over positions that have BOTH value and cost and says "N of M"; Wealth overview only shows a gain when cost is known for EVERY valued position (`gain=None` otherwise). Keep both.
    - Account number mask `···1234` (see finding 5). Dates are ISO strings, timestamps shown `YYYY-MM-DD HH:MM` (`T` -> space, `[:16]`).
    - Tax/type labels: `account_type.replace('_',' ').title()` + ` · ` + tax treatment lower-cased with spaces. Broker label from `BROKER_META` / `BROKER_LABELS`, else `title()`; `manual` when none.

---

### web/pages/5_💼_Portfolio.py — Portfolio screen shell: section selector (Overview / Holdings / Watchlist / Accounts & Imports / Health); hosts Holdings (scope, summary, table, edit, allocation, performance, rebalance scenario) and Watchlist inline
- **Access:** Member (all of it). `require_login()` only; no admin branch. Contains system-wide actions that should be Admin-only or owner-scoped (see Findings).
- **Reads:**
  - Holdings: `account_service.list_holdings_for(ctx)`, `get_cash_balances_for(ctx)`; grouped client-side by `web.data.portfolio.group_holdings_by_account`, summarised by `domain.summarize_holdings(scoped, scoped_cash)` (re-exported in web/data/portfolio.py).
  - Scope accounts for Performance: `account_service.list_accounts_for(ctx, include_archived=True)`.
  - Company names for table: `company_names.get_company_names(tickers)` (shared); `get_company_name`, `search_companies(query, limit=4)` for watchlist suggestions.
  - Sector allocation: `web.data.portfolio.sector_breakdown(scoped)` -> `universe_db.get_sectors(tickers)` (shared cache); `label_breakdown(scoped, field)`.
  - Performance: `account_service.get_price_history_for(ctx)` (owner-safe: drops rows whose broker/account key is shared with another portfolio), `ledger.transactions_view(ctx, account_pk, show_voided=False)` for every ledger-managed account in scope (N calls, unpaginated), `performance_view.build_trend_series(rows, ledger_accounts=, transactions=)` (pure), `performance_view.benchmark_returns(index_series, start, end)` (pure), benchmark closes `yfinance_tools.get_closes_in_range(symbol, start, end)` for `^GSPC ^IXIC ^DJI` (network, shared).
  - History coverage: `holdings_db.get_history_coverage()` (UNSCOPED).
  - Rebalance: `holdings_db.get_holdings_version()` (UNSCOPED), `predictions_view.research_version()` (newest prediction timestamp), `user_profile_db.get_user_profile_by_owner(ctx.actor)` (owner string from ctx; reads `max_sector_pct|max_issuer_pct`), result via `portfolio_optimizer.recommend_allocation(cash_amount: float, holdings=[scoped rows], owner=ctx.actor)` (user-triggered compute; `scope`/`top_n_candidates` left default).
  - Watchlist: `watchlist_db.load_watchlist_tickers()` (UNSCOPED), `watchlist_db_status(tickers)` (UNSCOPED existence checks in fundamentals/research/predictions; shared data).
  - Overview/Accounts/Health sections delegate: `render_wealth_overview(current_context("web:wealth"))`, `render_accounts_panel()` (ctx "web:accounts"), `render_health_page(current_context("web:health"))`.
- **Writes:**
  - Edit position: `account_service.set_position(ctx, position_id, expected_version=h["version"], shares=, avg_cost=, reason="edited in Portfolio")` (`VersionConflict`, `NotFound` handled). Note `shares=float(e_shares) if e_shares else None`: 0 is sent as `None` = "unchanged", so a user cannot set shares or cost to 0 by editing.
  - Remove position: `account_service.remove_position(ctx, position_id, expected_version=h["version"], reason="removed in Portfolio")`. Audited in the service (audit_events with actor/source).
  - Refresh prices: `holdings_prices.refresh_holding_prices()` (no args; global; writes `holdings` price columns for every portfolio; audit event under system actor). Not owner-scoped.
  - Repair legacy history: `holdings_db.repair_legacy_history()`; Estimate missing history: `holdings_prices.backfill_missing_price_snapshots()` (global history writes; network).
  - Watchlist: `watchlist_db.add_tickers(to_add, cap=70)` (writes `LOCAL_OWNER`; no ctx, no audit), `remove_tickers([ticker])` (global delete by ticker; no audit).
  - Import dialog/Add position dialog delegate to holdings_import.py writes.
  - Streamlit-side only: `holdings_flash`, `bump_holdings_version()`.
- **Direct SQL / file I/O:** none in this file. (SQL happens inside the unscoped tools functions listed above, and web/data/portfolio.py `_enrich_prices` does network I/O via `market_data.fetch_last_closes`.) No file I/O.
- **Subprocess / uploads / unsafe_allow_html:**
  - Subprocess: none. Uploads: none directly (delegated).
  - `unsafe_allow_html`: 19 call sites. Escaped (via `_esc` = `html.escape(quote=True)` or numeric/constant): value summary line (`scope_label`, unvalued tickers), holdings group header (broker/account/masked), totals bar (numbers), allocation table (`r["sector"]`, tickers, colors from palette), trend legend (`it["label"]`), selected-window bar (`first/last` ISO dates from DB, `selected_period` constant), history coverage bar (`labels` map; source keys from DB are rendered through `labels.get(s, s)` unescaped fallback — low risk, DB-controlled enum), rebalance cards (`ticker_label`, `a["why"]`, `r["rationale"]` — LLM/optimizer text, escaped), impact metrics (`lbl` escaped, values numeric), header, onboarding (static), sidebar label (static), scoped CSS block (static). **NOT escaped:** Watchlist ticker card (lines 940-957): `{ticker}` and `{names.get(ticker)}` incl. inside `title="..."` -> flag as XSS-relevant (ticker is user-typed, stored in DB).
  - `st.error(f"Last run failed: {_esc(stored['error'])}")` is markdown not HTML (double-escaped, cosmetic).
- **Caching:** only `@st.cache_data(ttl=1800, show_spinner=False) _load_index_series(start_date, end_date)` (key = the two ISO dates; public index data, no owner needed; decorator is re-declared inside `_render_trend` on every run). No cache on owner data. Session keys that matter: `portfolio_section` / `portfolio_section_request`, `scope_account` (selectbox value = `"{broker}:{account_number}"` string), `holdings_flash`, `holdings_mutation_seq`, `rebal_scenario` ({key, result, error, computed_at}; staleness key = scope, `get_holdings_version()`, mutation seq, `research_version()`, constraints `max_sector|max_issuer`, cash), `rebal_cash` (default 10000, min 0, step 500), `show_import_dialog`, `show_add_dialog`, `import_flow_portfolio`, table filters `hld_search/hld_group/hld_compact/hld_cols/hld_types/hld_classes/hld_tbl_*`, `alloc_group`, `trend_type`, `performance_period` (1M/3M/6M/1Y/All = 30/90/182/365/None days, default 3M), `trend_view`, `wl_search`, `wl_filter_missing`, `add_tickers_input`, section_tile open/closed keys `portfolio_<title>`.
- **Proposed API endpoint(s):**
  - `GET /wealth` (Overview), `GET /holdings?scope=<account_id|all>` (rows + summary + cash + freshness + allocation breakdowns; scope must be the numeric account id; server filters by ctx portfolio), `GET /performance?scope=&period=&type=` (series + benchmark comparisons + coverage; returns `return_method` text and `estimated_dates`).
  - `PATCH /positions/{id}` and `DELETE /positions/{id}` with `If-Match: <position.version>` (§7 has both).
  - MISSING in §7: a rebalance scenario endpoint, e.g. `POST /rebalance/scenarios` (body: `cash_amount`, `scope`) returning the optimizer result + staleness fingerprint inputs (research version, constraint hash) and `GET /rebalance/scenarios/latest` if persistence is wanted (today it is session-only); owner must come from ctx, never from `owner=` (today `recommend_allocation(owner=...)` accepts a raw owner string).
  - MISSING: `POST /holdings/refresh-prices` (owner-scoped version; today global) and `POST /performance/history/repair`, `POST /performance/history/backfill` (owner-scoped or Admin job `/admin/jobs`); `GET /performance/coverage`.
  - `GET/POST /watchlist`, `DELETE /watchlist/{ticker}` (§7 has these); needs `GET /watchlist` response to include per-ticker `{fund,res,pred}` booleans and cap/usage, and owner scoping.
  - Company-name search for suggestions: `GET /instruments/search?q=` (not in §7; reads shared SEC map).
- **Findings:**
  - Unscoped refresh/repair/backfill/coverage/version/import-runs/watchlist (cross-cutting 1) — any Member can reprice and rewrite history for all portfolios; Admin-only or owner-scope them.
  - Owner source is correct for holdings/ledger/history (all via `ctx`). Account selection uses a widget-held string key (`scope_account`) that embeds the raw account number; filtering is client-side over already-owner-scoped rows, so no authz hole, but a numeric id is needed for the API (cross-cutting 5).
  - `recommend_allocation(owner=ctx.actor, holdings=<page rows>)` is given holdings from the client (page); in the API the server must load holdings itself and ignore any client-supplied holdings/owner.
  - Rebalance numbers/labels to keep: cash input USD int, min 0; allocation rows: ticker label, `existing`/`new` badge, `fmt_money(amount)`, reason text; reduce rows `-$trim`; "Undeployed" cash card; impact metrics: `top_sector_pct` shown `X.XX%`, beta/vol/correlation `X.XX`, `expected_return_21d` `+X.XX%`; improved when lower for all but expected return (higher is better); "Stale — <changed keys>" banner.
  - Performance rules to keep: 4 views (Value $ stacked bars with 8 hues + Other, Unrealized gain/loss $, Recorded value change %, Investment return % only when >= 2 observed snapshots); Security-type subset (Stocks/Funds only; `is_fund` = description keywords `ETF, FUND, INDEX FUND, TRUST, TR, SPDR, ISHARES, VANGUARD S&P`) excludes cash and ledger fees; benchmark labels S&P 500 / Nasdaq / Dow Jones; "Vs. S&P 500" = portfolio TWR minus S&P return; estimated dates excluded from returns; ledger fees in window = `fees` + abs(FEE amount) for `start < date <= end`.
  - Edit form quirk: 0 cannot be saved (sent as None).
  - Watchlist: unescaped HTML (cross-cutting 8); cap 70 is global; "Add" resolves only typed symbols (company-name typing yields suggestions, not auto-resolution); remove has no confirm.
  - Holdings-with-no-holdings branch shows onboarding (Import holdings / Add manually).

### web/components/portfolio_sections.py — section selector state helpers for the Portfolio page
- **Access:** Member (UI helper only).
- **Reads:** none (no portfolio_agent calls).
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0.
- **Caching:** session_state `portfolio_section` (segmented control, default `holdings`) and `portfolio_section_request` (one-shot deep link, consumed before the control draws). Section keys: `overview, holdings, watchlist, accounts, health`; labels Overview, Holdings, Watchlist, "Accounts & Imports", Health.
- **Proposed API endpoint(s):** none (React router: `/portfolio/:section`, default `holdings`; `go_to_section_button` = in-app links).
- **Findings:** none. Only note: section is not persisted in URL, so React should put it in the route to make links shareable.

### web/components/wealth_overview.py — Overview section (My Wealth): tracked assets tiles, accounts, goals, year activity, recent activity
- **Access:** Member.
- **Reads:**
  - `web.data.wealth.load_wealth_overview(ctx)` (ctx source `web:wealth`) -> composition below.
  - Year activity: `web.data.ledger.activity_overview(ctx, year)` -> `ledger_service.get_activity_summary_all(ctx, year=)` (current calendar year; errors swallowed so Overview never breaks).
  - Profile link: `st.page_link("pages/12_👤_Profile.py")` (goals are managed there).
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 1 (recent activity row): `label` (type label + ticker), `item["date"]`, `item["account_name"]` are `html.escape`d; amount via `fmt_money`; color constants. Safe. Also `st.markdown(f"**{html.escape(title)}**")` and goal name are escaped but fed to markdown (double-escaped `&amp;` cosmetic bug).
- **Caching:** none (recomputed every rerun; loads all transactions of every ledger account). Session: `go_to_section_button` keys only.
- **Proposed API endpoint(s):** `GET /wealth` (tiles, accounts, goals, activity[8]); `GET /wealth/activity?year=` or fold year-activity into `/wealth` (not in §7: add `GET /activity?year=` returning `get_activity_summary_all`); goals come from `GET /investor-profile`/`GET /profile` (`investor_service.list_goals`) or a `GET /goals`.
- **Findings:**
  - Owner always from ctx. Each account name falls back to `masked_account_number` (good) then `Account {id}`.
  - Tiles: Tracked assets = securities + cash on file; Investments; Cash on file (`—` unless any account reported cash); Unrealized gain/loss shown only when cost known for every valued position, delta `{:+.2f}%` (note not `fmt_pct`, same output).
  - Warning for unvalued positions; static disclaimer "Tracked brokerage assets only ... not a complete net-worth statement"; goals: only status ACTIVE shown, "Targets are personal planning notes".
  - Activity colors: green for DEPOSIT/DIVIDEND/INTEREST/EMPLOYER_MATCH, red for WITHDRAWAL/FEE, primary otherwise; amount shown unsigned (`fmt_money`), `—` when None. Limit 8 newest by `(date, txn_id)`, only ledger-managed accounts, voided hidden.
  - Performance: N transaction fetches per load; API should do this server-side in one query.

### web/data/wealth.py — compose the Overview payload (owner-scoped)
- **Access:** Member (data layer).
- **Reads:** `account_service.list_accounts_for(ctx)`, `list_holdings_for(ctx)`, `get_cash_balances_for(ctx)`; `investor_service.list_goals(ctx)` (ctx.actor owner); `web.data.ledger.transactions_view(ctx, account_id, show_voided=False)` for accounts with `holdings_source == "ledger"`; pure `build_wealth_overview(accounts, holdings, cash_balances, goals, activity)`.
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none.
- **Proposed API endpoint(s):** `GET /wealth` (move `build_wealth_overview` into `portfolio_agent/services/views/` per Phase 0 pattern; response model with `accounts[]`, totals, `goals[]`, `activity[]`).
- **Findings:** Accounts here exclude archived and paper? (`list_accounts_for` default: active, no paper). `accounts[*]` is the raw account row spread (`**account`), so the API response must whitelist fields and replace `account_number` with the masked value (raw number would otherwise be returned). Cash: `cash_on_file` sums only reported cash; `tracked_assets = securities + cash_on_file`. `unrealized_gain_pct = gain / cost_basis * 100` over costed positions.

### web/components/accounts_panel.py — "Accounts & Imports" section: accounts cards (rename/type/plan details/archive/delete/restore), instrument classification, ledger, import, manual add, ticker-less fund add and fact-sheet breakdown, import history
- **Access:** Member.
- **Reads:** ctx source `web:accounts`.
  - `account_service.list_holdings_for(ctx)`, `get_cash_balances_for(ctx)`, `list_accounts_for(ctx)` (called 3x: for accounts, types, rows), `list_accounts_for(ctx, include_archived=True)` (archived list).
  - Statement price note: `investor_settings_db.get_portfolio_settings()` (global settings row id=1, key `statement_price_max_age_days`, default 100; not owner-scoped), `price_freshness.is_statement_priced`, `is_statement_price_stale`, `statement_price_due_date`.
  - `holdings_db.get_import_runs(limit=50)` (UNSCOPED, see cross-cutting 1).
  - `domain` lookups: `ACCOUNT_TYPES, ASSET_CLASSES, INSTRUMENT_TYPES, is_synthetic_ticker, tax_treatment`.
  - Delegates: ledger_panel, holdings_import forms.
- **Writes:** (all `current_context("web:accounts")`, audited inside services)
  - `account_service.rename_account(ctx, account_pk, name)` (no expected_version).
  - `account_service.set_account_type(ctx, account_pk, new_type, reason=)` (no expected_version).
  - `account_service.set_retirement_details(ctx, account_pk, reason=, plan_name, provider, vested_balance, loan_balance)` (no expected_version; vested/loan 0 -> None).
  - `account_service.archive_account(ctx, account_pk, reason=)` / `restore_account(ctx, account_id, reason=)` (no version; archive has no confirm).
  - `holdings_import.confirm_remove` -> `account_service.delete_account_permanently(ctx, account_pk, reason=)` (hard delete of positions+cash; confirm dialog; irreversible).
  - `account_service.set_instrument_classification(ctx, instrument_id, instrument_type=, asset_class=, leverage_factor=, proxy_ticker=, reason=)` (shared instrument; see cross-cutting 3).
  - `account_service.set_position_price(ctx, position_id, price, expected_version=h["version"], reason=)` for ticker-less funds (versioned).
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / delegated / 3 call sites (account card header, account card summary, archived list). All dynamic text via `esc()` (name, masked, broker, type label, plan line, last import, price dates, statement note); `_stmt["color"]` constants. Safe. Note `acct["masked"]` is masked, but `name` falls back to the raw `account_number`.
- **Caching:** none. Session keys: `holdings_flash` (+ `bump_holdings_version`), widget keys indexed by loop position `rename_{i}`, `type_{i}`, `archive_{i}`, `remove_{i}` (index-based, fragile if list order changes between render and click; the service call itself uses `account_pk` captured at render time), `cls_pick`, `cls_t_/cls_a_/cls_l_/cls_p_{instrument_id}`, `cit_price_{position_id}`, tile keys `accounts_*`.
- **Proposed API endpoint(s):** `GET/POST /accounts`, `PATCH /accounts/{id}` (name, account_type, retirement details; add `If-Match`), `POST /accounts/{id}/archive`, `POST /accounts/{id}/restore`, `DELETE /accounts/{id}` (require typed confirmation + If-Match; maybe a `?confirm=` param), `PATCH /instruments/{id}/classification` (§7; decide ownership model), `PUT /positions/{id}/price` (§7; If-Match), `GET /imports` (import history, must be owner-scoped). `POST /instruments/synthetic`, `GET/PUT/DELETE /instruments/{id}/manual-breakdown` as in §7 (path param should be the synthetic ticker or instrument id of an instrument the owner holds). `GET /accounts` should return the classification table (type, asset class, sub-class, leverage, proxy, `classification_source`) and per-account statement-price note and plan line.
- **Findings:**
  - Import history leaks across owners (cross-cutting 1); needs `portfolio_id` on `import_runs` or a join through accounts.
  - Classification is a shared-row write (cross-cutting 3).
  - Version checks missing on rename/type/plan/archive/restore/delete (cross-cutting 4).
  - Account card shows raw account number when no name; archived list `display_name or account_number`.
  - Display rules: card shows `fmt_money(value)` securities `(valued of count valued)` or `—`, ` · cash <b>$</b>` else `cash unknown`, "Last imported" = max `synced_at[:16]` with T->space, "prices as of first → last"; plan line bits: plan, provider, `statement <date>`, `vested $`, `unvested $ (left out of Health)` when > 0.005, `loan $ (not a holding)`; type label `Type not set` / `Title Case · tax treatment`; retirement types `401K ROTH_401K 403B 457B` get plan fields; ticker-less shown as `(no ticker)` with name; statement-price staleness `> statement_price_max_age_days` ("Needs next statement"). Leverage must be non-zero and within +/-5 (service); proxy ticker uppercase real symbol only.
  - `list_accounts_for` called three times per render (use one).

### web/components/holdings_import.py — shared 4-step holdings import (choose -> map -> preview -> confirm), manual add-position form, ticker-less fund form, fact-sheet breakdown form, remove-account confirm dialog
- **Access:** Member.
- **Reads:**
  - `holdings_import.parse_upload(content: bytes, filename: str, fallback_broker: str)` (pure parse; PDF/Excel/unrecognised CSV through LLM).
  - `holdings_import.build_plan(parsed, labels, options=ImportOptions(...))` — NO `context=` passed (uses local owner; cross-cutting 2).
  - `account_service.list_accounts_for(current_context("web:import"))` (excludes `is_paper`), `account_service.list_cit_instruments_for(ctx)` (owner-held ticker-less funds), `fund_name_lookup.looks_like_public_fund(name, hint)`, `fund_name_lookup.suggest_tickers(rows)` (network: YFinance name search, shared), `fund_data_service.get_manual_breakdown_for(ctx("web:breakdown"), ticker)`.
  - `web.data.portfolio._enrich_prices([holding])` (network quote lookup).
- **Writes:**
  - Commit: `holdings_import.commit_plan(plan, context=current_context("web:import"))` (replaces the complete holdings of each account in the file; one transaction and one audit event per account; also writes an `import_runs` row; fetches prices). No expected_version; the plan was built from a possibly stale diff (and for the wrong owner, see cross-cutting 2).
  - Manual add: `account_service.create_account(ctx, broker="manual", display_name=, account_type=)` then `account_service.add_position(ctx, account_pk, enriched_position, as_of_date=today, reason="added manually")`; handles `DuplicateAccount`, `DuplicatePosition`.
  - Ticker-less fund: `account_service.create_synthetic_instrument(ctx, plan_name=, fund_name=, asset_class=, proxy_ticker=, reason=)` then `add_position(ctx, account_pk, {...ticker CIT:..., shares, current_price, current_value})`.
  - Fact-sheet breakdown: `fund_data_service.set_manual_breakdown(ctx, ticker, asset_class_pct: dict, sector_pct: dict|None, as_of=iso)` (validated, audited, private per owner; `ValueError`/`PermissionError`), `fund_data_service.clear_manual_breakdown(ctx, ticker)`.
  - Delete account: `account_service.delete_account_permanently(ctx, account_pk, reason=)`.
  - Server-side state: `st.session_state["import_flow_<key>"]` = {step, labels, sig, parsed, suggestions}.
- **Direct SQL / file I/O:** none (everything in memory; bytes from `uploaded.read()`).
- **Subprocess / uploads / unsafe_allow_html:**
  - Upload: `st.file_uploader` accepts `csv, xlsx, xls, pdf` (type check is by extension via Streamlit + content sniffing `is_pdf`/`is_excel` in parse_upload). Size: no check in this module; Streamlit default 200 MB; PDF capped 25 MB in `pdf_statement`; scanned PDFs refused (`NoTextLayerError`); PDF text redacted before the LLM. No temp file; `io.BytesIO`. Dedup of reruns by `sig=(name, size)`.
  - Flow: choose file+broker (`fidelity|vanguard|other`) -> `parse_upload` -> map step (nicknames for account groups lacking an account number, required non-empty) -> preview (diff table per account: add/update/remove/unchanged, cash line, ledger-managed accounts are compared not applied) -> explicit "Confirm & import" -> `commit_plan`. Preview is rebuilt on every rerun from `ImportOptions` read out of session_state widget keys (`{key}_fp_*`, `_ft_*`, `_fm_*`, `_am_*`, `_remove_missing`).
  - Statement import options: `remove_missing` default False; `account_map` (the plan's account -> existing `account_id`, widget int); funds-with-no-ticker: proxy ticker, "Treat as" (Automatic / A new fund / Existing CIT ticker), suggested-ticker confirm.
  - LLM: unrecognised CSV, all Excel, and PDFs are sent to an LLM extractor (output untrusted; values rendered through `esc`).
  - `unsafe_allow_html`: 11 call sites (steps header, plan summary, statement header/check/extras, funds table cells). Every dynamic string passes `esc()` (broker label, statement date, label, plan name/provider, fund_name, instrument_hint, ticker, cit_name); the rest are ints or `fmt_money`/`_fmt_shares` output. No unescaped user/LLM/DB value found.
- **Caching:** none (`st.cache_*`). Session keys above; `holdings_mutation_seq`; `holdings_flash` set to `result.message`; dialog keys `show_import_dialog` / `show_add_dialog` (owned by the page).
- **Proposed API endpoint(s):** `POST /imports/holdings` (multipart: `file`, `broker`; returns `preview_id`, `needs_labels[]`, plan diff; enforce size <= e.g. 10 MB for CSV/XLSX, 25 MB PDF, magic-byte sniff, no temp files, LLM-use disclosure), `POST /imports/holdings/{preview_id}/commit` (body: labels, options {remove_missing, account_map, funds}; owner-bound, TTL, recompute plan with ctx, idempotent), `GET /imports` (history, owner-scoped). Manual add: `POST /accounts` + `POST /accounts/{id}/positions`. CIT: `POST /instruments/synthetic`. Breakdown: `GET/PUT/DELETE /instruments/{id}/manual-breakdown`. Optionally `POST /imports/holdings/lookup-tickers` for the ticker suggestion button (§7 lacks it) and `GET /instruments/cit` (list owner-held ticker-less funds) which the breakdown/import forms depend on.
- **Findings:**
  - Preview built with local owner context (cross-cutting 2) and session-held `ParsedUpload` (cross-cutting 10); no server-side upload size cap for CSV/Excel (cross-cutting 9).
  - Import REPLACES complete holdings of each account in the file including manually added positions; the UI states this and it must stay prominent. Ledger-managed accounts are compared (MATCH/DIFFERENT/ONLY_IN_LEDGER/ONLY_IN_STATEMENT), never applied.
  - Manual add: new account = broker `manual`, account_number = typed name; position price fetched live (`_enrich_prices`); `cost_basis_total = round(shares*avg_cost, 2)` when both given; ticker uppercased/stripped; 0 shares/cost -> None. `chosen == NEW` uses widget-held `acct`-less path.
  - Breakdown validation: asset classes (`stock, bond, cash, other`) must sum to 100 (+/-0.01); sectors (11 fixed GICS-style names) sum to 100 if any given; date max today.
  - Account selection comes from a widget (`account_id` string key -> `acct["account_pk"]`), but every service call re-checks ownership via ctx, so no authz hole.
  - Delete dialog wording ("can't be undone ... use Archive") must be kept.

### web/components/ledger_panel.py — per-account transactions ledger UI (transactions, add, lots & gains, activity, reconcile, import/export, ledger settings)
- **Access:** Member.
- **Reads:** all through `web.data.ledger` (-> `ledger_service` / `account_service`) with `ctx` from the caller (`web:accounts`) and `accounts = list_accounts_for(ctx)`:
  - `ledger_overview(ctx, account_pk)` -> `led.get_account_ledger_info(ctx, account_id)`, `led.get_ledger_summary(ctx, account_id)`.
  - `transactions_view(ctx, aid, types, ticker, date_from, date_to, clearance, show_voided)` -> `led.list_transactions(ctx, aid, include_voided=True)` (filters/sort in Python; shows newest 500 only, export for full).
  - `voidable_choices(ctx, aid)`; `lots_view(ctx, aid)` -> `led.get_lots(ctx, aid, open_only=True)`; `realized_gains_view(ctx, aid, year=)` -> `led.get_closures(ctx, aid)`.
  - `reconciliation_view(ctx, aid, text, as_of=)` -> `led.reconcile_account(ctx, aid, positions, cash, as_of=)`.
  - `import_suggestion(raw)` -> `led.suggest_csv_mapping(raw)` (no ctx, pure), `import_preview(ctx, aid, raw, mapping)` -> `led.preview_transactions_csv`, `history_preview(ctx, aid, raw, mapping)` -> `led.preview_history_csv`.
  - `activity_view(ctx, aid, year)` -> `led.get_activity_summary(ctx, aid, year=)`; `export_files(ctx, aid, year=)` -> `led.export_transactions_csv(ctx, aid)`, `led.export_realized_gains_csv(ctx, aid, year=)`; `switch_preview(ctx, aid, opening_date, basis_overrides=, allow_unknown_basis=)` -> `led.preview_switch_to_ledger`.
- **Writes:** (all via ctx; the services authorise (account must belong to the caller), validate and audit; none take `expected_version`)
  - `submit_transaction(ctx, aid, kind, v)` -> `led.record_trade(ctx, aid, ticker, side, qty, price, date, fees=, lot_method=, memo=)`, `record_cash_transfer(ctx, aid, kind, amount, date, contribution_source=, memo=)`, `record_income(ctx, aid, kind, amount, date, ticker=, memo=)`, `record_employer_match(...)`, `record_fee(...)`, `record_split(ctx, ticker, numerator, denominator, date, account_id=, memo=)`.
  - `void(ctx, txn_id, reason)` -> `led.void_transaction(ctx, txn_id, reason=)` (reason required; append-only, nothing deleted).
  - `import_commit(ctx, aid, raw, mapping, filename)` -> `led.import_transactions_csv(ctx, aid, raw, mapping, filename=)`; `history_commit(...)` -> `led.import_history_csv(...)`; `history_clear(ctx, aid)` -> `led.clear_history(ctx, aid, reason="Accounts page")`.
  - `led.set_account_lot_method(ctx, aid, method|None, reason="Accounts page")`, `led.switch_to_snapshot(ctx, aid, reason=)`, `led.switch_to_ledger(ctx, aid, opening_date, basis_overrides=, allow_unknown_basis=, reason=)`.
  - Clearance: a trade without pre-clearance approval is stored with `clearance_status="missing"` and the user is notified (service-side).
- **Direct SQL / file I/O:** none. Downloads: `st.download_button` of in-memory CSV text (`transactions`, `realized_gains`).
- **Subprocess / uploads / unsafe_allow_html:**
  - Uploads: two `st.file_uploader`s, `csv, txt`: (1) transactions CSV (only for ledger accounts), (2) "history" CSV (past activity; also for snapshot accounts). Limits enforced in `ledger_csv_import.read_csv`: 5 MB, 20,000 rows, utf-8-sig then latin-1, headers required. No temp files (`up.getvalue()` bytes). Flow: upload -> `suggest_csv_mapping` (auto-detects Fidelity "History for Account" and Vanguard OfxDownload) -> user maps 9 fields (`date*`, `type*`, `ticker`, `quantity`, `price`, `amount`, `fees`, `external_ref`, `contribution_source`) -> preview (new / duplicate / skipped / invalid per row, dry-run through ledger replay, first 300 rows shown) -> Confirm button disabled unless `can_import` / `can_save` -> commit. Duplicates are skipped; rows on or before ledger start and MM sweeps are skipped; re-uploading history adds nothing. Raw bytes are re-sent on every rerun (preview/commit are stateless on the server).
  - `unsafe_allow_html`: 6 sites: badge row, transactions table (every cell `_e()`), reconcile badge + table (`_e()` on ticker; numbers via `_fmt_qty`), plus badges. Memo, ticker, contribution_source, type labels all escaped. Safe.
  - Subprocess: none.
- **Caching:** none. Session keys: `ledger_flash` (kind, msg), widget keys suffixed by account id (`{key}_account`, `_ft_`, `_fk_`, `_fc_`, `_fv_`, `_df_`, `_dt_`, `_addtype_`, `_void_*`, `_gy_`, `_ay_`, `_rec_*`, `_up_`, `_map_{aid}_{field}_{file_id}`, `_hup_`, `_lm_`, `_open_`, `_ov_`, `_confirm_`, ...).
- **Proposed API endpoint(s):** §7 lists `GET/POST /accounts/{id}/ledger`, `POST /accounts/{id}/ledger/import` (preview), `POST /accounts/{id}/ledger/import/{preview_id}/commit`. Missing, to add: `POST /ledger/transactions/{txn_id}/void` (body `reason`) (or `POST /accounts/{id}/ledger/{txn_id}/void`); `GET /accounts/{id}/ledger?type=&ticker=&from=&to=&clearance=&include_voided=&cursor=&limit=` (paginate, limit <= 200); `GET /accounts/{id}/lots` (open lots + `basis_unknown`), `GET /accounts/{id}/realized-gains?year=` (tax lots; totals short/long/total + unknown-basis counts), `GET /accounts/{id}/activity?year=`; `POST /accounts/{id}/reconcile` (text/positions body; read-only); `POST /accounts/{id}/ledger/switch/preview` and `POST /accounts/{id}/ledger/switch` (+ `switch-back`); `PUT /accounts/{id}/lot-method`; `GET /accounts/{id}/ledger/export?kind=transactions|realized_gains&year=` (CSV download); history import: `POST /accounts/{id}/history/import` (preview), `.../{preview_id}/commit`, `DELETE /accounts/{id}/history`; `POST /accounts/{id}/ledger/csv-mapping` (suggest mapping). §7 "ledger/import (preview)" lacks the column-mapping step and the history-file variant.
- **Findings:**
  - Account id comes from a selectbox over `list_accounts_for(ctx)`, but every service call authorises via ctx (good). `void(ctx, txn_id, ...)` identifies the transaction only by txn_id from the widget; the service must check the txn belongs to the caller (service-level, expected). In API, return 404 for foreign ids.
  - `FormError`/service errors are shown verbatim (`str(exc)`); API must map to RFC 9457 problem+json without internals.
  - Money/number rules: price `%.4f`, shares `%.6f`, amount/fees `%.2f`; DEPOSIT sources `EMPLOYEE, EMPLOYER, ROLLOVER, TRANSFER, OTHER`; lot methods `FIFO, LIFO, HIFO` (SPECIFIC exists in service but not offered); type list (BUY, SELL, DEPOSIT, WITHDRAWAL, DIVIDEND, INTEREST, EMPLOYER_MATCH, FEE, SPLIT) + display-only OPENING_BALANCE, VOID; voided rows and their VOID rows are struck through, can't void a void; clearance labels: approved = "Cleared"(good), missing = "No approval"(bad), not_required = "Not required"(neutral), unknown = "Unchecked"(warn).
  - Unknown-basis lots: "unknown" shown, excluded from gain totals, with counts and proceeds in a caption. "Long-term = held more than a year. Wash sales are not adjusted."
  - Snapshot account: recording a transaction is history only; switch to ledger requires opening balance date (default yesterday, max today), per-position cost basis overrides or an "open at 0 and flag" checkbox, an "I understand" confirmation; switching back clears lots, keeps transactions.
  - Paper accounts: no pre-clearance check.
  - Transactions table limited to newest 500 (client-side slice) and previews to 300 rows: the API should paginate server-side.

### web/data/ledger.py — page-data functions for the ledger panel (formatting/dispatch over ledger_service)
- **Access:** Member (all functions take `ctx`; owner check in the service).
- **Reads:** listed under ledger_panel (`ledger_overview`, `transactions_view`, `voidable_choices`, `lots_view`, `realized_gains_view`, `clearance_summary`, `switch_preview`, `parse_statement_text` (pure), `reconciliation_view`, `activity_view`, `activity_overview(ctx, year)`, `export_files`). `export_files` builds a filename slug from the account name (`[^a-z0-9]+` -> `-`).
- **Writes:** `submit_transaction`, `void`, `import_commit`, `history_commit`, `history_clear` (see ledger_panel).
- **Direct SQL / file I/O:** none (CSV is returned as text).
- **Subprocess / uploads / unsafe_allow_html:** none / delegates raw bytes / 0.
- **Caching:** none.
- **Proposed API endpoint(s):** move to `portfolio_agent/services/views/ledger_view.py` (pure shaping) behind the ledger endpoints above. `parse_statement_text` is the reconcile-body parser (separator order tab > `;` > `,` > whitespace; `$` and thousands commas accepted only if separator is not a comma; `CASH, amount` line; `#` comments) and must be reproduced server-side or in the client with the same rules.
- **Findings:** `submit_transaction` quirks to keep: SELL with price 0 allowed (`v.get("price") == 0`), BUY price required; DIVIDEND needs ticker, INTEREST optional; EMPLOYER_MATCH = either cash `amount` or (`ticker`,`quantity`,`price`) in shares, default `contribution_source="EMPLOYER"`; SPLIT forwards to `record_split(...)[0]`; `_req` treats 0/empty as missing. Docstring references deleted `web/data/performance.py`. Responses embed `l["origin"]`, memos (user text) — escape in React.

### web/components/portfolio_health.py — Health section (checkup) and a compact home card
- **Access:** Member.
- **Reads:** `health_service.get_health_view(ctx)` with ctx `web:health` (default `take_snapshot=True`, so a read writes the daily snapshot and may notify; see cross-cutting 6). Returns `{health (household + scopes + profile + unvested), snapshot, vs_last, vs_30d, last_date, thirty_days_date}`; `NotAuthorized` -> "You don't have a portfolio here yet". Home card calls the same, swallowing every exception.
- **Writes:** none from the UI (the snapshot write above is a side effect of the read).
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 8 sites: all dynamic text through `html.escape` (check title/summary, change title/label, chip explanations); `status` strings and style colors are enum/constant (status label fallback `_LABEL.get(status, status)` is unescaped but values come from `HealthStatus`). `st.code(json.dumps(c.metrics))` plain. Safe. Home card contains a hard-coded link `/Portfolio_Health` (stale).
- **Caching:** none. Session: `health_scope` (selectbox of "Household" / accounts / tax buckets, label shows `N action · N watch · N unknown`), tile `health_changes`.
- **Proposed API endpoint(s):** `GET /health-card` (home) and a full `GET /health` (scopes, checks, details/metrics, changes) — §7 only lists `/health-card`, so add `GET /health?scope=` and `GET /health/changes`. Make them side-effect-free (`take_snapshot=False`) and run the snapshot in a job/POST.
- **Findings:** No single overall score by design (counts of ACTION / WATCH / UNKNOWN / GOOD; ordering ACTION > WATCH > UNKNOWN > GOOD; UNKNOWN never counted as good). Profile line wording: "Judged against your <Profile> profile (default|from your quiz|chosen by you) and a $X emergency reserve (your own|default)". Unvested employer money excluded caption (first 4 accounts, `$` with commas, 0 decimals). Scope value text `of $N,NNN` (0 decimals, not `fmt_money`). Disclaimer text must be kept verbatim ("educational, not investment, tax or legal advice ... does not tell you to buy or sell"). `check.metrics` JSON shown to users: API must whitelist (could contain account identifiers). Owner always from ctx.

### web/components/portfolio_cards.py — number-format helpers (`_fmt_shares`, `_pnl_html`)
- **Access:** Member (pure helpers).
- **Reads:** none. **Writes:** none. **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0 (returns an HTML span string used by callers with `unsafe_allow_html`; values are numbers and constant colors from `fmt_money`/`fmt_pct`, safe).
- **Caching:** none.
- **Proposed API endpoint(s):** none (client formatting).
- **Findings:** Formatting contract: `_fmt_shares(None/invalid) = "—"`, else `"{:,.2f}"` with trailing zeros and dot stripped; `_pnl_html(cost, value)` = `gain = value - cost`, `pct = gain / cost * 100`, color SUCCESS when gain >= 0 else DANGER, text `fmt_money(gain, signed=True) (fmt_pct(pct, signed=True))`; any exception (including `cost == 0` or None) returns `—`.

### web/components/portfolio_charts.py — Plotly renderers (value stack, trend lines, sector donut)
- **Access:** Member (pure rendering; no data access).
- **Reads:** none (consumes `series` from `performance_view.build_trend_series` and `breakdown` from `web.data.portfolio.sector_breakdown`).
- **Writes:** none. **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0. Plotly hover templates interpolate ticker labels (Plotly escapes HTML-like text partially; tickers come from owner data).
- **Caching:** none.
- **Proposed API endpoint(s):** none (React charts consume `GET /performance` and `GET /holdings` allocation arrays; the series math stays server-side in `performance_view`).
- **Findings:** Port-critical rules: palette `#2a78d6 #eb6834 #1baf7a #eda100 #e87ba4 #008300 #4a3aa7 #e34948`, 8 fixed slots in order of latest value (largest first, ties by name), further series fold into "Other (N positions)" grey `#9CA3AF`; funds hatched; cash series "Ledger cash" `#A8B3C2` stacked; total label on top only when <= 31 bars; trading days on a category axis (no weekend gaps) with at most ~12 tick labels (`step = len//12`), ticks formatted `%b %d`; y-axis `$` with `.3~s`; y max = 1.12 x max total. Trend views: gain ($, green `#059669` fill), change (%, blue `#2563EB` total + per-ticker lines hidden until legend click `legendonly`), return (%, purple `#7C3AED`, gaps not connected); benchmarks dashed (S&P `#111827`, Nasdaq `#0891B2`, Dow `#D97706`), y tickformat `+.2f` and `%` suffix for pct views; donut: hole 0.58, up to 7 slices + "Other (N sectors)", labels outside for slices >= 3%, center annotation `$total securities`. No `Unknown view` fallback except `ValueError`.

### web/components/portfolio_cards.py (see above) and web/components/trade_plan_view.py — trade-plan blocks on forecast rows (entry/stop/target/time stop/R:R), history-replay bar, owner custom plan form
- **Access:** Member (the shared-plan blocks are public-market data; the "YOUR PLAN" / protective blocks and the form are owner-private; used by the Predictions page, not by Portfolio page 5).
- **Reads:**
  - `trade_plan_db.get_plans(prediction_ids)`, `plan_sim_db.get_sims(ids)`, `get_flagged_ids(ids)`, `get_raw_convictions(ids)` — no ctx; shared rows for `scope == shared_market` and not `is_own_private`; best-effort (exceptions swallowed).
  - `plan_validation.p_blend(int(horizon_days), p_target_first, conviction)` (learned blend, shown only if it beat the replay).
  - Owner part (`ctx = current_context("web:plans")`): `investor_service.get_protective_plan(ctx, prediction_id, fetch_history=None)` (DOWN forecast, only if actor holds the ticker; else None) and `investor_service.get_custom_plans(ctx, [prediction_id])` (actor's own `custom_long`).
  - Constants: `trade_plan.NO_PLAN_REASONS`.
- **Writes:** `investor_service.create_custom_plan(ctx, prediction_id, stop_rule=, stop_param=, target_rule=, target_param=, reason="own plan from the UI")` (service authorises, applies the plan rules, keeps history, audits; no expected_version; refusal returns `plan_status != "planned"` with `message`/`no_plan_reason`; `NotHeld` for a DOWN forecast on a non-held ticker). Nothing places an order.
- **Direct SQL / file I/O:** none directly (db helper modules are called; `get_plans/get_sims/...` are unscoped by design: shared-market predictions only).
- **Subprocess / uploads / unsafe_allow_html:** none / none / 2 call sites (`render_row_plans` shared block, owner block). Text fields escaped (`_html.escape` on rule line, reason, time_stop_date). Unescaped but numeric/enum: `horizon_days` label, `sim["hist_target|hist_stop|hist_timeout"]`, formatted `$` values, `sim.paths` ints, constants `src`/`title`. `no_plan_reason`/`message` are escaped. Low risk.
- **Caching:** none; form keys `own_plan_<p{id}>`, `p{id}_sr/_sv/_tr/_tv`.
- **Proposed API endpoint(s):** plan blocks should be part of the prediction payloads (`GET /predictions`, `GET /predictions/{ticker}`: embed `plan`, `sim`, `blended_odds`, `flagged`), plus owner-private `GET /predictions/{id}/my-plan`, `PUT /predictions/{id}/my-plan` (body: stop_rule, stop_param, target_rule, target_param; NOT in §7; add). Stop rules: `atr | pct | range_low | range_mid | price`; target rules: `r_multiple | price`; the pct field is a percent in the form but a fraction (value/100) in the service (`to_service_args`); `range_*` days integer 2-60; ATR 0.1-20; pct 0.1-50; price 0.01-1,000,000; R-multiple 0.1-20 (default target 2.0).
- **Findings:** The "Private sizing" ("Max loss $X -> N shares") only renders when the caller passes `sizing`; this module never loads a portfolio (comment says so). `render_row_plans` reads plan tables with no ctx, so the caller must have already limited rows to `shared_market`. `_render_owner_plans` is silent on any auth error (`except Exception: return`), hiding failures. Display rules: rounded-down stop wording ("rounded down" unless rules_version `trade-plan-v1`), `Sim disagrees` chip, "Not a prediction" disclaimers, "No order is placed and nothing here is a short sale" — keep verbatim.

### web/data/portfolio.py — pure holdings shaping helpers and the ONLY masking function
- **Access:** Member (pure helpers + two network/data lookups).
- **Reads:** `market_data.fetch_last_closes(tickers)` (inside `_enrich_prices`, errors swallowed; shared market data), `universe_db.get_sectors(tickers)` (inside `sector_breakdown`, shared cache), re-exports `domain.summarize_holdings` and `holdings_import.missing_account_labels`.
- **Writes:** none (`_enrich_prices` mutates the passed dicts in memory only).
- **Direct SQL / file I/O:** none (the helpers it calls do the SQL; no direct SQL here).
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0. (`sys.path.insert` at import.)
- **Caching:** none.
- **Proposed API endpoint(s):** relocate to `portfolio_agent/services/views/` (holdings view): `account_id()` string key should be dropped (use numeric id), `masked_account_number()` becomes the API-wide mask (rule 15), `holdings_table_rows`, `sector_breakdown`, `label_breakdown`, `group_holdings_by_account` become `GET /holdings` response shaping.
- **Findings:** Rules to preserve: `masked_account_number` = `""` for empty, `···` + last 4 for > 4 chars else unchanged; `account_id` = `"{broker or 'unknown'}:{number.strip()}"`; `group_holdings_by_account` groups by (broker or "unknown", stripped number) and `value = sum(current_value or 0)` (unvalued counted as 0 in that card total but flagged in `unvalued`; the card shows `—` if none valued); `sector_breakdown`: row sector else cached universe sector, else `Funds & ETFs` for funds else `Unknown`; unvalued excluded and counted; `pct` 2 decimals; `label_breakdown`: `UNKNOWN` -> "Unclassified", others `replace('_',' ').title()`; `holdings_table_rows`: gain only when both value and cost known, `gain_pct` only if cost truthy, `leverage` None when factor == 1, `instrument_type`/`asset_class` default `UNKNOWN`, `broker` default `manual`, description falls back to SEC name map. `_enrich_prices` does a synchronous yfinance lookup in the request path (manual add) — move to a job or time-box it.

### web/data/watchlist.py — thin re-export of watchlist_db (load/status/add/remove)
- **Access:** Member (but backing functions are unscoped).
- **Reads:** `watchlist_db.load_watchlist_tickers()` (no ctx; all owners), `watchlist_db_status(tickers)` (existence in fundamentals/research/predictions).
- **Writes:** `watchlist_db.add_tickers(to_add, cap=70)` (inserts `owner=LOCAL_OWNER`), `remove_tickers(to_remove)` (DELETE by ticker for all owners). No audit, no version.
- **Direct SQL / file I/O:** none in this module (SQL in `watchlist_db`; it opens `DB_PATH` directly for status).
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0.
- **Caching:** none.
- **Proposed API endpoint(s):** `GET /watchlist`, `POST /watchlist` (body `tickers[]`, regex-validated), `DELETE /watchlist/{ticker}` (§7). Back them with `watchlist_db.load_watchlist_tickers_for(ctx)` and owner-scoped add/remove (new `add_tickers_for(ctx, ...)`, `remove_tickers_for(ctx, ...)`), per-owner cap, audit event; keep `list_owners_watching` / `list_tickers_by_owner` for the notification job only.
- **Findings:** A scoped read (`load_watchlist_tickers_for`) already exists but is not re-exported, so the web layer uses the unscoped one; add/remove have no ctx at all -> cross-tenant delete and the cap (70) is global (one owner can exhaust it). See cross-cutting 1 and 8 (no ticker validation).

### portfolio_agent/services/views/performance_view.py — pure series builder for Performance (value, cost, gain, Modified Dietz / TWR return, benchmark returns)
- **Access:** Member (pure; callers pass owner-scoped rows).
- **Reads:** none by itself (imports `holdings_db.OBSERVED_SOURCES` constant only). Inputs: `rows` = owner-scoped `get_price_history_for(ctx)` rows (date, broker, account_number, ticker, shares, close_price, market_value, cost_basis, source); `ledger_accounts` map `(broker.lower, account_number)` -> {`ledger_start_date`, `include_cash`}; `transactions` = owner-scoped `transactions_view` rows tagged with broker/account_number.
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none / none / 0.
- **Caching:** none (the page caches benchmark closes only).
- **Proposed API endpoint(s):** `GET /performance` calls `build_trend_series` + `benchmark_returns` + `normalize_index_series` server-side (period filter, security-type filter, scope), returning the series arrays, `return_method`, `estimated_dates`, `return_start_date/end_date`, `return_intervals`, `ledger_cash_coverage`, fees-in-window, and benchmark `{return_pct, start_date, end_date, series_pct}` for `^GSPC ^IXIC ^DJI`. Benchmark closes must be cached server-side (ttl 1800s, key = symbol+dates; public data).
- **Findings:**
  - Definitions to preserve: `value` = securities (+ ledger cash for ledger accounts that include cash); rows before an account's `ledger_start_date` are dropped; `gain = value_securities - cost`, `gain_pct = gain / cost * 100` (0 when cost is 0); `recorded_change_pct` is vs first value and moves on buys/sells (NOT a return); return = Modified Dietz per observed-snapshot interval, chain-linked (TWR), restarts (anchored at 0%) after any interval with an unobserved/estimated end date or zero/negative denominator; external flows: ledger DEPOSIT/WITHDRAWAL amounts, EMPLOYER_MATCH/OPENING_BALANCE valued at qty*price when given; snapshot accounts infer flows from share-count changes valued at the d1 (or d0) close; `OBSERVED_SOURCES` = snapshot + attributed (backfill / reconstructed / legacy are estimated).
  - Benchmark returns use only closes inside `[start, end]` and the first/last available in the window (dates may differ from the portfolio window; UI prints them).
  - Return text `RETURN_METHOD` and caveat captions must be shown (snapshot accounts: no historical cash/fees; benchmarks are auto-adjusted closes as a total-return proxy).
  - Empty input returns zeroed series with `return_start_date: None`; the UI keys off `series["dates"]`.
  - Quadratic-ish loops (per-date x accounts); fine for the page, but cap/paginate in the API for long ranges ("All" period).

## Part C: predictions, validation, opportunities

# Inventory C — Validation / Predictions / Opportunity Engine / Validation QA

Legend: SHARED_SCOPES = (shared_market,); LEGACY_REVIEW_SCOPES = shared_market + legacy_unclassified (never private); roles: VALIDATION_ROLES = champion+fallback; REVIEW_ROLES adds legacy_random + challenger. `not_challenger_sql()` = excludes challenger rows. Endpoint names refer to /api/v1 map in APEX_REENGINEERING_PROMPT.md §7.

## Cross-cutting findings (read first)

1. **LEAK (drill-down, cross-owner):** `predictions_view._load_ticker_history(ticker)` (Historical Predictions expander) and `prediction_db.get_score_change_breakdown(ticker)` (Why did it change?) filter ONLY `not_challenger_sql()`. No scope clause. Another owner's `scope='private'` chat forecasts on that ticker therefore surface (recommendation, composite, outcome, rationale from panel_summary). Fix in API: add `scope_clause(SHARED_SCOPES)` OR own-private (`owner_scope='user:<ctx.actor>'`).
2. **LEAK/BUG (Opportunity Engine, global watchlist):** page uses `web.data.watchlist.load_watchlist_tickers()` (UNSCOPED, all owners) and `add_tickers([t])`, which inserts with `owner=LOCAL_OWNER` (not the viewer), cap 70 counted over ALL owners. Effects: "On list"/"Full" badges and the "already_shown" exclusion reveal other users' watchlists; a member's "Watchlist" click writes into the local owner's list, not their own. Must become `GET/POST /watchlist` with ctx.
3. **Opportunity ranking is not per-viewer:** `get_daily_opportunities(top_n=10)` called with `holdings=None` => portfolio-fit (corr, sector concentration, beta) is computed against the system-wide/default book (`portfolio_tools.get_portfolio_holdings`), while page copy says "your actual holdings". Cached with `st.cache_data(ttl=1800)` keyed only on `top_n` => one result for all users. API must pass ctx's holdings (`holdings=` param exists) and key cache by owner.
4. **Same pattern in valuation_detail:** `_cached_watchlist_tickers(owner)` ignores owner for the read (`load_watchlist_tickers()` unscoped) and only uses owner to subtract holdings => all users see everyone's watchlist in the "Watchlist" valuation group. `_cached_holdings_tickers(owner)` calls `holdings_db.get_portfolio_by_owner(owner)` + `get_holdings(portfolio_id=)` directly (owner IS in cache key; correct but bypasses `account_service.list_holdings_for(ctx)` and ignores multi-account/archived semantics).
5. **XSS-relevant unsafe_allow_html with unescaped LLM/DB text** (React port must render these as text/Markdown+DOMPurify, never raw HTML): predictions_cards `reasoning`/`reasoning_text` (LLM), `panel_summary` verdicts + `key_debate` (LLM), `b["rationale"]`/`b["source"]` from get_score_change_breakdown (LLM panel), `restricted_reason` in `title="..."` attribute (user-entered, quote-breakout possible), `_cname()` (SEC registry text) and `ticker_label()` (SEC name) in several cards, valuation_detail `{ticker}` from free-text "Look up any ticker" input (self-XSS), Opportunity Engine `opp["why"]` (built by `opportunity_engine._why` from LLM/panel/DB fields) interpolated into card HTML, `impact["top_sector"]` (DB/yfinance sector text), signal tokens from `signals_json` in `title=` attributes (`_signal_chip_html`). Places that DO escape: validation_grid (`html.escape(quote=True)` everywhere), validation_cards `_tile_html` (`html.escape` on title/lines/sub) — but `_render_scorecard_tiles` tooltip `extra_html` lines and `st_["sub"]` are NOT escaped (only baseline names are pre-escaped in `_tile_state`; values numeric/static so low risk).
6. **Network calls at render time:** yfinance `_fetch_price_chart_data` (drill-down Price Chart, uncached, every rerun/period change); `opportunity_engine page._price_change_since` -> `yfinance_tools.get_close` x2 per ticker (cached 30 min, ttl by (ticker,since_date), market data, not owner-keyed — fine); up to 60 extra tickers fetched when "Since first flagged" filter chosen; `validation_view.load_price_history` -> `get_closes_in_range` thread pool (8 workers) for up to 60 tickers/horizon, module-level `_price_cache` (30 min TTL, shared across ALL users/sessions, market-only keyed (symbol,start,end), unbounded dict, no lock); `validation_legacy._cached_index_closes` (^DJI/^IXIC, cache_data 30 min, market-only); `valuation_detail._cached_compute_valuation` = EDGAR + yfinance + FRED + DB write (`upsert_valuation`) — fires on button click AND automatically on render in "Look up any ticker" when ticker has no stored valuation (default value "AAPL"). API: move all of these to background/cached server jobs with rate limits; never let a GET fan out to yfinance per ticker.
7. **No SQL in web/**: none of the in-scope web files execute SQL or open files directly (Phase 0 clean for this slice). Only file-system touch: `7_Predictions.py` checks `_db_mod.DB_PATH.exists()`; every page does `sys.path.insert`. All SQL lives in `portfolio_agent/services/views/predictions_view.py` / `validation_view.py` (plus tools modules called from pages: validation_engine, prediction_db, opportunity_engine, universe_db, valuation_db, scoring_snapshot_db, watchlist_db, plan_validation, calibration_analysis, engine_settings_db). These tool modules take no ctx — authz is by scope/role clauses only.
8. **Scope/challenger map:** predictions_view loaders = SHARED_SCOPES (+ viewer's own private via `owner=` in `_load_predictions` and `load_ticker_day_rows`) AND `not_challenger_sql()`. validation_view loaders = LEGACY_REVIEW_SCOPES AND `role_clause(roles)` (default champion+fallback). Challenger rows only appear in QA Roles tab (`REVIEW_ROLES`). `_load_system_stats`, `_latest_as_of_date`, `research_version`, `_load_edge_data` (metrics_rolling) are aggregates with NO scope filter (include private rows in counts / MAX(created_at)) — minor info leak of "someone made a private forecast"; scope them in the API.
9. **Units trap:** `predicted_return_low/high` are stored in PERCENT (1.5 = 1.5%); `actual_return`, `excess_return`, `benchmark_return` are DECIMAL (0.015). Predictions-card formatting uses `{lo:+.2f}%` directly (percent); Validation history converts `sp*(1+rlo/100)` and `ar*100`. **Probable bug:** `validation_charts.build_predicted_vs_actual_scatter` computes `pred_mid*100` for x and uses it in the diagonal range, i.e. treats predicted midpoint as decimal => x axis 100x too large (Validation QA > Metric Trends scatter). Do not port as-is; normalise in API response model.
10. **Pagination/size:** `_load_predictions` always SELECTs every prediction row of all dates (incl. reasoning/panel text) then filters date/horizon/conviction in pandas, called twice per page load (selected date + all dates for strip) => O(all history); move filters to SQL, return only needed columns. `get_recent_evaluated_predictions(limit=5000)` powers Validation "Prediction history" (can exceed 200 -> server-side pagination + wrong-only filter). QA `_load_evaluated_predictions_df` (lookback up to 365d, all tickers) and `_load_metric_series` (no limit) can be tens of thousands of rows; scoring-snapshot table (all tickers for latest date) can exceed 200; screener feed (`get_signals`) is 50–200+ rows capped client-side at 20 (page shows top 20 after filters) — API needs `limit/offset` + the three filters server-side.

---

### web/pages/6_🎯_Validation.py — user-facing "is APEX reliable?" page (Predictions tab + Plans & Simulation tab)
- **Access:** Member + admin part (login required; the cap-mode banner/button is rendered for every member, the click is admin-enforced inside `investor_service.update_sim_settings` -> `require_admin`; non-admin sees an error string). Recommend: render banner only if `ctx.is_admin`.
- **Reads:**
  - viewer holdings tickers -> `validation_view._load_portfolio_tickers(ctx)` (-> `account_service.list_holdings_for(ctx)`; swallows all exceptions to `[]`)
  - viewer watchlist tickers (minus holdings) -> `validation_view._load_watchlist_tickers(ctx)` (-> `watchlist_db.load_watchlist_tickers_for(ctx)`)
  - evaluated predictions per group (Portfolio / Watchlist / New Opportunities) -> `validation_view._load_evaluated_predictions_df(90, None, seg, portfolio_tickers, watchlist_tickers, roles=VALIDATION_ROLES)`; lookback hard-coded 90; empty portfolio/watchlist group is skipped (the loader applies NO ticker filter to an empty list — page guards it; the API must too)
  - scorecards per horizon -> `validation_view.build_scorecards(df, use_prices)` -> `validation_scorecard.compute_scorecard`; one edges cohort per horizon (newest), older cohorts counted in `other_edges_n`
  - grid text/tooltips -> `validation_scorecard.plain_tooltip`, constants LEVEL_*, ESTABLISHED_DATES
  - prediction history table (collapsed) -> `validation_engine.get_recent_evaluated_predictions(limit=5000, lookback_days=90, roles=VALIDATION_ROLES)` (LEGACY_REVIEW_SCOPES; market-wide, filtered in Python to viewer tickers or trigger_type==trending_opportunity)
  - banner -> `engine_settings_db.get_sim_settings()`, `plan_validation.sim_cap_recommendation()` (global, no ctx)
  - plans tab -> see plan_validation_view
  - header constants -> `prediction_db.CURRENT_SYSTEM_VERSION`, `ROLE_LABELS`
- **Writes:** "Switch to cap mode" (in banner) -> `investor_service.update_sim_settings(ctx, {"sim_guardrail_mode":"cap"}, reason=...)`; admin-only, one txn with audit event (`_audit(... "update_sim_settings")`). No other writes.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** 1 `unsafe_allow_html` (grid_html, fully `html.escape`d; values are numeric display strings and static verdict labels -> not XSS-relevant). No subprocess/uploads.
- **Caching:** `@st.cache_data(ttl=600) _cached_scorecards(df, use_prices)` — key is the df content hash (derived from the viewer's own tickers), so no cross-user bleed, but there is no explicit owner in the key. `validation_view._price_cache` module-level dict shared across users (market prices only). session_state: `val_section` ("Predictions" | "Plans & Simulation"), `pred_tab_wrong` toggle.
- **Proposed API endpoint(s):** `GET /validation/scorecard?lookback=90` returning `{groups:{Portfolio|Watchlist|Opportunities:{tickers,prices_used,cards:{horizon:Scorecard(items[4], evidence{n_dates,level}, by_recommendation[], trend[], other_edges_n)}}}, system_version}`; `GET /validation/scorecard/history?group=&wrong_only=&limit=&offset=` (paginated; replaces 5000-row pull); `GET /validation/plans` (Plans & Simulation report, see below). Cap banner: include `sim_cap_recommendation` only when ctx is admin; the switch is `PUT /admin/...` settings (admin-gated; map to `GET/PUT /admin/notifications`-style admin settings endpoint — adjust §7: add `PUT /admin/sim-settings`).
- **Findings:**
  - Scope: portfolio/watchlist = viewer-owned tickers filtered over SHARED+legacy rows (no private rows, challenger/legacy-random excluded via roles). Opportunities = `trigger_type='trending_opportunity'`, identical for all viewers. A held ticker that is also a trending_opportunity is counted in BOTH groups, and in history `Group` shows "Portfolio + Opportunities"; page copy claims opportunities are tickers "nobody holds or watches" — not enforced in code.
  - `_load_portfolio_tickers` swallows exceptions -> an error silently looks like "no holdings" (group dropped).
  - `_load_watchlist_tickers` returns `list(set - set)` (unsorted).
  - Price baselines auto only when `<= 60` tickers (`_PRICE_AUTO_MAX_TICKERS`), else skipped and caption says so — API must carry `prices_used` flag.
  - Group order, horizon labels (5-Day/21-Day/63-Day/250-Day), check-row titles ("Do BUY picks win?", "Is the direction right?", "Are the chances good?", "Does it land in range?") and the evidence label mapping (`too early to judge` / `still early` / `established`; ESTABLISHED_DATES threshold) must be kept. Chart horizon = the horizon with most evidence (sum n_dates over groups, tie -> smaller horizon).
  - Colour semantics (validation_grid.VERDICT_COLORS): WORKING #059669, UNPROVEN #D97706, NOT_WORKING #DC2626, TOO_EARLY #64748B, INFO_ONLY #2563EB. Cell tooltip = plain_tooltip + "\n" + verdict_tooltip.
  - History table formatting to keep: dates, `Pred Range %` (percent units, signed), price window `sp*(1+rlo/100)`, `Actual %` = ar*100 signed, Distribution `▼▼n% ▼n% →n% ▲n% ▲▲n%` (int()-truncated), Outcome title-cased with underscores removed, Source = ROLE_LABELS, "Wrong calls only" = outcome startswith "wrong", sorted by date desc.
  - Network: price fetch via `load_price_history` at render (up to 60 tickers x horizons, 8 threads) inside `st.cache_data` miss.

### web/pages/7_🔮_Predictions.py — per-viewer prediction cards, action items, drill-down, valuation screen
- **Access:** Member (login required; no admin parts).
- **Reads:**
  - default date -> `predictions_view._latest_as_of_date()` (unscoped MAX(as_of_date))
  - day's predictions for viewer -> `predictions_view._load_predictions(selected_date, horizon_days, min_conviction, owner=ctx.actor)` (SHARED + viewer's own private, deduped separately; challenger excluded)
  - all-date shared rows for system strip -> `_load_predictions(selected_date=None)` (no owner; full-table read)
  - strip stats -> `predictions_view._load_system_stats(selected_date)` (unscoped aggregates, challenger excluded)
  - low-edge filter -> `predictions_view._load_edge_data(horizon, risk_segment)` per row (N+1 queries on metrics_rolling, aggregate/no owner)
  - viewer tickers -> `account_service.list_holdings_for(ctx)` + `watchlist_db.load_watchlist_tickers_for(ctx)`
  - per-row overlay (held, weight_pct, restricted+reason, blackout, needs_pre_clearance) -> `predictions_view._personal_overlay(ctx, tickers)` (-> `list_holdings_for`, `restricted_list_db.list_restricted_for(ctx)`, `blackout_windows_db.list_active_blackout_windows()` (GLOBAL windows), `user_profile_db.get_user_profile_for(ctx)`)
  - drill-down -> `predictions_cards.render_drill_down(ticker, date, owner=ctx.actor)`
  - valuation screen -> `valuation_detail.render_valuation_screen(ctx.actor)`
- **Writes:** none on this file. (Embedded: `trade_plan_view.render_row_plans` -> `render_owner_plan_form(ctx, ...)` renders an owner trade-plan write form inside cards; out of scope but note it lives under every card; valuation "Compute/Recompute" writes shared `valuation` table — see valuation_detail.)
- **Direct SQL / file I/O:** none in the page; `_db_mod.DB_PATH.exists()` file check (page-level) and `sys.path.insert`.
- **Subprocess / uploads / unsafe_allow_html:** none directly (cards do — see components).
- **Caching:** none on page; `st.rerun()` on Refresh. session_state: `drill_ticker`, `drill_date` (set by "View Details" buttons here and on Opportunity Engine; cleared by Close). Widget state: date, horizon, trigger, min conviction, hide-low-edge.
- **Proposed API endpoint(s):** `GET /predictions?date=&horizon=&trigger=scheduled|event&min_conviction=&hide_low_edge=` returning `{as_of, system_strip, rows[], overlay}` (rows already split: `mine` = holdings+watchlist+own-private, `opportunities` for the Opportunity page; owner from ctx, `is_own_private` flag); `GET /predictions/{ticker}?date=` for drill-down (rows per horizon, reasoning, panel, plans, history, score-change, edge). Edge accuracy + system stats can be folded into the list response (avoid N+1).
- **Findings:**
  - Date filter: `df[as_of_date == iso]`; `horizon` options All/5/21/63 (no 250 option); trigger filter is `startswith("scheduled")`/`startswith("event")` on trigger_type; `trending_opportunity` rows removed from this page and shown on Opportunity Engine.
  - "Portfolio" = held + watchlist tickers (case-folded) OR `is_own_private`; own private forecasts are kept regardless of holding.
  - `_load_predictions` dedupes latest per (ticker, horizon) separately for shared vs own private (so private never displaces shared). `max_value` of date picker = max(latest, today).
  - Hide-low-edge: hide if metrics_rolling directional_accuracy < 0.52 with n>=10 (keeps rows with no data).
  - Row counts: unbounded history is pulled (see cross-cutting #10); daily result is tickers x 3 horizons (can exceed 200 for broad watchlists -> paginate/group server-side by recommendation).
  - Recommendation colours/labels from `web.styles.REC_STYLES` and `PRED_COLORS` (React must replicate palette: SUCCESS/WARNING/DANGER/NEUTRAL/PRIMARY/PURPLE).
  - No network at page level; drill-down fetches yfinance (below).

### web/pages/9_🎯_Opportunity_Engine.py — ranked BUY/WATCH picks, pre-ranking candidates, raw quant-screener feed, watchlist promote
- **Access:** Member.
- **Reads:**
  - top-10 ranked opportunities -> `opportunity_engine.get_daily_opportunities(top_n=10)` (NO holdings arg -> default/system book; SHARED_SCOPES trending_opportunity rows; see cross-cutting #3)
  - per-ticker 30-day history -> `opportunity_engine.get_opportunity_history(ticker, window_days=30)` (SHARED_SCOPES; N+1 per ticker)
  - since-first-flagged price change -> `yfinance_tools.get_close(ticker, date)` twice per ticker (network)
  - watchlist -> `web.data.watchlist.load_watchlist_tickers()` (UNSCOPED, all owners — leak #2)
  - drill-down -> `render_drill_down(ticker, date, owner=ctx.actor)`
  - pre-ranking candidates -> `opportunity_engine.latest_trending_opportunity_date()` then `predictions_view._load_predictions(selected_date=<that date>)` (shared only, no owner), filtered to trigger_type=='trending_opportunity'; capped at top 20 tickers by max conviction
  - screener feed -> `universe_db.has_any_universe_data()`, `get_latest_signal_date()`, `get_signals(date, min_score=2)`, `get_conviction_data(date, lookback_days=30, min_score=2)`, `rank_by_conviction(signals, conviction, exclude=already_shown)`; constants `PERSISTENCE_STEP/MAX_DAYS`, `OUTCOME_SCALE/CAP` shown in tooltip
- **Writes:** "Watchlist" promote button (two places: ranked cards, screener rows) -> `watchlist_db.add_tickers([ticker])` — GLOBAL write with `owner=LOCAL_OWNER`, cap 70 over all owners, no ctx, no audit (see #2).
- **Direct SQL / file I/O:** none in page (all in tools).
- **Subprocess / uploads / unsafe_allow_html:** 6 `unsafe_allow_html` sites (2 sidebar/intro static paragraphs; ranked-card via `card(...)` (helper uses unsafe_allow_html); tooltip paragraph with `_PERSISTENCE_*` numeric; screener row card; static filter note). XSS-relevant interpolations (unescaped): `opp["why"]`, `ticker_label(ticker)` (SEC name), `impact["top_sector"]`, `hist` dates, `badge_html(tier)` / `tier_title` / `title="{tip}"` / `signal_text` tokens from `signals_json` (DB), `first_cs/current_cs` numeric. Treat `why`, sector, tier and signal tokens as untrusted text.
- **Caching:** `_cached_opportunities(top_n)` ttl 1800 (key top_n only -> shared across all users; should be per-owner once holdings-aware), `_cached_history(ticker)` ttl 1800 (market/shared, fine), `_price_change_since(ticker, since_date)` ttl 1800 (market, fine). Not owner-keyed anywhere. session_state: `drill_ticker`, `drill_date`; widget keys `opp_tier_filter`, `opp_min_persistence`, `opp_momentum_filter`, `oe_details_*`, `oe_promote_*`, `promote_*`.
- **Proposed API endpoint(s):** `GET /opportunities` (ranked top-N, holdings-aware via ctx, with `history{times_identified, first_identified_date, score_change, since_pct}` precomputed server-side + `on_watchlist` flag per ctx); `GET /opportunities/candidates` (pre-ranking trending set, top 20 by conviction, with total count); `GET /screener?tier=all|extended|broad&min_days=1..10&momentum=all|fresh|running&limit=20&offset=0` (screener feed — the concrete named endpoint requested; returns `{signal_date, total_matching, items[{ticker,tier,score,signals[],days_flagged,avg_fwd_return,n_outcomes,first_flag_date,since_pct,conviction}]}` plus the `conviction_formula` constants); promote = existing `POST /watchlist` (ctx-owned, cap per owner). §7 lists `GET /opportunities, GET /screener` — confirm; add `/opportunities/candidates` or fold in as `?view=`.
- **Findings:**
  - Challenger exclusion via `not_challenger_sql` in opportunity_engine/predictions_view; scope SHARED only (private chat forecasts never ranked).
  - Screener exclusion logic: removes tickers already in ranked top-10 and anyone's watchlist (leak #2); momentum filter fetches prices for up to 60 candidates (`_MOMENTUM_POOL_CAP`), "Fresh" = |since|<5% or unknown, "Running" = >=5%; display cap 20; note text when pool truncated.
  - Watchlist cap 70 gates both promote buttons (`Full`), "On list" when already present.
  - Colour/format semantics: call BUY=SUCCESS on #F0FDF4, WATCH=WARNING on #FFFBEB; since-% and score-change green if >=0 else WARNING; screener score colour >=4 SUCCESS, >=2 WARNING else NEUTRAL; `score_color(score/10)` for rank score; format `+{x:.2f}%`, `corr {c:.2f}`, `{sector} {before:.2f}%→{after:.2f}%`, `β {b:.2f}`; `#rank`, `Nx in 30d`; tier tooltips (extended = S&P 1500 standard thresholds; broad = stricter) and signal definition table (vol_spike +2 @>=2.5x/3.0x; momentum +1 @>=1.08/1.15; gap +2 @>=3%/5%; near_52w_high +1 @>=98%/99%) — keep verbatim in React tooltips.
  - Copy claims ("scored against your actual holdings", "Today's best new opportunities for your portfolio") are false until #3 is fixed.

### web/pages/11_🔬_Validation_QA.py — operator diagnostics (14 tabs)
- **Access:** Admin (page-level `current_user().is_admin` check -> `st.error("Admin only.")`; the underlying tool functions have NO admin check, so API must add `require_admin` dependency per §7 `GET /admin/validation-qa/{view}`).
- **Reads (by tab; sidebar filters lookback 30/90/365, model group, segment All/Portfolio/Watchlist/New Opportunities, roles champion+fallback or +legacy, horizon, price-baseline toggle):**
  - sidebar model list -> `validation_view._get_model_names(roles=VALIDATION_ROLES_WITH_LEGACY)`
  - ctx tickers -> `_load_portfolio_tickers(ctx)`, `_load_watchlist_tickers(ctx)` (admin's own tickers drive the Portfolio/Watchlist segments)
  - shared df -> `_load_evaluated_predictions_df(lookback, model_filter, seg, pt, wt, roles)`; reports -> `build_horizon_reports(df, use_prices)` (cached)
  - T1 Metric Trends -> `_load_metric_series(seg, pt, wt, roles)`, `_load_rolling_metrics_series(seg)` (metrics_rolling, latest edges only), `validation_engine.get_volume_by_horizon(lookback, roles)`
  - T2 Confidence Calibration -> `validation_engine.get_calibration_data(lookback, model_names, roles)`, `get_recent_evaluated_predictions(limit=1000, lookback, roles)` (Brier/log-loss histograms)
  - T3 Post-mortems -> `validation_engine.get_active_failure_patterns(limit=10)`, `prediction_db.get_validation_reports(limit=5)` (LLM text `llm_summary`, patterns, suggestions)
  - T4 Versions -> `validation_engine.get_system_version_comparison(lookback, model_names, roles)`
  - T5 Baselines -> `validation_cards.render_baselines_body(report)`; for horizon 63/250 `render_long_horizon_block(report, validation_view.build_provisional_reports((h,))[h])` (-> `prediction_db.get_provisional_marks`)
  - T6 Ranking detail, T8 Models, T9 FLAT -> `render_ranking_tables / render_model_split / render_flat_diagnostic(report)`
  - T7 Calibration -> `validation_legacy.render_calibration_headline` (-> `get_calibration_data`), table from reports `probability` block
  - T10 Legacy tiles -> `validation_view._compute_filtered_metrics(model_filter, lookback, seg, pt, wt, roles)`, `render_legacy_tiles`, `render_outcome_breakdown`
  - T11 Equity curve -> `render_equity_curve(df)` (see validation_legacy)
  - T12 Scoring snapshots -> `scoring_snapshot_db.get_latest_snapshot_date/get_snapshots_for_date`, `calibration_analysis.compute_calibration_report(h)`
  - T13 Roles -> `_load_evaluated_predictions_df(..., roles=REVIEW_ROLES)` (includes challenger) -> `validation_roles.role_breakdown`, `champion_vs_challenger`
  - T14 Instrument types -> `validation_engine.get_instrument_type_breakdown(lookback, model_filter, roles)`, `validation_roles.instrument_type_breakdown(df)`
- **Writes:** none.
- **Direct SQL / file I/O:** none in page.
- **Subprocess / uploads / unsafe_allow_html:** 3 sites, all static strings with only icon helper interpolation (sidebar headings x4 static, Brier legend block with `icon_html('calculate')`) -> not XSS-relevant. Post-mortem LLM text (`llm_summary`, patterns, suggestions, candidate guardrail descriptions) is rendered via `st.write` (markdown, no raw HTML) — React must use Markdown + DOMPurify.
- **Caching:** `@st.cache_data(ttl=600) _cached_reports(df, use_prices)` (df-hash key; no owner key but df is admin-scoped). Module `_price_cache` shared. Sidebar widget keys `valqa_*` (`valqa_model_radio`, `valqa_segment`, `valqa_roles`, `valqa_detail_horizon`, `valqa_price_baselines`, `valqa_trend_horizon`, `valqa_trend_roll`, `valqa_trend_show_points`, `valqa_trend_show_aggregate`, `valqa_calib_horizon`).
- **Proposed API endpoint(s):** `GET /admin/validation-qa/{view}` with `view` in a fixed enum and common query params `lookback, models, segment, roles, horizon, use_prices`. Concrete named views: `metric-trends` (series + rolling + volume), `calibration` (reliability, bucket_table, conviction, histograms, headline), `post-mortems` (active_patterns + reports), `versions`, `baselines` (horizon report + provisional), `ranking`, `probability-skill`, `models`, `flat-diagnostic`, `legacy-tiles` (metrics by horizon + outcome breakdown + returns-by-rec + SELL stats), `equity-curve`, `scoring-snapshots` (table + score-vs-returns by horizon 30/60/90/250), `roles` (breakdown + champion-vs-challenger), `instrument-types`. Each paginated where tabular (snapshots, metric points).
- **Findings:**
  - Scope: all prediction reads use LEGACY_REVIEW_SCOPES + role_clause; only the Roles tab shows challenger (REVIEW_ROLES) — admin-only gate must wrap the whole group, not just that tab. `get_validation_reports`, `get_active_failure_patterns`, scoring snapshots, `metrics_rolling` are global (not owner data).
  - Segment "Portfolio/Watchlist" = admin's own tickers; "My Tickers" branch exists in loaders but the page never offers it.
  - `_load_rolling_metrics_series` aggregate overlay ignores model filter and role selector (page says so in captions; keep these notes).
  - `render_equity_curve` -> `_add_portfolio_benchmark` reads `holdings_db.get_price_history()` UNSCOPED (all owners/accounts summed; docstring admits no owner column) — "My portfolio" line is the combined book. Admin-only, but wrong for the API; use owner/account-scoped performance series.
  - Probable unit bug in predicted-vs-actual scatter (percent vs decimal), see cross-cutting #9.
  - Tier colours/semantics to keep: Brier legend (<0.15 Exceptional #065F46/#D1FAE5, 0.15–0.18 Genuine skill, 0.18–0.20 Mild edge, 0.20–0.25 Barely beats coin flip, >0.25 Actively bad); chart reference lines (Brier 0.18/0.20/0.25, log-loss ln2 & 0.5, directional 60% target); horizon colours 5d #2563EB, 21d #7C3AED, 63d #059669, 250d #B45309; outcome colours strong_correct #059669, directionally_correct #22C55E, flat_correct #94A3B8 (#3B82F6 in scatter), wrong_minor #F59E0B, wrong_significant #EF4444, data_missing #94A3B8; sample warnings: <30 "unreliable", 30–100 rough, 100–300 meaningful/sparse bins, 300+ interpretable.
  - Row counts: metric series, evaluated df, snapshot table, history lists can all exceed 200; `build_horizon_reports` price fetch for <=60 tickers (toggle otherwise) -> must be a cached/background job server-side.

### web/components/predictions_cards.py — prediction cards, action items, system strip, drill-down panel
- **Access:** Member (used by pages 7 and 9).
- **Reads:**
  - strip -> `predictions_view._load_system_stats(date)` (unscoped aggregates)
  - per-card edge indicator -> `predictions_view._load_edge_data(h, risk_segment)` (N+1; metrics_rolling)
  - company names -> `predictions_view._cname(ticker)` (curated dict incl. the owner's personal portfolio list, else `company_names.get_company_name`)
  - plans block per row -> `trade_plan_view.render_row_plans(rows)` (-> `trade_plan_db.get_plans`, `plan_sim_db.get_sims/get_flagged_ids/get_raw_convictions`; shared rows only, own-private rows skipped; also renders the viewer's owner plan + form via `current_context("web:plans")`)
  - drill-down rows -> `predictions_view.load_ticker_day_rows(ticker, date, owner)` (SHARED + own private; `SELECT *`)
  - valuation tab -> `valuation_detail.render_valuation_tab`
  - agent panel valuation badge -> `valuation_db.get_stored_valuation(ticker)`
  - Why did it change -> `prediction_db.get_score_change_breakdown(ticker)` (UNSCOPED: leak #1)
  - Historical Predictions -> `predictions_view._load_ticker_history(ticker)` (UNSCOPED: leak #1)
  - Price chart -> `predictions_charts._plot_price_chart` -> `predictions_view._fetch_price_chart_data` (yfinance, uncached)
  - Edge & validation block -> `_load_edge_data`
- **Writes:** none directly. "View Details"/"Close"/"Clear selection" buttons only mutate `st.session_state` (`drill_ticker`, `drill_date`). Embedded plan form (trade_plan_view) writes owner plans.
- **Direct SQL / file I/O:** none (an unused import of `SHARED_SCOPES, not_challenger_sql, scope_clause` inside `render_drill_down` suggests an earlier direct query was moved to `load_ticker_day_rows`).
- **Subprocess / uploads / unsafe_allow_html:** ~30 `unsafe_allow_html` sites. XSS-relevant (unescaped untrusted text): `reasoning`/`reasoning_text` (LLM, rendered in a div), panel `*_verdict` strings and `key_debate` (LLM), `b["rationale"]`/`b["source"]` (LLM panel), `restricted_reason` inside `title="..."` (user-entered; attribute breakout), `_name`/`_cname()` and `drill_ticker`/`ticker` (session state; ticker comes from DB/button, company name from SEC registry), `pred`/`rec_label` (DB/LLM enums; unknown values pass through `rec_label` fallback), `status_text`, `last_run`, `version` in the strip (DB values), `change["yesterday"/"today"]["recommendation"]`. Numeric/format-only interpolations are safe. Everything else is static/colour constants.
- **Caching:** none (no st.cache_data); every rerun re-queries (edge lookups per card, yfinance per period change). Widget keys: `price_chart_period_{ticker}`, `close_drill`, `clear_drill`, `card_{rec}_{ticker}_{i}`, `action_sb_/action_ss_...`.
- **Proposed API endpoint(s):** `GET /predictions` (cards: rows + overlay + edge + plan summary) and `GET /predictions/{ticker}` (drill-down: per-horizon shared rows, own-private flag list, reasoning (Markdown), inputs, panel verdicts + key_debate, prob buckets, score change, history, edge, valuation label); price chart -> `GET /instruments/{ticker}/price-history?period=1mo|3mo|6mo|1y` (not in §7 — add; server-side cached, yfinance never at request time per member); plan form/blocks -> existing plans endpoints (not in §7 either: trade plans / owner plans need a map entry).
- **Findings:**
  - Drill-down de-dup: latest row per horizon from SHARED rows only; own-private horizons are only mentioned in a caption ("You also have your own chat forecast on X for 5d, 21d — not shown here"). Fallback to all rows when no shared row exists for ticker/date.
  - Action items rule: recommendation in {STRONG_BUY, STRONG_SELL} AND conviction_score >= 7; grouped STRONG BUY (SUCCESS) then STRONG SELL (DANGER), 3-column grid.
  - Accordion order STRONG_BUY, BUY, HOLD, SELL, STRONG_SELL; auto-open STRONG_BUY, BUY, STRONG_SELL; multi-horizon card per ticker when >1 row else single-horizon card.
  - Formats to keep: conviction meter 10-char `█`/`░` of round(conv); score arrows (>=8 ▲▲, >=7 ▲, <=4 ▼); `_score_color` >=7 SUCCESS, >=5 WARNING else DANGER; pred icons BULLISH ▲ / BEARISH ▼ else ◐; direction icons UP ▲/DOWN ▼/else ◐; return ranges `{lo:+.2f}% to {hi:+.2f}%` in percent units; price target `${cp:.2f} → PT ${pt:.2f} ({upside:+.2f}%)` with cp = start_price or pt_current_price; edge indicator: no edge if acc<0.52 (WARNING), "insufficient data (n=)" if n<10, else SUCCESS "{h}d segment {acc:.2f}% (n=)"; pattern text ("Consistent bullish across horizons" etc.); personal badges (your chat forecast purple, held + weight, restricted red with reason tooltip, blackout, needs pre-clearance amber); valuation badge map UNDERVALUED SUCCESS / FAIRLY_VALUED WARNING / OVERVALUED DANGER; agent panel regex `(\d+(\.\d+)?)/10` to split score from verdict text; panel keys chen/malhotra/webb/varga/park = FUNDAMENTALS/VALUATION/RESEARCH/MACRO/NEWS.
  - Hard-coded link to "/Validation" in the Edge expander.
  - `_cname` has a hard-coded personal portfolio/watchlist name dict in view code (leaks the owner's holdings list into source; replace by instrument registry lookup).
  - Network: drill-down Price Chart (yfinance) on every render of the expander.

### web/components/predictions_charts.py — plotly builders + probability strip for predictions
- **Access:** Member.
- **Reads:** `predictions_view._fetch_price_chart_data(ticker, period)` (yfinance `Ticker.history`, 1d interval, auto_adjust; computes SMA20/50/200 and RSI14 with simple rolling mean, not Wilder) — only read.
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** returns HTML strings (`_prob_strip_html`) that callers pass to `unsafe_allow_html`; interpolations are numeric + `icon_html` + static labels -> not XSS-relevant. No st calls inside.
- **Caching:** none (fetch uncached).
- **Proposed API endpoint(s):** probability buckets are part of `GET /predictions` rows (`p_strong_down..p_strong_up`); OHLCV+indicators -> `GET /instruments/{ticker}/price-history?period=` (new; server-computed SMA/RSI or let React compute).
- **Findings:** bucket palette/labels to keep: p_strong_down #EF4444 "Significant Drop < −5%", p_moderate_down #F97316 "Mild Decline −5% to −1%", p_flat #94A3B8 "Flat / Sideways −1% to +1%", p_moderate_up #22C55E "Moderate Gain +1% to +5%", p_strong_up #059669 "Strong Rally > +5%". NOTE the bucket edges in labels are fixed text but the evaluator uses per-horizon, per-edges-version bucket edges (`bucket_edges`; QA shows FLAT ±x%) — labels are only correct for the original edges. Probabilities are percentages (0–100) and the strip renormalises by the sum (or 100 if all zero). Score radar axes: Fundamentals, Valuation, Research, Macro, News Sentiment on 0–10. Price chart: 3 rows (price+SMAs 55%, volume coloured by close>=open 15%, RSI 30% with 70/30 lines), `hovermode="x unified"`. Periods 1mo/3mo/6mo/1y, default 6mo; returns None on any yfinance failure (UI shows "No price history").

### web/components/validation_cards.py — scorecard tiles and QA tables (baselines, ranking, models, FLAT, long-horizon)
- **Access:** Admin (only imported by Validation QA via `render_baselines_body`, `render_long_horizon_block`, `render_ranking_tables`, `render_model_split`, `render_flat_diagnostic` and `validation_legacy` -> `_render_scorecard_tiles`; `render_ranking_section`/`render_baselines_section` are unused expander wrappers).
- **Reads:** none (pure rendering of precomputed `report` dicts from `validation_metrics.horizon_report` and provisional report).
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** 3 `unsafe_allow_html` renders (`_render_scorecard_tiles` one big HTML per horizon incl. `_TILE_CSS`; `_headline_tiles_html` returned string). Escaping: `_tile_html` escapes title/lines/sub; `_tile_state` pre-escapes baseline names; but `_render_scorecard_tiles` builds the secondary tiles' tooltip and `sub` unescaped (cfg labels static, `extra` lines contain pre-escaped names and numeric values; `edges_txt` numeric) — effectively safe, not user/LLM controlled. `cfg["defn"]`, `cfg["ref_label"]` static.
- **Caching:** none.
- **Proposed API endpoint(s):** data belongs in `GET /admin/validation-qa/{baselines|ranking|models|flat-diagnostic|legacy-tiles}` (return the horizon-report JSON; React renders tiles/tables). Tier logic (below) can be done client-side or returned as `tier`/`color` per tile.
- **Findings:** logic/colour semantics the port must keep — accuracy tiles: gap vs best naive baseline (on the same common rows; APEX accuracy on common rows for directional) > +2 pts green #059669, within ±2 pts amber #EAB308, < −2 pts red #EF4444; Brier/log-loss tiles use skill = 1 − score/baseline: >=+10% #059669, >=+2% #22C55E, >=−2% #EAB308, else #EF4444; interval tiles (`interval_tier`): CI entirely above null (0.5 for AUC, 0 for rank IC/excess) green "Above chance", entirely below red "Below chance", else amber "Not distinguishable"; AUC tile requires pooled AND within-date intervals to agree else amber; low_dates warning when too few distinct dates; fixed-tier metrics: in-range %, mean excess (thresholds in `_METRIC_CFG`). Formats: accuracy `{v*100:.2f}%`, excess `{v*100:+.2f}%`, Brier/log-loss `.3f`, rank IC `+.3f`, "95% CI x to y". Tooltip is CSS hover (`.sc-tip`); React must use accessible tooltips. Effective sample line "raw N / streak N / non-overlapping N" with Wilson CI, warning if non-overlapping < 30. Long-horizon block: final (matured) beat-the-benchmark accuracy and a separately-labelled provisional (not matured) standing, never combined; "too early" flags. `render_ranking_tables` iterates `rk["auc"]`, `rk["rank_ic"]`, `rk["label_excess"]` (KeyError if the report lacks them but guarded by `n_rows`).

### web/components/validation_charts.py — plotly figure builders, tier/metric config (1,104 lines, fully read)
- **Access:** Member (user Validation page imports `build_excess_by_group_chart`, `build_rank_trend_compare_chart`) + Admin (everything else via QA/legacy).
- **Reads:** none (pure; takes dataframes/lists).
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none (`_TILE_CSS` is a constant consumed by validation_cards).
- **Caching:** none.
- **Proposed API endpoint(s):** none of its own; series come from `GET /validation/scorecard` (Scorecard.by_recommendation, trend) and `GET /admin/validation-qa/*`. React replaces Plotly with chart lib; keep chart specs below.
- **Findings:**
  - Member-facing charts: (1) "Average return vs SPY, by rating" grouped bars per group (Portfolio #2563EB, Watchlist #7C3AED, Opportunities #F59E0B), categories ordered STRONG_BUY, BUY, HOLD, SELL, STRONG_SELL (+unknown sorted), label `{mean_excess*100:+.2f}% (n=N)` with " ⚠" when n<30; (2) "Does a higher APEX score go with beating SPY?" rolling 5-day mean of daily rank score (−1..+1) per group with faint daily dots, y-range [−1,1], reference "no relationship" at 0; requires >=10 stocks scored the same day (page text).
  - QA charts: Brier trend (lines at 0.18/0.20/0.25), log-loss trend (ln2, 0.5), directional accuracy (60% target, optional baselines), predicted-vs-actual scatter (marker size = clamp(conviction*1.5, 6, 18); unit bug, cross-cutting #9), accuracy heatmap (zmin .4 zmax .7, N>=5 shown) — builder present but unused by the in-scope pages, reliability diagram (bubble size clamp(n/3, 8, 24)), conviction calibration (diagonal from (0,.5) to (10,1)), histograms (20 bins), drift (unused), volume stacked by horizon, outcome breakdown (text `{c} ({pct}%, {streaks} streaks)`), returns by recommendation (text `{avg:+.2f}% (n=, streaks=)` + " ⚠ thin sample" if streak count <30), signal equity curve (strategy vs SPY dashed #94A3B8 vs Dow #D97706 dot vs Nasdaq #7C3AED dot vs "My portfolio" #059669 solid, y = (cum−1)*100, x = call number), score-vs-returns grouped bars (bottom 20% red / top 20% green), horizon reliability bars coloured by accuracy-vs-baseline tier with baseline marker.
  - `build_excess_by_recommendation_chart` and `build_rank_trend_chart` (single-group variants) are unused by in-scope pages (legacy).
  - `build_outcome_breakdown_chart` indexes `OUTCOME_LABELS[b["outcome"]]` (KeyError for unknown outcome keys such as `data_missing`; `_outcome_breakdown` only emits OUTCOME_ORDER so OK).

### web/components/validation_grid.py — shared "checks x horizons" HTML table
- **Access:** Member (user Validation page: Predictions tab and Plans & Simulation tab).
- **Reads:** none.
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** returns HTML consumed with `unsafe_allow_html`; ALL text passed through `html.escape(..., quote=True)` (labels, tooltips, display, verdict); only colour from a fixed verdict map is interpolated unescaped (static) -> not XSS-relevant.
- **Caching:** none.
- **Proposed API endpoint(s):** none; React renders a table from `Scorecard.items[]` (`display`, `verdict`, tooltip text) returned by `GET /validation/scorecard` (and `GET /validation/plans` items). Server should ship the tooltip strings (`plain_tooltip` + `verdict_tooltip`) so wording stays single-sourced.
- **Findings:** verdict colours listed above; cell = large display value + pill (`{color}22` bg, `{color}66` border); row header has "ⓘ" and tooltip; column header tooltip. `ScoreItem` contract: `key,title,plain_question,value,display,ci_low,ci_high,baseline,baseline_label,n,n_dates,verdict,one_line_reason,help_text`.

### web/components/validation_legacy.py — admin blocks moved off the user page (calibration headline, outcomes, tiles, equity curve, scoring snapshots)
- **Access:** Admin (only imported by Validation QA).
- **Reads:**
  - calibration headline -> `validation_engine.get_calibration_data(lookback, model_names, roles)` -> `validation_view._calibration_headline` (bucket nearest ~70% with n>=20, else largest)
  - outcome breakdown / returns by rec / SELL stats -> pure helpers on the passed df (`_outcome_breakdown`, `_returns_by_recommendation`, `_sell_call_outcomes`, `_add_streak_ids`)
  - equity curve -> `validation_view._signal_equity_curve`, `equity_curve_date_span`, `_add_index_benchmarks(curve, _cached_index_closes(start,end))` (yfinance ^DJI/^IXIC), `_add_portfolio_benchmark` (-> `holdings_db.get_price_history()` UNSCOPED + `performance_view.build_trend_series`)
  - scoring snapshots -> `scoring_snapshot_db.get_latest_snapshot_date()`, `get_snapshots_for_date(date)` (unscoped, every ticker), `calibration_analysis.compute_calibration_report(h)` (`get_snapshots_for_calibration`, unscoped)
- **Writes:** none.
- **Direct SQL / file I/O:** none (SQL is in the tools modules).
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** `@st.cache_data(ttl=1800) _cached_index_closes(start, end)` (market data only; no owner needed). Widget key `valqa_calib_horizon`; section_tile keys `valqa_legacy_tiles/raw/horizon`, `valqa_snap_table/returns`.
- **Proposed API endpoint(s):** `GET /admin/validation-qa/legacy-tiles`, `/equity-curve`, `/scoring-snapshots?horizon=30|60|90|250&limit=&offset=` (snapshot table paginated), `/calibration` (headline).
- **Findings:**
  - Equity curve is a compounded call-return index (each BUY/STRONG_BUY call = one step in evaluation-date order; benchmark_return = actual − excess); copy that says it is NOT a portfolio must be kept. Index lines use the same per-call windows (nearest close on/after, up to 7 days lookahead). "My portfolio" line = combined all-owner price history re-based to start (carry-forward) — scope bug, see QA findings.
  - Raw Values table formats: pct `{x*100:.2f}%`, excess signed, Brier/log-loss `.3f`, "n ⚠" when <30 evaluated.
  - Scoring snapshot formulas in help text: Final = 30% APEX + 20% Valuation + 30% Opportunity + 20% Portfolio Fit (0–100); Opportunity and Portfolio Fit computed against system-wide book (not per owner).
  - Score-vs-returns requires `min_sample` matured snapshots per score else "insufficient_data".

### web/components/valuation_detail.py — DCF valuation tab, grouped screen and "look up any ticker"
- **Access:** Member (valuation screen on Predictions page, valuation tab in drill-down). Compute actions are available to every member and write a shared table.
- **Reads:**
  - stored valuation -> `valuation_db.get_stored_valuation(ticker)` (shared, market-level; no owner)
  - batch -> `valuation_db.get_valuations_for_tickers(list)`
  - holdings tickers -> `holdings_db.get_portfolio_by_owner(owner)` + `get_holdings(portfolio_id=)` (owner passed in; bypasses account_service)
  - watchlist -> `watchlist_db.load_watchlist_tickers()` UNSCOPED (leak #4)
  - opportunity tickers -> `opportunity_engine.get_daily_opportunities(top_n=10)` (system-book ranking, shared cache)
  - on-demand compute -> `edgar_check._load_cik_map`, `edgar.get_fundamentals_bundle`, `yfinance_tools.get_valuation_multiples` (ticker, peers x5, SPY), `fred_client.get_latest_value("DGS10")`, `universe_db.get_peers`, `valuation_engine.run_dcf_scenarios / sensitivity_grid / relative_valuation`
- **Writes:** `valuation_db.upsert_valuation(ticker, scenarios, relative_valuation, sensitivity_grid)` from `_cached_compute_valuation` — shared `valuation` table, any member, no audit, no rate limit, no ctx. Triggered by "Compute/Recompute now" buttons AND implicitly by the lookup expander (stored==None -> compute on render).
- **Direct SQL / file I/O:** none in file (EDGAR/yfinance/FRED network I/O described above).
- **Subprocess / uploads / unsafe_allow_html:** ~8 `unsafe_allow_html` sites incl. `card()`, `stat_card_html`. XSS-relevant: the free-text `ticker_input` flows to `render_valuation_detail(..., ticker_input)` and is interpolated unescaped in the relative-valuation table header `<th>{ticker}</th>` (self-XSS; becomes stored-XSS-adjacent if tickers ever come from other users). `valuation['as_of_date']`, `model_name` (caption, markdown-safe), `peers_used` (caption), `rel` multiples numeric, `label_text` from a fixed map or the raw `label` fallback (DB). No direct LLM text here (deterministic DCF).
- **Caching:** all `st.cache_data(ttl=1800)`: `_cached_stored_valuation(ticker)`, `_cached_valuations_for_tickers(tuple)`, `_cached_holdings_tickers(owner)` (owner in key — correct), `_cached_opportunity_tickers()` (no key; shared), `_cached_watchlist_tickers(owner)` (owner in key but data unscoped), `_cached_compute_valuation(ticker)` (`.clear()` called on click clears the cache for EVERY user). Widget keys: `valuation_group`, `valuation_ticker` (default "AAPL"), `val_compute_{key}{ticker}`.
- **Proposed API endpoint(s):** `GET /valuations?group=all|portfolio|watchlist|opportunities` (ranked by margin_of_safety desc, null last), `GET /valuations/{ticker}` (stored detail: scenarios, assumptions, sensitivity grid, relative valuation); recompute = `POST /valuations/{ticker}/recompute` (new; CSRF, per-user rate limit, enqueue as job, optionally admin-only or rate-limited; server validates ticker against registry/CIK map). Not in §7 — add a "Valuation" row. Group lists derive from ctx holdings/watchlist.
- **Findings:**
  - Sort: valued tickers by `margin_of_safety_pct` descending with None treated as −1e9; unvalued tickers listed in a caption.
  - Label styles UNDERVALUED SUCCESS / FAIRLY_VALUED WARNING / OVERVALUED DANGER; MoS card colour SUCCESS if >0 else DANGER (None -> DANGER); scenario cards Bear DANGER / Base PRIMARY / Bull SUCCESS with `prob*100:.2f}% probability`; sensitivity grid rows = WACC delta pp, cols = terminal-growth delta pp, centre cell (0,0) highlighted; assumptions shown as percentages `.2f`; relative valuation rows Forward P/E, EV/EBITDA, EV/Sales, Price/Sales, PEG as `x.xx x`, FCF yield; market forward P/E fallback ~20x note; approx 52-week P/E range disclaimer. `prob` None would raise in `f"{prob*100:.2f}"` (no guard); `valuation["intrinsic_base"]` etc. accessed without .get.
  - Network at render: lookup expander auto-computes (EDGAR+yfinance+FRED, slow) on first render for the default "AAPL" if not stored — must become explicit POST.

### web/components/plan_validation_view.py — Validation "Plans & Simulation" tab + cap-mode banner
- **Access:** Member + admin part (banner click is admin; same rendering for all).
- **Reads:**
  - plan report -> `plan_validation.plan_report()` (loads `plan_validation.load_plan_rows` : matured planned SHARED_SCOPES + VALIDATION_ROLES forecasts joined `trade_plans`/`plan_simulations`/`plan_outcomes`; market-level, no owner) via `@st.cache_data(ttl=600) _cached_report()` (no args => single shared cache entry, fine since data is market-only)
  - banner -> `engine_settings_db.get_sim_settings()` (`sim_guardrail_mode`), `plan_validation.sim_cap_recommendation(lookback=4, need=2)` (validation_reports weekly `sim_check`)
  - constants -> `plan_validation.MIN_CELL_N`, `validation_scorecard` (`verdict`, `MIN_DATES_FOR_VERDICT`, `ESTABLISHED_DATES`, `plain_tooltip`, `ScoreItem`)
- **Writes:** "Switch to cap mode" -> `investor_service.update_sim_settings(ctx, {"sim_guardrail_mode": "cap"}, reason="recommended by the weekly plan validation")` (admin via `require_admin`, audited in same txn). Catches `ValueError, RuntimeError, NotAdmin` and shows the message (non-admin members see an error after clicking).
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** 1 (`grid_html`, escaped -> not XSS-relevant). Banner `st.warning` text interpolates numbers only.
- **Caching:** `_cached_report()` ttl 600, global. session_state: widget key `sim_cap_switch`.
- **Proposed API endpoint(s):** `GET /validation/plans` (report per horizon: n, n_dates, edge{edge,lo,hi,realized,mean_sim,n}, brier{skill,gain_lo,gain_hi,n}, disagreement{...}, reliability[], conviction bands[], blend) plus precomputed `items[3]` per horizon (server should compute `plan_items` verdicts). Banner data from `GET /validation/plans` only when `ctx.is_admin` (or a separate `GET /admin/sim-settings`), action `PUT /admin/sim-settings` (add to §7: only `GET/PUT /admin/notifications`, `/admin/phase-skips` exist).
- **Findings:**
  - Anything with fewer than `MIN_CELL_N` (10) rows is hidden (`_table`: cell set None; `_reliability_chart` drops bins; heatmap shows blank). Horizons shown: those in report (labels 5/21/63-Day). Chart horizon = best by (n_dates, n).
  - Verdict rules: no verdict before `MIN_DATES_FOR_VERDICT`; Working/Not working only if the whole 95% interval is on one side of zero; disagreement item uses `significantly_worse` -> NOT_WORKING else UNPROVEN; edge shown as `{x*100:+.1f} pts`; calibration `{skill*100:+.0f}%`; headline banner states "N days of results so far" with warning (<MIN_DATES) / info (<ESTABLISHED) / success.
  - `_grid_heatmap` (conviction x sim_p grid) is defined but not called by `_details` (dead code).
  - Details blocks: edge over simulator + realized target hit rate + simulator-said rate, reliability chart (marker size `min(8+sqrt(n)*2, 30)`, asymmetric CI error bars), conviction-band table, blended-chance status (ok/valid/not valid text).

### portfolio_agent/services/views/predictions_view.py — core loaders (no Streamlit)
- **Access:** Member (functions are called with owner/ctx from pages; no internal authz — API layer must supply ctx and enforce).
- **Reads:** `_load_predictions(selected_date, horizon_days, min_conviction, owner)` (SHARED + own private, not challenger; whole-table read then pandas filter/dedupe); `_personal_overlay(ctx, tickers)` (holdings via `list_holdings_for(ctx)`, `list_restricted_for(ctx)`, `list_active_blackout_windows()` global, `get_user_profile_for(ctx)`, `clearance.evaluate_blackout_windows`); `_load_ticker_history(ticker)` (**no scope filter**); `_load_edge_data(h, segment)` (metrics_rolling latest version); `_load_system_stats(date)` (**unscoped aggregates**); `_latest_as_of_date()` (unscoped); `_cname` / `_COMPANY_NAMES` (hard-coded owner-specific ticker->name dict, fallback `company_names.get_company_name`); `_fetch_price_chart_data(ticker, period)` (yfinance network); `load_ticker_day_rows(ticker, as_of_date, owner)` (`SELECT *`, SHARED + own private, not challenger — returns every column incl. `owner_scope`; strip before serialising); `research_version()` (MAX(created_at), unscoped).
- **Writes:** none.
- **Direct SQL / file I/O:** SQL via `db_conn()` in each loader (this is the intended home; parameterised; `not_challenger_sql()`/`scope_clause` built server-side, no user text concatenated; `risk_segment` and ticker are bound params).
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none in module.
- **Proposed API endpoint(s):** back `GET /predictions`, `GET /predictions/{ticker}`, price-history endpoint (above). Authz: ctx.actor -> `owner_scope = f"user:{ctx.actor}"`; owner in `_load_predictions` is compared as `user:{owner}` (confirm format matches write path in chat).
- **Findings:** `_load_ticker_history` leak (see #1); `_load_system_stats` / `_latest_as_of_date` / `research_version` include private rows in counts and timestamps; `_load_predictions` fetches every historic row and heavy text columns (reasoning, panel_summary, snapshot_news_headlines) just to dedupe -> paginate/filter in SQL (`WHERE as_of_date = ?` etc.), 404 (not 403) for other-owner resources per §requirement 10; `_load_edge_data` ordering `bucket_edges_version DESC, computed_at DESC` (no lookback_days filter -> may pick any lookback window); yfinance import at call time with bare `except`.

### portfolio_agent/services/views/validation_view.py — core loaders and scorecard wiring
- **Access:** Member (portfolio/watchlist loaders take ctx and feed the user Validation page) + Admin (everything else used by QA). No internal authz.
- **Reads:** `_load_portfolio_tickers(ctx)` (`account_service.list_holdings_for`, exceptions swallowed -> []), `_load_watchlist_tickers(ctx)` (`watchlist_db.load_watchlist_tickers_for(ctx)` minus holdings), `_load_metric_series`, `_get_model_names`, `_compute_filtered_metrics`, `_load_evaluated_predictions_df` (all LEGACY_REVIEW_SCOPES + role_clause; segment filters by ticker list or `trigger_type='trending_opportunity'`; adds `edges_cohort` via `bucket_edges.canonical_version`), `_load_rolling_metrics_series` (metrics_rolling by bucket 'all'/'portfolio'/'watchlist'/'opportunity', `LATEST_EDGES_ONLY`), `build_horizon_reports`, `build_scorecards`, `build_provisional_reports` (`prediction_db.get_provisional_marks`), `load_price_history` (yfinance `get_closes_in_range`), `_signal_equity_curve`, `_add_index_benchmarks`, `_add_portfolio_benchmark` (`holdings_db.get_price_history()` UNSCOPED + `performance_view.build_trend_series`).
- **Writes:** none.
- **Direct SQL / file I/O:** SQL via `db_conn()` (parameterised; segment placeholders built from ticker lists with `?`; `{lookback}` is interpolated into one SQL text in `_compute_filtered_metrics` as an f-string `{lookback} AS lookback_days` — lookback is an int from a selectbox; the API must coerce to int / whitelist (30/90/365) to avoid SQL injection since this is the one place a request value is string-interpolated). `_db_exists()` file check.
- **Subprocess / uploads / unsafe_allow_html:** none; thread pool (`ThreadPoolExecutor(max_workers<=8)`) for price fetches.
- **Caching:** module-level `_price_cache: dict[(sym,start,end)] -> (ts, {date: close})`, TTL 1800 s, shared by all users/sessions/threads, no size cap, no lock, failures not cached. Market-only data so no privacy issue, but unbounded growth and thundering-herd on cold start; in the API use a bounded TTL cache + single-flight.
- **Proposed API endpoint(s):** back `GET /validation/scorecard`, `GET /validation/scorecard/history`, `GET /admin/validation-qa/*`. Segment parameter must be an enum {All, Portfolio, Watchlist, New Opportunities}; ticker lists come from ctx, never from the client.
- **Findings:**
  - **Empty-list hazard:** for segment Portfolio/Watchlist with an empty ticker list the loader applies NO filter and returns all shared rows (every segment branch is `elif segment == "Portfolio" and portfolio_tickers`). The user page guards this; API must return empty instead.
  - Challenger/legacy-random excluded by default via `role_clause(VALIDATION_ROLES)`; QA can add legacy; only Roles tab passes REVIEW_ROLES.
  - Private rows never included (LEGACY_REVIEW_SCOPES). Portfolio/watchlist scoping is by ticker over shared rows — i.e. one viewer's scorecard reveals nothing about others (shared forecasts), but the ticker list is the viewer's own.
  - `build_scorecards` uses one edges cohort per horizon (newest) and reports `other_edges_n`.
  - Row counts unbounded (no LIMIT) in `_load_metric_series`, `_load_evaluated_predictions_df`; QA lookback 365.
  - `_add_portfolio_benchmark` cross-owner combination (see QA).
  - Units: returns decimal; `predicted_return_*` percent.
  - Network at call time: `load_price_history` (yfinance) when `use_prices` true (default for <= 60 tickers).

---

## Endpoint map adjustments suggested (vs §7)
- Keep: `GET /predictions`, `GET /predictions/{ticker}`, `GET /validation/scorecard`, `GET /opportunities`, `GET /screener`, `GET /admin/validation-qa/{view}` (use the enum listed above), `GET/POST /watchlist`, `DELETE /watchlist/{ticker}`.
- Add: `GET /validation/scorecard/history` (paginated), `GET /validation/plans`, `GET /opportunities/candidates` (or `?view=`), `GET /instruments/{ticker}/price-history`, `GET /valuations`, `GET /valuations/{ticker}`, `POST /valuations/{ticker}/recompute` (job, rate-limited), `PUT /admin/sim-settings` (+ read of `sim_cap_recommendation`), trade-plan read/write endpoints (consumed by `trade_plan_view`, outside this slice).
- Required fixes before porting: leak #1 (drill-down history/score-change), leak #2 (global watchlist read/write in Opportunity Engine), #3/#4 (system-wide book and unscoped watchlist in opportunities/valuation), empty-ticker-list hazard in `validation_view` loaders, unit mismatch in scatter, unscoped `get_price_history` in equity curve.

## Part D: chat, schedule, database

# Inventory D: Chat, Schedule, Database pages and the core view modules they call

Repo: /Users/sumanthboyina/portfolio-agent. All files in scope were read in full. Line numbers refer to the files as they are on the `refactoring` branch working tree.
Endpoint paths below are relative to `/api/v1` and refer to the map in docs/claude/APEX_REENGINEERING_PROMPT.md section 7 (the "Endpoint map" table at ~line 198; the file has no `## 7` markdown heading).
Requirement numbers (R8, R22, R23 ...) refer to the numbered rules in that same prompt.

## Cross-cutting summary (read this first)

- **Chat owner source:** always `current_context("web:chat").actor` (web/auth.py:366 `identity_from_verified_login(current_user().owner)` then `web_context`). It is passed explicitly as `owner=` and `ctx=` to `_run_chat_agent_thread` (Chat.py:570) and `owner=` to `_run_apex_thread` (Chat.py:705). It is NEVER taken from model output. `_execute_chat_tool` (tools.py:740) strips `owner, ctx, portfolio_id, account_id` from model arguments; `run_engine_tool` (engine_tools.py:772) strips them again; no tool schema contains an owner/account/portfolio parameter. Engine tools also re-check `ctx.actor == owner` (`_owner_book`, tax lots, profile, position view). This satisfies R22 as long as the API builds `ctx` from the session.
- **Can any chat tool write?** No chat TOOL writes or proposes mutations: all 11 engine tools and all 20 legacy tools are read-only (details in the portfolio_agent/chat/tools.py and engine_tools.py sections). Two caveats: (a) read helpers can run DDL (`not_challenger_sql` -> `ensure_schema()`), (b) `get_valuation` computes on demand but does not save. There are NO propose-mutation tools today, so R23 ("tool returns a proposal") has nothing to preserve in tools; the mutation-capable parts are in the page and its renderers (next bullet).
- **Chat page-level writes (not tools):** (1) `add_message/new_session/rename_session/touch_session/delete_session` (chat_db, owner-checked by ctx); (2) `write_private_forecast` per horizon (auto-save of the APEX prediction, scope=private, owner_scope=`user:<actor>`); (3) `fill_data_gaps(ticker, ...)` runs live fetch agents that write SHARED fundamentals/research/news tables on behalf of any user (cost and shared-data write; needs a worker/permission decision); (4) `render_action_permission_and_fit` calls `evaluate_and_record_clearance` which INSERTs a private PolicyDecision row on every render, including every Streamlit rerun and every replay of history (rendering.py:272/282); (5) `render_trade_plan_and_sizing` renders `render_owner_plan_form(ctx, ...)` (web/components/trade_plan_view.py, out of scope) which writes the owner's private plan. In the API, (4) must become a read-only evaluation (or an explicit idempotent record), and (5) needs a write endpoint that is not in section 7 (see adjustments).
- **No SQL left in web/ in scope:** a grep for `sqlite3|.execute(|open(|read_text|write_text` over Chat.py, web/chat/*.py, Schedule.py, Database.py finds NO SQL. Remaining file I/O in scope: Schedule.py only (listed per file). SQL now lives in portfolio_agent/services/views/*.py (chat_tool_data, chat_context_view, database_view, pipeline_runs_view) and in tools/*_db modules.
- **Daily LLM call accounting:** none exists. There is no counter, budget, or per-user limit anywhere in chat. The only related state is process-global in-memory out-of-credit marks (`apex_dual_run._OUT_OF_CREDIT`, `_DEAD_UNTIL`, via `_mark_if_out_of_credit/_mark_alive/_models_to_skip`) shared by all users and the batch pipeline. R24's `LLM_DAILY_CALL_LIMIT` is entirely new. Per turn limits that DO exist: 6 tool executions, 8 model rounds (`loop_support.ToolBudget`), 12 KB per tool result, history window of the last 12 messages, 1,500 chars per replayed assistant answer. There is no cap on user message length (R24 wants 4,000) and no rate limit.
- **XSS-relevant `unsafe_allow_html` totals (grep count of `unsafe_allow_html=True`):** Chat.py 16, rendering.py 3, Schedule.py 12, Database.py 13 (tools.py, orchestration.py: 0). The React rewrite must render Markdown through DOMPurify (R25); the places where untrusted text reaches raw HTML today are flagged per file below.
- **Cross-owner:** the Database page reads ALL owners' data by design (tabs listed in its section); Schedule is system-wide admin data; the chat page itself is owner-scoped, with the small exceptions listed in Chat.py findings.

---

### web/pages/4_🤖_Chat.py — Streamlit chat page: session sidebar, router, chat-agent stream, full APEX panel run, prediction card, auto-save
- **Access:** Member (any signed-in user, `require_login()` at line 61; no admin check). All data is the caller's own via `current_context("web:chat")`.
- **Reads:**
  - Sessions: `chat_db.list_sessions(ctx, limit=80)` (line 310); `chat_db.get_messages(ctx, session_id)` (`_load_chat`, line 277). Both owner-checked inside chat_db (`_owned_session`).
  - Attention nudge on the empty state: `services.views.attention_view.get_critical_nudge_items(ctx.actor, limit=3)` (line 428).
  - Ticker allow-list (`_known_tickers`, cached): `chat_context_view.fundamentals_tickers()` (shared), `watchlist_db.load_watchlist_tickers()` (UNSCOPED: all owners' watchlists), `universe_db.get_tickers()`, `holdings_db.get_portfolio_tickers()` with no `portfolio_id` (docstring says default = UNION ACROSS EVERY PORTFOLIO). This is only used to validate regex matches (membership test, result never shown), but it does read other owners' tickers. For the API use `load_watchlist_tickers_for(ctx)` and `get_portfolio_tickers(portfolio_id=<own>)` or drop to shared universe.
  - Predict path plan card: `rendering._build_plan(ticker)` (see rendering.py). Prior forecast/research/fundamentals via `prediction_db.get_latest_prediction`, `research_db.get_stored_research` (line 800, price targets copied into the card).
  - Prediction card history: `prediction_db.get_prediction_history(ticker, limit=6)` in rendering.py (no `scopes=`/owner filter there; see rendering findings).
  - Save pre-checks: `prediction_db.get_scheduled_horizons(today)`, `get_today_horizons(ticker, date, scopes=DISPLAY_SCOPES)`, `yfinance_tools.get_close(ticker, today)` (network).
- **Writes:**
  - `chat_db.new_session(ctx, "New conversation")` (265), `add_message(ctx, sid, "user", text)` (528) BEFORE any validation or limit, `rename_session(ctx, sid, user_input[:60])` (533), `delete_session(ctx, id)` (344), `touch_session(ctx, sid, tickers, last_rec)` (911), `add_message(... "assistant" ..., metadata={"tool_digests": ...})` (649), `add_message(... msg_type="prediction", metadata={**pred_data, "elapsed": ...})` (921; whole LLM JSON stored as message metadata). No audit rows beyond the chat tables.
  - `forecast_writer.write_private_forecast(ctx.actor, ForecastProvenance(origin="chat.ticker_prediction", model_used=f"{provider}:{label}", guardrail_version=GUARDRAIL_VERSION), **row, horizon_days=h, ...)` once per scheduled horizon not already saved today (lines 863-894). Scope is PRIVATE, owner_scope `user:<actor>`, so it never enters shared history or prompts. Provenance is the audit trail (`origin`, `origin_run_id` from env, `model_used`, `guardrail_version`); `_log.info(... event_type="db_write")` in forecast_writer.
  - `reasoning_tools.fill_data_gaps(ticker, {"data_gaps": plan["gaps"]})` (678): live EDGAR/yfinance/Finnhub/news fetch plus flash-chain LLM summarisation that stores into shared fundamentals/research/news tables. Triggered by any member's analyze request. Not audited per user.
  - Indirect write on render: `evaluate_and_record_clearance` and the owner-plan form (see cross-cutting).
  - Chat tools: read-only (see tools.py / engine_tools.py).
- **Direct SQL / file I/O:** SQL: none. Files: none directly. `sys.path.insert(0, _ROOT)`. Static asset read: `web/static/apex_mark.png` as page icon. Indirect: orchestration `load_dotenv(_ROOT/".env")` (reads secrets file each turn). No session or checkpoint files; chat history is in SQLite only.
- **Subprocess / uploads / unsafe_allow_html:** no subprocess, no uploads. `unsafe_allow_html=True` x16. Safe (static or numeric): CSS block (101), sidebar header (298), hero (424), date-group label (318), empty sidebar text (353), nudge banner (438) uses `_n` int only. **XSS-relevant (untrusted text interpolated unescaped):**
  - Chat-agent status log (lines 596-636): `ev_val` for `info`/`tool`/`result`/`warn` events is interpolated raw into HTML. `tool` text contains LLM-chosen arguments (`fn_name(json.dumps(args))`), `result` text is `"<tool> -> " + first 250 chars of the tool result`, i.e. web-search snippets, news headlines, broker text, and web_fetch page text (even though wrapped in UNTRUSTED_DATA markers, the markers are only text). A web page or headline containing `<img onerror=...>` that shows in the first 250/220 chars executes in the viewer's session. High.
  - APEX stream log (731-772): same for `info`, `warn`, `tool` (`<code>{ev_val}</code>`), `result` (`ev_val[:200]`, from ADK function responses incl. DB reasoning/news text).
  - Plan card / prediction card: see rendering.py.
  - `st.markdown(msg["content"])` for user and assistant text (lines 494, 510, 640, 776, 936) is Markdown without `unsafe_allow_html`, so raw HTML is not rendered (acceptable; React must use Markdown+DOMPurify per R25). `st.caption(... unsafe_allow_html=True)` at 897 interpolates `save_res['previous']` (DB recommendation string, low risk).
- **Caching:** `@st.cache_data(ttl=300) _known_tickers()` (process-global, not per user, contains other owners' tickers). `st.session_state` keys: `session_id, messages, current_tickers, pending_query, session_tickers, last_rec, chat_no_ticker, route_suggest`. Thread/Queue state: a new `Queue` plus a daemon `Thread` per turn (`_run_chat_agent_thread` or `_run_apex_thread`), polled with `q.get(timeout=0.25)` in the script run; no cancellation, no per-user concurrency limit, thread dies with nothing persisted if the browser disconnects mid-run (the user message was already saved, the answer is not).
- **Proposed API endpoint(s):** `GET/POST /chat/sessions`, `DELETE /chat/sessions/{id}`, `GET /chat/sessions/{id}/messages`, `POST /chat/sessions/{id}/messages` (SSE) as in section 7. Adjustments: (1) the POST must do server-side what the page does today: persist user message, auto-title, `route_message`, run chat agent or APEX, parse/guardrail/save, persist assistant message, emit `done` with the persisted message id. (2) Add the read endpoints the cards need, none of which are in section 7: action permission + portfolio fit (replace `render_action_permission_and_fit`), trade plan + sizing + position view per ticker (e.g. `GET /predictions/{ticker}/decision-context`, owner-scoped), and a write endpoint for the owner's private trade plan (`PUT /predictions/{id}/owner-plan` with If-Match, CSRF). (3) `GET /attention` already covers the nudges. (4) `PATCH /chat/sessions/{id}` is not needed (title is server-generated) unless rename becomes a feature.
  - SSE event mapping, what the current orchestration emits vs the target set `plan | step | token | prediction | done | error`: 
    - `plan` <- no queue event today; the page builds it synchronously from `rendering._build_plan(ticker)` before starting the thread (predict path only; chat path has no plan). Emit once, as JSON (sources, gaps, weight_data).
    - `step` <- queue events `info`, `tool`, `result`, `warn` (and the gap-fill status lines the page prints). Carry `{kind: info|tool|result|warn, text}`; `result` text must be truncated server-side (250 chars today) and escaped by the client.
    - `token` <- queue `delta` (chat path streaming of the pre-tool text) and, for the APEX path, `text` chunks. Queue `reset` (drop what streamed because a tool call followed) has no target; add a `reset` flag on `token` or a `token` with `reset:true` (adjustment).
    - `prediction` <- not an event today: the page parses the final text (`_extract_json`), applies `apply_conviction_guardrails_to_horizons`, renders the card, saves. Server should emit the validated, guard-railed prediction object after save, with `saved_horizons` and `changed_from`.
    - `done` <- queue `done` (value `"chat"` for chat, the model's final text or `state["apex_prediction"]` for APEX), plus `text` (full chat answer), `digests`, `model_used`. Fold these into the `done` payload `{message_id, model_used, elapsed}`; digests stay server-side (stored in message metadata).
    - `error` <- queue `error` followed by `done ""`.
- **Findings:**
  - Owner: ctx.actor only (above). No place where the model can set it.
  - Session titles: `title = user_input[:60]` on the first message (`len(messages)==1`, Chat.py:531-533). No LLM is used; the sidebar prefers `first_question` (first user message from list_sessions) over the title. API: truncate/strip control characters server-side.
  - Prediction auto-save: after `_extract_json` succeeds, guardrails (`apply_conviction_guardrails_to_horizons`: no-news-bullish and buy-the-dip caps) mutate the horizons in place, then one PRIVATE row per scheduled horizon not already saved today (`get_today_horizons` dedupe, `DISPLAY_SCOPES`); `start_price` from yfinance close; `model_used` = `provider:label`; saved even if the user never looks at it. If JSON extraction fails nothing is saved and the raw text is stored as a plain message.
  - Message validation: no length cap, no rate limit, no daily budget (R24 all new). User text is also written to the DB before the model runs.
  - Routing: `route_message` (routing.py) decides chat vs predict; `_classify_intent` re-derives it; `predict` needs an explicit phrase AND a ticker; everything personal is chat.
  - Cost exposure: any member can trigger the paid APEX panel (reasoning chain, `fill_data_gaps` writes to shared tables) with no quota.
  - Stored LLM JSON `pred_data` (including free text `reasoning`, `panel_summary`, `data_sources`) is persisted as metadata and replayed through the unescaped card renderer on every page load (stored XSS path).
  - Page-level `_COMPANY_MAP` / `_STOP` / `_TICKER_RE` ticker extraction lives in the page and must move server-side (or into routing.py) for the API.

### portfolio_agent/chat/orchestration.py — LLM thread runners (chat tool-calling agent, APEX panel), system prompt, history builder, guardrail helper
- **Access:** Member (invoked only from the Chat page; no auth inside). Receives `owner`/`ctx` from the page.
- **Reads:**
  - `_build_chat_history(messages, limit=12)`: pure; replays last 12 messages, assistant text capped at 1,500 chars plus stored `tool_digests` via `loop_support.history_with_digests`.
  - Models/config: `portfolio_agent._models.FAILOVER_CHAINS["flash" | "analyst" | "reasoning"]`, `engine_settings_db.get_chat_synthesis_tier()`, `apex_dual_run._models_to_skip(chain)`.
  - Tools: `portfolio_agent.chat.tools._execute_chat_tool(name, args, owner=owner, ctx=ctx[, turn=TurnWebState])` (all reads).
  - APEX: ADK runner with `specialists.reasoning.make_reasoning_agent` and session state `{current_ticker, user_query, owner}` (owner is the page's `ctx.actor`, so portfolio tools read only that user's holdings); direct runner reads `reasoning_tools.get_full_analysis_context(ticker)` and `prediction_db.get_scheduled_horizons(today)`.
  - Guardrails: `reasoning_tools._get_recent_news(ticker, 7)`, `yfinance_tools.get_trailing_return`.
- **Writes:** none itself. It only puts events on the queue. It does mutate the model's horizon dicts in `apply_conviction_guardrails_to_horizons` (in memory). `apex_dual_run._mark_alive/_mark_if_out_of_credit` write process-global in-memory marks. Whether the ADK specialists (`make_reasoning_agent` tools) write to the DB was not audited here (outside scope); `_apex_direct_run` only reads. The chat tool loop is read-only.
- **Direct SQL / file I/O:** none. `load_dotenv(_ROOT / ".env")` (reads secrets file) at the start of each run.
- **Subprocess / uploads / unsafe_allow_html:** none (0 `unsafe_allow_html`).
- **Caching:** no Streamlit. Per-thread `asyncio` event loop created per turn; per-turn `TurnWebState` (web_search URL allow-list, survives model failover within the turn); `ToolBudget` per model attempt in the failover chain (note: budget is re-created for each model in the chain, so a failover can allow up to 6 more tool runs). Module-level `_CHAT_SYSTEM` string; `_chat_system()` appends today's date per call.
- **Proposed API endpoint(s):** the engine behind `POST /chat/sessions/{id}/messages` (SSE). Move the two thread runners into an async generator (no `Queue`/Thread; FastAPI `StreamingResponse`). Keep `_run_apex_thread(owner=ctx.actor)` signature semantics (R22). Event mapping: see Chat.py section; orchestration emits queue events `info, tool, result, warn, delta, reset, text, digests, model_used, done, error`.
- **Findings:**
  - Owner threading: `_run_chat_agent_thread(tickers, query, history, q, owner, ctx)`; `owner` default None. If None, tools run in "unscoped" mode (see chat_tool_data `_resolve_portfolio_id`: owner None means the legacy global single-portfolio read). The API must make `ctx` mandatory.
  - Tool budget: 6 tools, 8 rounds, per model attempt (above). Parallel calls beyond the allowance get `BUDGET_NOTE`.
  - Synthesis: if any engine/own-data tool ran and `chat_synthesis_tier == "analyst"`, the flash model's draft is suppressed and ONE tool-less call on the `analyst` chain writes the final answer from the tool log (`_synthesize_answer`). Each model tried at most once.
  - Failover: `_is_apex_transient` string-matches error text (429, quota, credit, 529, tool_use_failed, bad_request ...) to move to the next model; non-transient errors emit `error`+`done ""`.
  - LLM cost accounting/daily budget: none (every `litellm.acompletion` call is uncounted). Add a counter in the API around `_chat_round`, `_synthesize_answer`, `_apex_*_run`.
  - System prompt states "you are read-only" and the UNTRUSTED_DATA convention; the safety rules are prompt-only plus the code-level facts that no write tool exists.
  - Streaming: `_chat_round` streams `delta` only for text before any tool call; a later tool call sends `reset`. With `emit=False` (hide_draft) nothing streams.
  - Prediction persistence is NOT done here (page does it); `apply_conviction_guardrails_to_horizons` is defined here and called by the page.
  - `sys.path.insert(0, _ROOT)` at import (remove for the API package).

### portfolio_agent/chat/routing.py — pure chat vs predict router
- **Access:** Member (pure function, no auth).
- **Reads:** none (regex only). Called as `routing.route_message(query, mentioned_tickers, session_tickers) -> Route(mode, tickers, suggest, reason)`.
- **Writes:** none.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none (compiled module-level regexes `PREDICT_PHRASE_RE`, `PERSONAL_RE`, `BROAD_RE`).
- **Proposed API endpoint(s):** library function used inside `POST /chat/sessions/{id}/messages`. Move to `portfolio_agent` (it has no web dependency) so API and tests share it; ticker extraction (`_extract_tickers`, `_COMPANY_MAP`) must move with it.
- **Findings:** personal phrasing is always chat; predict needs an explicit predict phrase AND a ticker; message length never decides; "analyze X vs Y" and broad phrases are chat; the `suggest` hint is the only UI side effect ("Type **Analyze NVDA** ..."), returned to the page as a caption (could ride in the `done` event).

### portfolio_agent/chat/loop_support.py — tool budget, 12 KB result cap, digests, history digest replay
- **Access:** Member (pure helpers).
- **Reads:** none. `ToolBudget(max_tools=6, max_rounds=8)`, `cap_tool_result`, `digest_tool_result`, `history_with_digests`.
- **Writes:** none (digests are returned to the caller; the page persists them in the assistant message metadata).
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none.
- **Proposed API endpoint(s):** library only, used by the SSE handler.
- **Findings:** digests drop any string containing the UNTRUSTED_DATA markers so untrusted text is not replayed as trusted history; `history_with_digests` strips the markers from the blob then re-wraps it as DATA; results over 12 KB are cut at list-row boundaries and flagged `truncated`. This is the only per-turn resource accounting in chat (no LLM-call count).

### web/chat/rendering.py — plan card, prediction card, action-permission banner, trade plan/sizing, position view (Streamlit HTML renderers)
- **Access:** Member.
- **Reads:**
  - `_build_plan(ticker)`: `fundamentals_db.get_stored_fundamentals(ticker)`, `research_db.get_stored_research(ticker)`, `chat_context_view.recent_ticker_news(ticker, 7)`, `prediction_db.get_latest_prediction(ticker)` (no scopes argument), `reasoning_tools.get_macro_snapshot()` (network), `instrument_reference.get_instrument_profiles([ticker])`, `weight_engine.compute_dynamic_weights(...)`.
  - `render_action_permission_and_fit`: `user_profile_db.get_user_profile_for(ctx)`, `portfolio_assessment.build_portfolio_assessment(ctx, ticker)`.
  - `render_trade_plan_and_sizing`: `prediction_db.get_latest_prediction(ticker, h, scopes=SHARED_SCOPES)` for h in 5/21/63, `trade_plan_db.get_plan`, `plan_sim_db.get_sim/get_flagged_ids/get_raw_convictions`, `decision_composer.plan_sizing(ctx, plan, total_value, ticker)`, `portfolio_assessment.build_portfolio_assessment(ctx, ticker)`.
  - `render_position_view`: `position_view.build_position_view(ctx, ticker)`.
  - `_render_prediction_card(show_history=True)`: `predictions_charts._plot_price_chart(ticker, "6mo")` (live prices), `prediction_db.get_prediction_history(ticker, limit=6)` (see findings).
- **Writes:** `evaluate_and_record_clearance(ticker, profile, owner_scope=f"user:{ctx.actor}", action=action)` (line 282) -> `policy_decisions_db.record_policy_decision` INSERT (private). This runs on EVERY render, including every Streamlit rerun and every replayed prediction message (Chat.py:506). `render_owner_plan_form(ctx, pid, direction, key=...)` (web/components/trade_plan_view.py, not in scope) is a write form for the owner's private trade plan. Everything else is read-only.
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** 3 calls: plan card (line 235), trade-plan blocks (352), prediction card (611). **XSS-relevant:**
  - Prediction card (611): escaped via `html.escape`: panel verdicts, `key_debate`, horizon `reasoning_text[:120]`, `reasoning`, `ticker_label(ticker)`. NOT escaped (LLM JSON from the model, stored in message metadata and replayed): `label` (falls back to the raw `rec` when it is not in `REC_STYLES`), `pred` (`prediction`), `conf`, `comp`, `data_sources` (joined with ` · `), `previous_recommendation`, `rec.replace(...)`, `horizon`, horizon `_dir`, `_conv`, `_hd`/`_lbl` for unknown horizons, `target_price` goes through `fmt_money` only if truthy. Several of these (`data_sources`, `prediction`, `recommendation`) are free strings from the model, so a prompt-injected model output can inject HTML.
  - Plan card (235): `s["detail"]` embeds DB/broker strings unescaped (`res.get('consensus')`, `fund.get('as_of_date')`, `prior.get('recommendation')`), `wd.get("weight_summary")`, `regime`, `ticker_label(ticker)`.
  - Trade plan blocks (352): `plan_block_html`, `owner_plan_html` from components/trade_plan_view.py (not audited; may include model text such as `llm_target`/rules).
  - Other output uses `st.success/error/warning/caption/write/metric`, which are Markdown only; `decision.memo` is rendered through Markdown (no raw HTML).
- **Caching:** none (relies on Streamlit rerun; no `st.cache_*`). Replay re-evaluates policy fresh on each rerun by design (Chat.py comment: recheck before delivering an actionable proposal).
- **Proposed API endpoint(s):** logic becomes JSON: plan -> SSE `plan` event; prediction -> SSE `prediction` event and message metadata; action permission/fit, trade plan+sizing, position view -> new owner-scoped read endpoint(s) (not in section 7; propose `GET /predictions/{ticker}/decision-context` returning `{permission, fit, plans[], sizing, position_view}`), plus a write endpoint for the owner plan. Server must return structured fields and plain text; React renders text escaped.
- **Findings:**
  - Write-on-read of PolicyDecision (above): in the API, permission must be a pure evaluation for GETs (`clearance.evaluate_clearance`, as `engine_tools.compliance_label` already does) and record only on an explicit action.
  - `get_prediction_history(ticker, limit=6)` in the history expander passes no scopes/owner filter: if it returns private rows, another user's private forecasts could appear. Needs verification against `prediction_db.get_prediction_history` defaults (the tools.py equivalent passes `scopes=DISPLAY_SCOPES` and filters by owner_scope).
  - `_build_plan` uses `get_latest_prediction(ticker)` with no scope/owner: same visibility question for "Prior Prediction".
  - Messages containing `st.warning("... could not be evaluated ...")` implement fail-closed semantics ("treat as NOT actionable"); keep in the API as an explicit `permission.status = UNKNOWN`.

### portfolio_agent/chat/tools.py — tool schemas (LiteLLM function list), dispatcher `_execute_chat_tool`, 20 legacy read tools
- **Access:** Member.
- **Reads (tool -> function; all read-only):**
  - `web_search` -> `ddgs.DDGS().text(query, max_results<=10)` (network; registers returned URLs in `TurnWebState`).
  - `web_fetch` -> `web_fetch.fetch_page(url, turn)` (network; see web_fetch section).
  - `search_ticker` -> `yfinance.Search(text, max_results=5)`.
  - `get_ticker_news` -> `reasoning_tools._get_recent_news`, fallback `news_sources.get_ticker_news_merged`.
  - `get_market_news` -> `news_db.get_todays_market_news`, fallback `news_sources.get_market_news`.
  - `get_ipo_info` -> `yfinance.Ticker(t).info` or `news_sources.get_market_news` (RSS filter).
  - `get_sector_performance` -> `yfinance.download` (15 symbols).
  - `get_fundamentals` -> `fundamentals_db.get_stored_fundamentals`.
  - `get_research` -> `research_db.get_stored_research`, fallback `broker_research.get_broker_research`.
  - `get_macro_snapshot` -> `reasoning_tools.get_macro_snapshot`.
  - `get_prediction_history` -> `prediction_db.get_prediction_history(ticker, limit=60, scopes=DISPLAY_SCOPES)` then filtered in Python to shared_market plus rows whose `owner_scope == f"user:{owner}"` (owner None -> shared only).
  - `get_prediction_accuracy` -> `chat_tool_data._chat_tool_get_prediction_accuracy(ticker, owner)`.
  - `get_latest_opportunities` -> `engine_tools.rebased_latest_opportunities(owner, ctx, min_confidence, limit)` (Opportunity Engine ranking, held/compliance labels when owner present).
  - `get_undervalued_opportunities` -> `chat_tool_data.undervalued_candidates(min_upside_pct, owner)` plus `engine_tools.compliance_label(owner, ticker, side="BUY")`.
  - `get_portfolio_summary` -> `chat_tool_data._chat_tool_get_portfolio_summary(owner)`.
  - `get_predictions_summary` -> `chat_tool_data._chat_tool_get_predictions_summary(segment, recommendation, owner)`.
  - `get_price_history` -> `yfinance.Ticker(t).history(period)` (period string comes straight from the model, passed to yfinance).
  - `get_technical_snapshot` -> `yfinance_tools.get_technical_indicators`.
  - `get_portfolio_sector_allocation` -> `chat_tool_data._chat_tool_get_portfolio_sector_allocation(owner)`.
  - `get_portfolio_risk_flags` -> `chat_tool_data._chat_tool_get_portfolio_risk_flags(ticker, owner)`.
  - `get_portfolio_health` -> `health_service.get_health_view_for_owner(owner, take_snapshot=False)` (explicitly no snapshot; no owner -> "no signed-in account").
  - Plus the 11 engine tools via `run_engine_tool` (next section) and `web_fetch`. Total tools exposed to the model: 32 (20 inline in `_CHAT_TOOLS` including web_search and search_ticker, 11 from `ENGINE_TOOL_SCHEMAS`, 1 `web_fetch`).
- **Writes:** none. Read-only vs mutating: ALL tools are read-only; there is no tool that writes, places, approves or queues anything, and none returns a proposal object. Side effects limited to outbound network calls and read-time DDL (`not_challenger_sql` -> `ensure_schema()` inside chat_tool_data).
- **Direct SQL / file I/O:** none in this file (the DB-backed bodies were moved to `services/views/chat_tool_data.py`). Imports `sys.path.insert(0, _ROOT)`.
- **Subprocess / uploads / unsafe_allow_html:** none. Results are JSON strings; free-text tools (`web_search, web_fetch, get_ticker_news, get_market_news, get_research, get_ipo_info, get_prediction_history`) are wrapped via `engine_tools.data_block` as `<<<UNTRUSTED_DATA source=...>>> ... <<<END_UNTRUSTED_DATA>>>` (markers inside the text are stripped).
- **Caching:** none (module-level `_CHAT_TOOLS` list only).
- **Proposed API endpoint(s):** internal to `POST /chat/sessions/{id}/messages`. If any tool is later allowed to propose a mutation (R23), it must return a proposal that the user confirms via a normal CSRF-protected endpoint; today there is nothing to convert.
- **Findings:**
  - Owner handling: `_execute_chat_tool(name, args, owner, ctx, turn)` drops `owner/ctx/portfolio_id/account_id` from model args (line 740).
  - Tools that do NOT take the owner and read shared market/ticker data only: web_search, web_fetch, search_ticker, news, fundamentals, research, macro, price history, technicals, sector performance, ipo info, valuation, trade-plan odds, macro calendar, SEC filings (all deliberate; shared data). `get_prediction_accuracy` and `get_predictions_summary` are visibility-scoped by owner in SQL.
  - `model-supplied strings go to yfinance / EDGAR / DDGS` unvalidated (ticker, period, query); `get_price_history(period)` has no allow-list (functional risk only).
  - Failure mode: `_execute_chat_tool` wraps exceptions as `{"error": str(exc)}` which goes back to the model (and to the 250-char `result` event shown in the UI); API should not leak exception text/paths to the client (R17).

### portfolio_agent/chat/engine_tools.py — 11 engine-backed READ-ONLY tools, owner book, compliance labels, UNTRUSTED_DATA envelope
- **Access:** Member.
- **Reads (tool -> function):**
  - `get_personal_opportunities` -> `holdings_db.get_portfolio_by_owner(owner)`, `holdings_db.get_holdings(portfolio_id=...)`, `opportunity_engine.get_daily_opportunities(top_n=15, holdings=...)`, `latest_trending_opportunity_date()`, `compliance_label(owner, t, side="BUY")`.
  - `recommend_cash_allocation(cash_amount, top_n)` -> `portfolio_optimizer.recommend_allocation(amount, ..., holdings=book, owner=owner, prediction_scopes=SHARED_SCOPES)`, `compliance_label` for each allocation/trim. Informational only.
  - `simulate_hypothetical_trades(trades[<=10])` -> `scenarios.prepare.prepare_inputs(scope="all", holdings, owner=owner, ...)`, `scenarios.engine.evaluate(inputs, trades)` (pure in-memory what-if, may pin a price via `portfolio_risk._fetch_closes`). Never persisted.
  - `get_fund_lookthrough(ticker?)` -> `portfolio_assessment.compute_exposures_for_owner(owner, portfolio)`.
  - `get_valuation(ticker)` -> `valuation_db.get_stored_valuation`, else on-demand `_compute_valuation_on_demand` (EDGAR bundle, FRED, yfinance multiples, `valuation_engine.*`), explicitly NOT saved.
  - `get_trade_plan_odds(ticker)` -> `prediction_db.get_latest_prediction(t, h, scopes=SHARED_SCOPES)`, `trade_plan_db.get_plan`, `plan_sim_db.get_sim/get_flagged_ids`.
  - `get_tax_lots_and_gains(ticker?)` -> `account_service.list_accounts_for(ctx)`, `ledger_service.get_lots(ctx, account_id, open_only=True)`, `ledger_service.get_closures(ctx, account_id)`.
  - `get_investor_profile` -> `investor_service.get_investor_state(ctx)`.
  - `get_position_view(ticker)` -> `position_view.build_position_view(ctx, ticker)`, `position_views_db.latest_before(owner, ticker, as_of)`.
  - `get_macro_calendar(days_ahead 1-60)` -> `macro.calendar.get_upcoming_events`.
  - `get_sec_filings(ticker, form_type enum, include_guidance)` -> `edgar.get_sec_filings(t, form, limit=5)`, `edgar.get_earnings_guidance(t)`; throttled 5 req/s by `_sec_throttle` (process-wide lock).
  - Compliance label: `clearance.evaluate_clearance(t, profile_with_legacy_blackout_removed, side=..., owner_scope=f"user:{owner}")` (read-only variant; the legacy blackout window is checked with the pure helper so it does not migrate into the blackout table), `user_profile_db.get_user_profile_by_owner(owner)`.
- **Writes:** none by design (module docstring and code agree; `evaluate_clearance` is used, never `evaluate_and_record_clearance`). Read-only: all 11. Mutating or proposing mutations: none. Grep of position_view, opportunity_engine, portfolio_optimizer, portfolio_assessment, scenarios/prepare found no INSERT/UPDATE/DELETE/commit. (health_service has `upsert_snapshot`/`record_health_snapshot`, but the chat tool calls `get_health_view_for_owner(take_snapshot=False)`.)
- **Direct SQL / file I/O:** none.
- **Subprocess / uploads / unsafe_allow_html:** none; outbound network only (EDGAR, FRED, yfinance). Every free-text field from outside the app is wrapped with `data_block(...)` (`why`, `reasoning`, `rationale`, filing guidance text).
- **Caching:** module-level `_sec_lock` and `_sec_last` throttle state (process-wide, shared across users). No `st.cache_*`.
- **Proposed API endpoint(s):** internal to the chat SSE endpoint. Owner-scoped via `ctx`. If the React app wants the same figures outside chat, they already map to `GET /holdings`, `GET /opportunities`, `GET /profile|/investor-profile`, ledger endpoints in section 7.
- **Findings:**
  - Owner check is triple: `owner` and `ctx` injected server-side, `_owner_book` requires `ctx.actor == owner`, no schema exposes owner/portfolio/account ids.
  - Missing owner/ctx -> `_no_account()` ("No signed-in account"), never a fallback to all portfolios (except the legacy chat_tool_data tools, see that section).
  - Tools without an owner by design (shared data): `get_valuation`, `get_trade_plan_odds`, `get_macro_calendar`, `get_sec_filings`.
  - `get_valuation` on-demand path does heavy network work per call (EDGAR, FRED, peers) with no per-user limit.

### portfolio_agent/chat/web_fetch.py — SSRF-guarded single-page fetcher for the `web_fetch` tool
- **Access:** Member (tool called by the model on behalf of the user).
- **Reads:** outbound HTTP(S) GET via `urllib3` to a URL that `web_search` returned earlier in the SAME turn (`TurnWebState`). DNS via `socket.getaddrinfo` (injectable `resolver`).
- **Writes:** none (no cookies, no disk).
- **Direct SQL / file I/O:** none (no files).
- **Subprocess / uploads / unsafe_allow_html:** none; returns plain extracted text (HTML reduced by `HTMLParser`, scripts/styles/iframes dropped); result is wrapped as UNTRUSTED_DATA by the dispatcher.
- **Caching:** per-turn `TurnWebState._allowed: set[str]` (normalised URLs); a new object per user turn (created in `_run_chat_agent_thread`).
- **Proposed API endpoint(s):** internal to the chat SSE endpoint; keep as is (library). Add per-user rate limit/daily budget around it.
- **Findings (SSRF controls, verified in code):**
  - Allow-list: only URLs that `web_search` returned earlier in the same turn (`TurnWebState.is_allowed`, comparison after `normalize_url`); else `FetchRefused`.
  - URL validation (`_validate_url`): http/https only, no userinfo credentials, length <= 2,048, host required, ports 80/443 only.
  - DNS/IP: host resolved first; EVERY resolved address must satisfy `is_public_address` (`ip.is_global` and not multicast/loopback/link-local/private/reserved/unspecified; IPv4-mapped IPv6 judged by the inner IPv4); one bad address refuses the host; IP literals checked directly. The connection goes to the validated IP (`addrs[0]`) with the original `Host` header and TLS `server_hostname`/`assert_hostname` = real host (closes the DNS-rebinding gap); `cert_reqs=CERT_REQUIRED`.
  - Redirects: not followed by the library (`redirect=False`); manual loop, max 3, each hop re-validated from scratch (scheme, port, host, all addresses). Note: redirect targets are NOT required to be in the per-turn allow-list (only public-IP validated), so an allowed page can redirect to any public host.
  - Limits: 10 s total deadline (`clock()` checked between chunks; per-read timeout via `urllib3.Timeout(connect=read=remaining)`), 2 MB body (`MAX_BODY_BYTES`, truncated and flagged), text cap 20,000 chars, `Accept-Encoding: identity`, `Connection: close`, no cookies/auth headers, content types `text/html|application/xhtml+xml|text/plain` only, fixed User-Agent.
  - Residual risks to carry into the API worker: (1) only `addrs[0]` is tried, no per-address fallback; (2) the total deadline is checked between chunks, so a stalled server is bounded only by the urllib3 per-read timeout (up to ~10 s each); (3) `web_search` URLs come from DuckDuckGo (`ddgs`), i.e. attacker-influenceable, but the IP checks above stop internal targets; (4) no egress allow-list, no per-user concurrency/rate limit; (5) the fetched text is the main prompt-injection vector (mitigated by the UNTRUSTED_DATA envelope and prompt rule, not enforced in code).

### web/chat/__init__.py — package marker (1 line, no content of interest)
- **Access:** n/a. **Reads/Writes/SQL/Subprocess/Caching:** none. **Endpoint:** none. **Findings:** none.

### web/pages/2_🗓️_Schedule.py — admin pipeline control: run buttons, live log, DB run history, checkpoint
- **Access:** Admin. `require_login()` then `if not current_user().is_admin: st.error("Admin only."); st.stop()` (lines 44-46). UI check on the session user; `current_context` is imported but unused; it does NOT call `investor_service.require_admin(ctx)` (R9 requires the API to).
- **Reads:**
  - `pipeline_runs_view.recent_runs(limit=40)` (line 1239), `load_run(run_id)` (820, 1087), `last_run_per_job_type()` (960), `metrics_prediction_counts_by_date()` (1152).
  - `engine_settings_db.get_engine_settings()["horizon_cadence"]` + `CADENCE_LABELS` (`_cadence_text`, direct tools module; no web SQL).
  - `web.lib.pid_alive(pid)` (`os.waitpid(pid, WNOHANG)`, falls back to `os.kill(pid, 0)`).
  - Files (see I/O).
- **Writes:** no DB writes from the page. Side effects: starts pipeline processes (which write pipeline_runs, pipeline_phase_progress, all pipeline tables), creates log files, sends SIGTERM to a tracked PID. No audit record is written by the page (the pipeline records `trigger_source="web"` via env `PIPELINE_TRIGGER=web` in `progress_tracker`, but NOT which admin started it).
- **Direct SQL / file I/O:** SQL: none (moved to pipeline_runs_view). Files:
  - `logs/` directory: `_LOGS.mkdir(parents=True, exist_ok=True)` at import (line 30); WRITE: `open(logs/<run_id>.log, "w", buffering=1)` (line 109), handle passed to Popen as stdout, never closed in the parent (fd leak per job); READ: `log.read_text()` for every `logs/*.log` matching the regex on EVERY page rerun (`_scan_logs`, line 154; unbounded read, sorted, top 40), `_read_log_tail` (last 300 lines, line 272), `_db_status_label` reads `Path(log_file)` where `log_file` comes from the pipeline_runs DB row (line 248; DB-supplied path, not constrained to `logs/`), historical run viewer reads `Path(_sel["_log_file"])` (line 1327; DB-supplied path again), reconcile reads `st.session_state.active_log` (826).
  - `data/batch_checkpoint.json`: READ via `_CP.read_text()` + `json.loads` (line 1110), read-only here (written by the pipeline).
  - No session file, no PID file (PID is held only in `st.session_state`).
- **Subprocess / uploads / unsafe_allow_html:**
  - Launch (`_start_job`, lines 92-127): `subprocess.Popen(["python", "-u", str(_ROOT/"main.py")] + shlex.split(flag), cwd=str(_ROOT), stdout=log_file, stderr=subprocess.STDOUT, env={**os.environ, "PIPELINE_RUN_ID": run_id, "PIPELINE_TRIGGER": "web"})`. `flag` is one of 5 hard-coded literals from `_JOB_DEFS` (not user input); `python` is resolved via PATH (not `sys.executable`); no `start_new_session`, so the child shares the Streamlit process group; stdout+stderr merged into the log; whole parent environment (incl. API keys) is inherited.
  - caffeinate (line 124): `subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(proc.pid)])` (macOS only; prevents idle sleep; exits when the job's PID exits; `OSError` swallowed). Its Popen handle is discarded.
  - Stop (`_stop_job`, line 862): `os.kill(st.session_state.active_pid, signal.SIGTERM)`; PID only from server-side session state (never from input); PID-reuse risk since only a PID is stored.
  - Log filename: `run_id = f"{YYYYMMDD_HHMMSS}_{job_label}"` -> `logs/{run_id}.log`, `job_label` from the map below (fallback `flag.replace("-","").replace(" ","_")[:20]`). `run_id` is also exported as `PIPELINE_RUN_ID` and becomes `pipeline_runs.run_id`; the pipeline derives its own `log_file = logs/{PIPELINE_RUN_ID}.log` (`pipeline/batch/morning.py:123`, `progress_tracker` stores `log_file`).
  - Log parsing: `_scan_logs` regex `^(\d{8})_(\d{6})_(daily|news|fundamentals|research|validation|weekly)$` plus legacy `^(\d{8})_daily$` (MMDDYYYY); completion is detected by substring markers in lower-cased log text ("daily pipeline complete", "morning/intraday/evening batch complete", "<job> phase done", "validation complete.", "weekly analysis complete", "finished :"); errors by "[error]", "traceback (most recent", "exception:", "[all models exhausted]". `_parse_progress` regex-parses phase markers (`Phase 1..5`, `Short Interest`, `[N/M] TICKER`, `Layer 1..5`, `APEX Batch N/M`, `[news/filter] total=...`) to build per-phase progress; used only as a fallback when the DB has no `pipeline_phase_progress` rows. Note the `morning.py` "run morning first" path (lines 86-103) temporarily rewrites `PIPELINE_RUN_ID` to `<ts>_morning`, giving a separate DB row with its own log filename.
  - PID tracking: `st.session_state.active_pid/active_log/active_job/active_run_id` (per browser session). Reconcile each run: PID dead (`pid_alive`) OR DB run status in completed/degraded/error OR log done-marker -> clear `active_pid`. Consequences: a reload or second admin does not see/disable running jobs (no cross-session lock, duplicate launches possible); `pipeline_runs` already stores `pid` and `log_file` columns (`progress_tracker.py:64-73`), so the API can track by DB row. The pipeline also has a `jobs` module with `claim_job(work_key, worker_id, lease_id)`/`complete_job` leases (pipeline/batch/morning.py) that Phase 5 can reuse to prevent same-day duplicates.
  - **Button -> entrypoint map (for the Phase 5 enum -> Python function table).** `main.py` dispatch (lines 230-285):
    | UI button (key) | flag (argv appended to `python -u main.py`) | log label | main.py target | Python function to call |
    |---|---|---|---|---|
    | Morning (`morning`) | `--batch morning` | morning | `args.batch=="morning"` | `portfolio_agent.pipeline.batch.morning.run_batch_morning(extra_tickers=None, force_all=False)` (via `main._run_batch_morning`) |
    | Intraday (`intraday`) | `--batch intraday` | intraday | `args.batch=="intraday"` | `main._run_batch_intraday` -> `pipeline/batch/intraday.py` (runs morning first if not completed today) |
    | Evening (`evening`) | `--batch evening` | evening | `args.batch=="evening" or args.validate` | `main._run_batch_evening` -> `pipeline/batch/evening.py` (also morning-first) |
    | Full Daily (`daily`) | `--daily --force-all` | daily | `args.daily` | `_run_batch_morning(force_all=True)` (note: `--daily` is routed through the morning batch; `--force-all` bypasses the event cadence) |
    | Weekly Analysis (`weekly`) | `--weekly-analysis` | weekly | `args.weekly_analysis` | `portfolio_agent.tools.validation_engine.weekly_pattern_analysis()` |
    Flags that the page maps/recognises but has NO button for: `--daily` (label daily), `--daily-fundamentals` -> `_run_daily_fundamentals_only`, `--daily-research` -> `_run_daily_research_only`, `--daily-news` -> `_run_daily_news`, `--validate`/validation job (log suffix `_validation`, handled by `_run_batch_evening`). Section 7 R19's enum list (morning, intraday, evening, daily, daily_force_all, fundamentals, research, news, weekly) is consistent; `daily` vs `daily_force_all` is not distinguishable in the UI (`--daily` alone has no button). Only one job may run at a time per browser session (other buttons `disabled=is_other_running`).
  - `unsafe_allow_html=True` x12 (lines 73, 654, 735, 801, 928, 920/927 sidebar, 1027, 1050, 1102, 1133, 1337). Log text IS escaped (`& < >` replaced, lines 1099 and 1334) so raw logs are safe. **XSS-relevant unescaped:** checkpoint card (1124-1133) interpolates `phase.title()`, `", ".join(pending[:10])` (ticker strings from the checkpoint JSON) and `pd_data.get("error","")[:120]` (exception text written by the pipeline, may contain provider/web text) unescaped; progress bars (801) interpolate `p['ticker']`, `p['note']` (note comes from `pipeline_phase_progress.note` and from log regex captures like `m.group(1)[:160]`) unescaped, so a crafted log line/DB note renders HTML; `_sched_card` interpolates static strings and `_cadence_text()` (engine settings DB) unescaped. Others are static or numeric.
- **Caching:** no `st.cache_*`. Session keys: `active_pid, active_log, active_job, active_run_id, hist_sel` (selectbox) plus widget keys. Auto-refresh loop: `time.sleep(3); st.rerun()` while a job is alive (line 1347; blocks the script thread for 3 s per cycle). Every rerun re-reads and re-parses ALL log files (`_scan_logs`) and 40 DB runs.
- **Proposed API endpoint(s):** section 7 `GET/POST /admin/jobs`, `GET /admin/jobs/{id}`, `GET /admin/jobs/{id}/log` (SSE) map as follows: POST body `{kind: morning|intraday|evening|daily|daily_force_all|fundamentals|research|news|weekly}` (enum only; runner calls the Python functions above, no argv from input; no caffeinate in containers); GET list = `recent_runs` + `last_run_per_job_type` (also covers the cards); GET detail = `load_run` (run + phases from `pipeline_phase_progress`, replaces log parsing); log SSE streams `logs/<job.log_file basename>` resolved from the job row only and verified under `logs/` (R20; today's page trusts the DB `log_file` path with no containment check). Adjustments needed (not in section 7): `POST /admin/jobs/{id}/cancel` (Stop button, replaces `os.kill(session pid)`), `GET /admin/jobs/checkpoint` (or embed in job detail; reads `data/batch_checkpoint.json`), `GET /admin/jobs/schedule` (cards: static schedule + `get_engine_settings().horizon_cadence`), and metrics-by-date for the evening summary (fold into list response). Single-flight/duplicate guard server-side (jobs table + `claim_job` lease), and an audit row (who/when/kind) which does not exist today.
- **Findings:**
  - Admin gate is UI-level (`current_user().is_admin`), must become `investor_service.require_admin(ctx)` via a FastAPI dependency.
  - No audit of who triggered a job; env `PIPELINE_TRIGGER=web` only.
  - Process is a child of the Streamlit server: dies/orphans on server restart; PID-only tracking; fd leak of the log file handle; full environment inherited; `python` from PATH.
  - Duplicate prevention is per browser session only.
  - Path trust: `log_file` from `pipeline_runs` is read without containment (`Path(log_f).exists()` then `read_text`); the DB is pipeline-written so risk is low, but R20 requires verification.
  - `_scan_logs` legacy path reads and parses every log on each rerun; replace with DB-only history in the API (legacy logs without DB rows can be a one-time import).
  - `_db_status_label` can show "Completed" for a DB row still marked `running` by finding the done-marker in the log (log wins over DB); API should reconcile once in the worker.

### web/pages/1_📊_Database.py — admin pipeline-output browser (7 tabs, AgGrid)
- **Access:** Admin. `require_login()` then `current_user().is_admin` else `st.error("Admin only."); st.stop()` (lines 40-42). Also `dbv.db_exists()` check. API gate must be `require_admin(ctx)`; database_view.py docstring says the same.
- **Reads (all via `portfolio_agent.services.views.database_view as dbv`, fixed named queries, no owner argument anywhere):**
  - Header counts: `dbv.count_rows(view, date_from, date_to)` for `fundamentals, news, research, predictions, holdings, validation_metrics` (lines 214-219); date list: `dbv.available_dates()` (line 49).
  - Tab 1 Fundamentals: `dbv.fundamentals_rows(date_from, date_to)`.
  - Tab 2 News: `dbv.news_rows(date_from, date_to)`.
  - Tab 3 Research: `dbv.research_rows(date_from, date_to)`.
  - Tab 4 Predictions: `dbv.prediction_rows(date_from, date_to)`.
  - Tab 5 Holdings: `dbv.holdings_rows(date_from, date_to)`.
  - Tab 6 Validation: `dbv.evaluated_prediction_rows(val_from, val_to, tier)` with `tier` from `dbv.MODEL_TIERS` ("All models" | "Higher reasoning" | "Lower reasoning"); date scope "All time" = 2000-01-01..today or sidebar range.
  - Tab 7 Events: `dbv.trigger_events(500)` and `dbv.trigger_breakdown_7d()`.
- **Writes:** none. No audit of admin reads.
- **Direct SQL / file I/O:** none in this file (grep clean). No file I/O. SQL lives in database_view.py.
- **Subprocess / uploads / unsafe_allow_html:** no subprocess/uploads. `unsafe_allow_html=True` x13 plus `AgGrid(..., allow_unsafe_jscode=True)` (static `valueFormatter` strings only; no cell renderers, so cell values render as text). **XSS-relevant unescaped DB/LLM text:** `_detail_card` (line 171) interpolates every value raw: tab 5 `account_name`, `account_type`, `broker`, `sector` (user-imported holdings text from any owner), `description` in `section_title(badge_text=...)`; tab 3 `consensus`, `rec_trend`; tab 4 `prediction`, `model_name`, `previous_prediction`, trigger text; tab 6 `model_name`, `predicted_direction`, `actual_direction`, `outcome`. Tab 2 (line 427-446): `sent` (LLM sentiment), `row['source']`, `row['impacted_tickers']`, `model_name`, `model_provider` in unsafe markdown. Tab 4 panel verdicts `panel[k]` (LLM text) in unsafe markdown (line 689). Strengths/risks/highlights/summary/reasoning/headlines use plain `st.markdown` (no raw HTML; Markdown links/images still render). Stored XSS reachable by any user who can get text into holdings import fields or model output, executed in the admin's session.
- **Caching:** none (`st.cache_*` not used; every rerun re-queries all seven tabs because `st.tabs` executes all bodies). Session keys: `db_date_from`, `db_date_to`, `db_date_range`, `val_model_tier_sel`, `val_date_scope_sel`, AgGrid keys `fund_grid, news_grid, res_grid, pred_grid, hold_grid, val_grid, events_grid`. No Queue/Thread.
- **Proposed API endpoint(s):** `GET /admin/database/{named_view}` (section 7), one fixed read-only view name per tab, query params limited to `date_from`, `date_to` (validated ISO dates), `model_tier` (closed enum), `limit`, cursor (R16: paginate; `holdings`/`predictions`/`news` can exceed 200 rows over "All time"). Concretely:
  - `fundamentals` -> `database_view.fundamentals_rows`
  - `news` -> `news_rows`
  - `research` -> `research_rows`
  - `predictions` -> `prediction_rows`
  - `holdings` -> `holdings_rows`
  - `validation` -> `evaluated_prediction_rows` (`model_tier`)
  - `trigger-events` -> `trigger_events` (limit <= 500)
  - `trigger-breakdown-7d` -> `trigger_breakdown_7d`
  - plus `GET /admin/database/counts?date_from&date_to` -> `count_rows` x6 and `GET /admin/database/dates` -> `available_dates`. These two are needed by the page header/sidebar and are not named in section 7 (adjustment). Response models with `extra="forbid"`, mask account numbers if any appear (holdings rows have `account_name` only), no pandas in responses.
- **Findings:**
  - Cross-owner by design, tabs and why:
    - **Holdings (tab 5): ALL owners' holdings rows**, `SELECT ... FROM holdings WHERE DATE(as_of_date) BETWEEN ? AND ?` with no owner/portfolio filter; columns include `account_name`, `account_type`, `broker`, shares, cost basis, value. The totals (Portfolio Value, Cost Basis, Gain/Loss) sum across all owners. This is the main privacy-sensitive tab; admin-only gate is mandatory and arguably should be redacted (R15 account masking) or audited.
    - **Predictions (tab 4): `prediction_rows` has no `scope`, `owner_scope` or `prediction_role` filter**, so it includes other users' PRIVATE chat forecasts (full `reasoning`, `panel_summary`) and challenger shadow rows. Same for the header count `predictions`.
    - **Validation (tab 6): `evaluated_prediction_rows` likewise reads every evaluated prediction incl. private ones and challenger rows.**
    - Trigger breakdown (tab 7) counts all predictions by trigger type (includes private rows).
    - Fundamentals, News, Research, Trigger events: shared market data (not owner-scoped by nature).
    - Counts for `validation_metrics` read `metrics_rolling` (system-wide).
  - No SQL accepted from the client: `count_rows` takes a view NAME checked against `_COUNT_SPECS` (closed dict; table/date column interpolated from the dict only), `_tier_sql` rejects tiers outside `MODEL_TIERS`; dates and limit are bound parameters (`limit` clamped to 1-500). OK for R21.
  - Date strings come from `st.date_input` (not validated again server-side in dbv; the API must validate ISO dates).
  - `available_dates()` and every row query swallow errors to empty lists in some paths and raise in others (rows functions raise; page shows `Query error: {exc}`, which can leak SQL/path text; API must map to problem+json without details).
  - Page also offers `st.switch_page("pages/4_🤖_Chat.py")` (navigation only).

### portfolio_agent/services/views/chat_tool_data.py — DB-backed chat tool bodies (moved out of web)
- **Access:** Member (called from chat tools; owner passed by caller). Not a service with its own auth check.
- **Reads:**
  - `_chat_tool_get_prediction_accuracy(ticker, owner)`: `predictions` evaluated rows for ticker, `not_challenger_sql()` AND `_visible_sql(owner)` (shared_market OR the owner's own private/legacy rows `owner_scope = user:<owner>`; owner None -> shared only).
  - `undervalued_candidates(min_upside_pct, owner)`: latest BUY/STRONG_BUY predictions with `pt_mean/pt_current_price` upside; same visibility predicate.
  - `_chat_tool_get_portfolio_summary(owner)`: `holdings_db.get_portfolio_by_owner(owner)` -> `SELECT ... FROM holdings WHERE portfolio_id = ? GROUP BY ticker`; latest non-challenger predictions per held ticker (NOT visibility-filtered: `predictions p JOIN ... WHERE ticker IN (...) AND not_challenger`, so a held ticker's latest row may be another user's private forecast); `portfolio_price_history` for day change, with a live yfinance fallback.
  - `_chat_tool_get_predictions_summary(segment, recommendation, owner)`: latest predictions (limit 30) under the visibility predicate; segment "portfolio" uses `holdings_db.get_portfolio_tickers(portfolio_id=...)`; "opportunities" filters `trigger_type='trending_opportunity'`.
  - `_chat_tool_get_portfolio_sector_allocation(owner)`: holdings by `portfolio_id`, `universe_db.get_sectors`.
  - `_chat_tool_get_portfolio_risk_flags(ticker, owner)`: `risk_flags_db.get_flags_for_ticker(ticker, owner or SHARED_OWNER)`, `get_active_flags(owner or SHARED_OWNER, None)`, holdings tickers by `portfolio_id`.
  - Opens connections with `tools.db.open_connection(db_path)` where `db_path` is `tools.db.DB_PATH` read at call time.
- **Writes:** none. Side effects: `not_challenger_sql()` calls `prediction_db.ensure_schema()` (CREATE/ALTER on the `predictions` table if the column is missing, i.e. read-time DDL) and `open_connection` sets `PRAGMA journal_mode=WAL`.
- **Direct SQL / file I/O:** SQL: yes (all above; `predictions`, `holdings`, `portfolio_price_history`; parameterised, owner/ticker bound, f-string only for fixed fragments). File: only the SQLite DB file (`db_path.exists()` checks).
- **Subprocess / uploads / unsafe_allow_html:** none (live `yfinance` network fallback for day change).
- **Caching:** none.
- **Proposed API endpoint(s):** internal to chat. Equivalent REST reads already planned: `GET /holdings`, `GET /predictions`, `GET /attention`.
- **Findings:**
  - Owner semantics: `owner=None` yields the legacy unscoped global read (`_resolve_portfolio_id` returns `(None, False)` -> `holdings` read with no WHERE, i.e. ALL owners' holdings). A real chat always passes `ctx.actor`; make `owner` required in the API-side signature (or raise) so this can never happen by omission. `scoped=True` with no portfolio -> empty (correct).
  - Prediction visibility leak: in `_chat_tool_get_portfolio_summary` the per-ticker "apex" recommendation subquery does not apply `_visible_sql`, so it can surface another user's private forecast for a held ticker (recommendation/confidence/composite only).
  - `segment == "portfolio"` with an owner who has a portfolio but zero tickers falls through with no segment clause (returns all visible predictions); `get_portfolio_risk_flags` with an empty `holding_tickers` set returns all active flags for the owner/shared owner (`not holding_tickers or ...`).
  - Raw exception text is returned to the model in `note` ("DB query failed: ...").

### portfolio_agent/services/views/chat_context_view.py — ticker allow-list and recent-news reads for chat
- **Access:** Member (shared market data; no owner argument).
- **Reads:** `fundamentals_tickers()`: `SELECT DISTINCT ticker FROM fundamentals`; `recent_ticker_news(ticker, days=7)`: `news_daily_update` rows (`row_type='ticker'`, date >= cutoff) with headlines, sentiment, themes. Both via `tools.db.db_conn()`.
- **Writes:** none.
- **Direct SQL / file I/O:** SQL as above (parameterised); DB file only.
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none here (the page caches `_known_tickers` for 300 s).
- **Proposed API endpoint(s):** internal (ticker extraction and the SSE `plan` event).
- **Findings:** shared data only, nothing owner-scoped; `recent_ticker_news` raises on DB failure by design (the plan builder turns it into "DB unavailable -- live agent will run").

### portfolio_agent/services/views/database_view.py — fixed named read-only queries for the admin Database page
- **Access:** Admin (docstring: callers must gate behind an admin check; no check inside the module).
- **Reads (function -> table):** `db_exists`, `available_dates` (DISTINCT dates from fundamentals, news_daily_update, research, predictions, holdings, metrics_rolling), `count_rows(view, from, to)` (closed `_COUNT_SPECS`: fundamentals, news, research, predictions, holdings, validation_metrics->metrics_rolling), `fundamentals_rows`, `news_rows` (PRAGMA table_info to adapt to a missing model column), `research_rows`, `prediction_rows`, `holdings_rows`, `evaluated_prediction_rows(from, to, tier)`, `trigger_events(limit<=500)` (PRAGMA table_info check, returns None if table missing), `trigger_breakdown_7d`.
- **Writes:** none.
- **Direct SQL / file I/O:** SQL: yes, all parameterised; f-strings only interpolate fixed dict values (`table`, `date_col`, `extra` from `_COUNT_SPECS`) and `_tier_sql` output. `PRAGMA table_info` reads. DB file only.
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none.
- **Proposed API endpoint(s):** `GET /admin/database/{named_view}` family (list under Database.py); each function is one named view; keep signatures (date_from, date_to, tier, limit) with validation in the Pydantic query model.
- **Findings:**
  - Reads ALL owners by design: `holdings_rows` (explicit docstring), `prediction_rows`, `evaluated_prediction_rows`, `trigger_breakdown_7d` include private scope and challenger rows (no `scope`/`owner_scope`/`prediction_role` predicates). Row-returning functions have no LIMIT (except `trigger_events`): over "All time" they return everything; add pagination (R16).
  - Exceptions propagate from the row functions (page shows them); `count_rows`/`available_dates` swallow errors (return 0 / [today]).
  - No admin enforcement inside; Phase 5 must put `require_admin(ctx)` on the route.

### portfolio_agent/services/views/pipeline_runs_view.py — pipeline run history reads for the admin Schedule page
- **Access:** Admin (docstring: callers admin-only; no check inside).
- **Reads:** `load_run(run_id)` -> `pipeline_runs` row + `pipeline_phase_progress` rows; `recent_runs(limit<=200)` -> `pipeline_runs ORDER BY started_at DESC` with phases per run (N+1 query); `last_run_per_job_type()` -> latest row per `job_type`; `metrics_prediction_counts_by_date()` -> `metrics_rolling` (90-day lookback, latest `bucket_edges_version`). All via `tools.db.db_conn()`.
- **Writes:** none.
- **Direct SQL / file I/O:** SQL as above (parameterised); DB file only. No log files touched here (the page reads logs).
- **Subprocess / uploads / unsafe_allow_html:** none.
- **Caching:** none.
- **Proposed API endpoint(s):** `GET /admin/jobs` (recent_runs + last_run_per_job_type), `GET /admin/jobs/{id}` (load_run). Run ids are strings (`<YYYYMMDD_HHMMSS>_<label>`), so `{id}` must be validated against a strict pattern and treated as an opaque lookup key (parameterised already). Returns full `SELECT *` rows today, including `pid`, `log_file` (absolute server path), `trigger_source`: strip `log_file`/`pid` from API responses (R17: no file paths in responses) and expose a log resource instead.
- **Findings:** shared system data (not owner-scoped); read functions swallow all exceptions into empty results (hides DB failures from the admin); `last_run_per_job_type` returns `job_type, started_at, finished_at, status` only, but the Schedule card code does `lr.get("log_file")` on it (line 978), which is therefore always `""` (so the card's status falls back to the DB `status` string).

---

## Items for the integrator (open questions found while reading)

1. `rendering.get_prediction_history(ticker, limit=6)` and `_build_plan.get_latest_prediction(ticker)` pass no `scopes`/owner filter: verify defaults in `prediction_db` do not return other owners' private rows.
2. `chat_tool_data._chat_tool_get_portfolio_summary` "apex" per-ticker lookup is not visibility-filtered (private forecast leak, low volume).
3. `evaluate_and_record_clearance` on every chat render is a write-on-read; also fires for history replay.
4. `fill_data_gaps` writes shared tables per member request; needs worker + budget.
5. No LLM daily accounting exists; messages uncapped; no rate limit.
6. Database page: Holdings, Predictions, Validation tabs expose cross-owner and private-scope data; decide on redaction/audit for the admin API.
7. Unescaped HTML interpolation of DB/LLM/web text (Chat status log, prediction card, plan card, Database detail cards, Schedule checkpoint and phase notes) is a stored-XSS class that the React rewrite must not reproduce.
8. Schedule: no audit of which admin launched a job, session-local PID tracking, DB-supplied `log_file` path trusted, `python` from PATH, fd leak, child shares the web server's process group.
