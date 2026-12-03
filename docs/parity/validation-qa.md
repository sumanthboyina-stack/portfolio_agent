# Parity: Validation QA (`web/pages/11_🔬_Validation_QA.py`) -> `web-react/src/pages/validationqa/`  (admin only)

Endpoints (all new, read-only, admin only; `api/routers/admin_ops.py`, `api/schemas/admin_ops.py`, `portfolio_agent/services/views/admin_ops_view.py`):
`/admin/validation-qa/{meta,trends,calibration,postmortems,versions,roles,instrument-types}`; the Outcomes tab uses the existing
`/admin/validation-qa/outcomes`. Filters are closed sets validated server side (tier, segment, roles, lookback 1..3650).
Charts use the `PlotlyChart` wrapper; chart builders are pure functions in `charts.ts`.

## Sidebar filters (now a Filters card)
- [x] Lookback period 30 / 90 / 365 days (default 90)
- [x] Model filter from `/meta` tiers (All models / Higher reasoning / Lower reasoning), with the "All predictions - no model filter applied" caption
- [x] Prediction segment (All / Portfolio / Watchlist / New Opportunities) with the Streamlit hover text
- [x] Prediction roles (Champion + fallback / + Legacy (random model)) with hover text
- [x] Header with system version caption

## Tabs ported
- [x] Metric Trends: horizon filter, rolling window 5 / 10 / 20, show individual predictions, unfiltered aggregate overlay, "Showing N of M" caption; Brier (0.18 / 0.20 / 0.25 lines), Log-loss (coin flip and 0.50 lines), Directional accuracy (60% target), Predicted midpoint vs actual scatter (colour by outcome, size by conviction), Prediction volume by horizon; empty states as Streamlit
- [x] Confidence Calibration: n banner (30 / 100 / 300), Binary Brier band legend, reliability diagram, bucket table, conviction chart (needs 2 buckets), Brier and log-loss histograms
- [x] Post-mortems: active failure patterns, up to 5 reports with summary (Markdown), patterns, suggestions, segment flags, candidate guardrails, "Analyzed N wrong predictions"
- [x] Versions: table, single-version note, "—" for unknown
- [x] Roles: by prediction role table and champion vs challenger head-to-head (the roles selector does not apply here, as in Streamlit)
- [x] Instrument types: by type table and "Against naive baselines" table
- [x] Outcomes (part of "Legacy tiles & outcomes"): outcome breakdown chart and average realized return by recommendation; unknown average draws no bar (Streamlit drew 0)
- [x] Loading and error state on every tab; unknown values show "—"

## Deferred (listed on the page too)
- [ ] Baselines, Ranking detail, Models, FLAT diagnostic: need `build_horizon_reports` over the evaluated set (heavy, price-history based); needs its own endpoint and a decision on caching
- [ ] Calibration (probability table tab): same `build_horizon_reports` dependency
- [ ] Legacy scorecard tiles (the tile grid with tier tooltips): depends on the same reports and the baselines
- [ ] Equity curve: needs price history per ticker
- [ ] Scoring snapshots: tables come from a separate renderer that was not ported
- [ ] Detail-tab horizon radio and the "Price-based baselines" toggle: only used by the deferred tabs
- [ ] Outcomes tab honours only the lookback filter (the endpoint has no tier / segment / roles); the Streamlit tab used all four
- [ ] Metric Trends does not apply the model-tier filter (the Streamlit filter looked for a `model_name` column that the series did not carry, so it never filtered either); the "aggregate is not model-filtered" caption is therefore omitted
- [ ] Section tiles (collapsible `section_tile`): sections are always open
