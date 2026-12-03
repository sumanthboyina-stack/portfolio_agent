# Parity: Predictions (`web/pages/7_Predictions.py`, `web/components/predictions_*.py`) -> `web-react/src/pages/predictions/`

Endpoints (all new, `api/routers/predictions_page.py`, logic in `portfolio_agent/services/views/predictions_board_view.py`):
`GET /predictions-board`, `/predictions-board/{ticker}`, `/predictions-board/{ticker}/prices`. The page needs trigger type, edge, probabilities, price
targets and the viewer's holdings+watchlist scoping, none of which `/predictions` returns. Shared forecasts plus the viewer's OWN private forecasts only.

## Controls
- [x] Prediction date (defaults to the latest date with predictions; max = max(latest, today)) (index.tsx)
- [x] Horizon All / 5d / 21d / 63d
- [x] Trigger All / scheduled / event
- [x] Min Conviction Score slider 0–10 step 0.5 (debounced)
- [x] Hide low-edge segments (accuracy < 52% with n >= 10; unknown edge is kept)
- [x] Refresh button
- [x] Filter state lives in the URL query string (shareable), not in browser storage

## System strip / sections
- [x] Strip: availability dot + text, last run, predictions today, version, coverage n/total, matured, 5d Brier (index.tsx `SystemStrip`)
- [x] Action Items: STRONG BUY / STRONG SELL with conviction >= 7, grouped, cards with horizon chip, confidence, composite, predicted range, conviction meter, prediction + rec badges, personal badges, View Details (Board.tsx)
- [x] "No high-conviction STRONG BUY or STRONG SELL signals for this date." empty state
- [x] All Portfolio Predictions accordion by recommendation (count = distinct tickers; STRONG BUY / BUY / STRONG SELL open), single-horizon and multi-horizon cards, pattern line, driver scores with arrows, probability strip with bullish/flat/bearish chips, upside-to-price-target line, edge indicator
- [x] Personal badges: your chat forecast, held · weight, restricted (reason on hover), blackout, needs pre-clearance
- [x] "No predictions to display for the selected filters." empty state
- [x] Trending-discovery caption and "New opportunities, ranked against your portfolio" link
- [ ] Valuation screen section (DCF screen for every ticker, "look up any ticker"): no API endpoint exists; not ported
- [ ] Valuation tab in the drill-down (`render_valuation_tab`): not ported (no endpoint); the VALUATION agent badge (UNDERVALUED / FAIRLY VALUED / OVERVALUED) is ported
- [ ] Trade plan blocks on cards and in the drill-down (`render_row_plans`: entry / stop / target / time stop / R:R, history replay, custom plan form): not ported (no endpoint)
- [ ] "Database not found" warning: the API answers an empty board instead

## Drill-down (opened by View Details; `?ticker=&ddate=`)
- [x] Title with company name, Close button, "You also have your own chat forecast..." caption (own private horizons are not shown as the primary call)
- [x] Header chips: recommendation, sentiment, horizon, conviction, composite
- [x] Reasoning (plain text) with model / provider / changed-from-previous / previous caption
- [x] Inputs at Prediction Time: four score cards with arrows and details (snapshot scores, price target + upside)
- [x] Price Chart: period 1mo/3mo/6mo/1y (default 6mo), close + SMA20/50/200, volume, RSI(14) with 70/30 lines; "No price history available for X." state
- [x] Return Probability Distribution chart + bullish/flat/bearish chips; "Probability distribution data not available..." state
- [x] Score Radar + Score Breakdown bars (collapsed by default)
- [x] Agent Panel: five verdict cards with score badges, valuation label badge, key debate; "Agent panel summary not available..." state
- [x] Why did it change?: yesterday -> today, per-source contributions, net change, approximate-weights note; "Not enough prediction history yet..." state
- [x] Historical Predictions table (sortable by date); "No prediction history found for X." state
- [x] Edge & Validation Data box (success >= 52%, warning below) and link to Validation; "No validation metrics available..." state
- [x] "No predictions found for X on D." + Clear selection (404 from the API)
- [x] Reasoning, verdicts, key debate and rationale are rendered as text, never HTML (predictions.test.tsx)

## States / security
- [x] Loading, error (ErrorNotice) and empty states for the board, drill-down and price chart
- [x] No owner / user id is ever sent; another member's rows never appear (tests_api two-owner tests + e2e/predictions.spec.ts)
