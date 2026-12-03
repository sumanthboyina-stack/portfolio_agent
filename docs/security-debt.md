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
