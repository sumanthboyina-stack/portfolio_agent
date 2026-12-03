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
