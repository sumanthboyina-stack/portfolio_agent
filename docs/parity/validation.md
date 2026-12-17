# Parity: Validation (`web/pages/6_Validation.py`, `validation_grid.py`, `plan_validation_view.py`) -> `web-react/src/pages/validation/`

Endpoints (new, `api/routers/validation_page.py`, logic in `portfolio_agent/services/views/validation_board_view.py`): `GET /validation-board`,
`/validation-board/history` (cursor-paged), `/validation-board/plans`, `/validation-board/cap-banner`, `POST /validation-board/cap-mode` (admin only).
Same numbers as before: `build_scorecards` / `compute_scorecard` / `plan_report`. Portfolio and Watchlist are the viewer's own tickers; an empty list is an empty group.

## Page
- [x] Title "APEX Prediction Validation", system version, link to Validation QA (index.tsx)
- [x] Cap-mode recommendation banner (weeks significant / checked, per-horizon detail) and admin switch (POST; 403 for a member; success message) (Plans.tsx `CapBanner`)
- [ ] The Streamlit page showed "Switch to cap mode" to every member (and errored on click); the SPA shows the button to admins only
- [x] Section switch: Predictions | Plans & Simulation (tabs)

## Predictions section
- [x] Three group blocks: Portfolio / Watchlist / Opportunities, "N forecast dates scored" with "5-Day calls · N tickers · level" (too early to judge / still early / established), hover text, watchlist "forecast weekly and on material news..." note, "no results yet"
- [x] Checks grid: row per horizon x group, column per check, big value + coloured verdict pill, native-title hover text (what it means, likely range, verdict meaning) (Grid.tsx)
- [x] Caption (hover hint, opportunities are market-only, price baselines skipped for long lists)
- [x] Chart 1: average return vs SPY by rating per group, n in the bar text, thin groups (< 30) flagged; "No rated, evaluated predictions at this horizon yet."
- [x] Chart 2: rolling score-vs-result link per group (5-day rolling mean + faint daily dots); "Needs at least 10 stocks scored on the same day."
- [x] Chart horizon = the horizon with the most evidence
- [x] Empty state "No scored predictions yet. They are scored once they mature (5 to 63 trading days after they are made)."
- [x] Prediction history (collapsed, fetched only when opened): Group column, Wrong calls only toggle, all 16 columns with the same formatting (prices, ranges, distribution arrows, bucket, outcome, excess vs SPY) and header hover help, Load more (History.tsx)
- [x] "No evaluated predictions yet." empty state
- [ ] The history caption counts the filtered total ("N of M shown", M = rows matching the toggle); Streamlit's denominator was always the unfiltered total
- [ ] A scorecard that fails to compute shows a generic message per group (Streamlit printed the exception text)

## Plans & Simulation
- [x] Intro text; empty state "No plans have played out yet..."
- [x] Evidence headline (too early = warning, early = info, established = success)
- [x] Checks grid (edge, calibration, doubted calls) with the same verdict rule as the Predictions grid
- [x] Details (collapsed): edge headline, target hit, simulator said, reading + 95% range, reliability chart with error bars, conviction table (hidden below n=10), blended-chance caption (Plans.tsx)
- [ ] `_grid_heatmap` is defined in the Streamlit module but never rendered there, so it was not ported

## States / security
- [x] Loading, error (ErrorNotice; a 409 on the switch says "This changed since you loaded it — reload"), empty states
- [x] Hover text uses the native `title` attribute (cursor:help), as before
- [x] No owner id is sent; another member's group results never appear (tests_api two-owner tests + e2e/validation.spec.ts)
