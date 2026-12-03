# Parity: Today / Dashboard (`web/app.py`) -> `web-react/src/pages/dashboard/`

Endpoints: `GET /dashboard`, `/dashboard/queue` (new), `/dashboard/macro` (new), `/opportunities`, `/health-card`. Logic of the old `_build_queue` /
`_build_fired_feed` / `_macro` moved to `portfolio_agent/services/views/dashboard_queue_view.py`.

## Command strip
- [x] Imported securities value tile: `$x.xxM` from 1M, else dollars and cents; sub "N of M positions valued · cash excluded · prices as of D" (index.tsx `CommandStrip`, format.ts `fmtVal`)
- [x] Unrealized P&L tile: signed 2-decimal %, green >= 0 / red < 0, "vs $cost cost" (hidden when cost is 0); unknown stays "—"
- [x] Review Queue tile: "N items" = critical + watch, red/amber/green, sub "N critical, M watch" or "nothing urgent"
- [x] New Discoveries tile: count of Opportunity-Engine BUY calls, purple when > 0, sub "N BUY/STRONG_BUY" or "none today"
- [x] Regime tile (HIGH VOL / INVERTED red, RISK-ON green, else amber) with "VIX x.xx"
- [x] Last Run tile: status icon + colour (completed / error / other), start time to the minute, job type title-cased

## What Fired
- [x] Urgency-ranked feed (max 12) with tone dot, "TICKER — Company" label, title, "→ Page" link (index.tsx `Fired`); hidden when empty
- [x] Section is expandable (native `<details open>`)
- [ ] Open/closed state of the section is not remembered between visits (Streamlit kept it in session state; the SPA may not use browser storage)
- [ ] Note (not a regression): like Streamlit, severity-3 *shared* trigger events are listed for tickers the viewer does not hold (market news, no owner data); the weight suffix only appears for held names

## Portfolio Health card
- [x] Counts chips Action / Watch / Unknown / Good with the explanatory hover text (native `title`)
- [x] Up to 3 ACTION checks (title + summary); "Nothing needs action right now." / "...too little data to judge." messages
- [x] "→ Full checkup" link (goes to `/portfolio`; the Portfolio page owner decides the section)
- [x] A failing health query hides the card instead of breaking the page (same as Streamlit's try/except)
- [ ] The per-check coloured status badge (ACTION/WATCH) is not drawn on the compact card rows; only title + summary

## Attention queue
- [x] "N item(s) need a decision, M is/are FYI" header
- [x] "YOUR PORTFOLIO" block with CRITICAL / WATCH / PORTFOLIO · ADD SIGNAL groups, each item an expander (critical open by default), "→ See: Page" link
- [x] "No portfolio alerts today." empty text; "Nothing requires attention today." when the whole queue is empty
- [x] "NEW INVESTMENT OPPORTUNITIES" block: Opportunity Engine BUY items (first open), explanatory empty text
- [x] All queue rules ported 1:1 server-side: unprocessed sev-3 event, SELL/STRONG_SELL, >20% concentration, risk flags, bearish technical momentum, rec changes, <45% 5d accuracy, stale prices, 15–20% concentration, processed sev-3 events, BUY/STRONG_BUY room to add, watchlist BUY (tests_api/test_dashboard_predictions_validation_pages.py)
- [x] Model-written text rendered as text, never HTML (dashboard.test.tsx)

## Side column (sticky)
- [x] System Health: 5d accuracy (colour thresholds 55/45), Brier (0.22/0.25), evaluated count, link to Validation; "No validation data yet."
- [x] New Opportunities · Trending: top 5 with call colour, "/100" score, APEX composite; dashed empty state; link to Opportunity Engine
- [x] Data Freshness rows (News 1d, Research 3d, Fundamentals 7d, Holdings 7d) with icon/colour; missing -> "missing" (never "today")
- [x] Macro Context: regime, 10Y–2Y spread (red when inverted), Fed funds, CPI YoY (3.5/2.5 colours), HY spread in bps; "—" for unknowns
- [ ] The "corr 0.xx" correlation hint under each trending opportunity is not shown: `/opportunities` does not return portfolio-impact correlation
- [ ] Trending opportunities now come from `/opportunities` (judged against the viewer's own book, compliance-withheld names hidden) instead of the unscoped `get_daily_opportunities()` the Streamlit page called; deliberate (owner scoping + compliance)

## States
- [x] Loading, error (ErrorNotice; 409/412 text) and per-section failure (queue / macro / opportunities fail alone) states
- [x] "Database not found" warning when the API reports `no_data`
- [ ] The Streamlit 2-minute / 30-minute / 1-hour `st.cache_data` TTLs are replaced by react-query `staleTime` (1 / 5 / 10 min) plus a 1-hour server-side macro cache
