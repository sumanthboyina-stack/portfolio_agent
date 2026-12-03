# Parity: Opportunity Engine (web/pages/9_Opportunity_Engine.py -> web-react/src/pages/opportunities/)

## Header
- [x] Title "Opportunity Engine" and the subtitle (index.tsx)
- [x] Link "Predictions for your holdings and watchlist" -> /predictions
- [x] Intro paragraph on APEX-analysed candidates; the explanatory note (reworded to "Two views", see Section 2)

## Section 1: Today's Top Opportunities (GET /opportunities?top_n=10, GET /opportunities/context)
- [x] Empty state "No opportunities scored yet today ..." (info alert)
- [x] Heading, badge "N ranked", watchlist-at-capacity warning "Watchlist is at capacity (70) — remove tickers before promoting more."
- [x] Row: rank "#n", ticker, call pill (BUY green on #F0FDF4, WATCH amber on #FFFBEB, other grey), "score N" coloured like score_color(score/10) (>=70 green, >=50 amber, else red; unknown "—") with the tooltip
- [x] Portfolio fit: "corr 0.46", "Sector before%→after%", "β 1.23" each with its tooltip, " · " separated; "portfolio-fit unavailable" when none (new endpoint /opportunities/context, stored data only)
- [x] "why" text shown as plain text (never HTML)
- [x] History line: "Nx in 30d" and (when first flagged before today) "score +x.xx" coloured green/amber with the composite-score tooltip
- [x] "Watchlist" button -> POST /watchlist; "On list" / "Full" disabled states; success "Added X to watchlist."
- [x] Loading / error / 409 states
- [x] Additions from the API (not in Streamlit): "held · weight%" tag, the pre-clearance note, and a line listing tickers withheld by YOUR compliance rules (restricted list / blackout)
- [ ] "Details" opens an in-page drill-down (Prediction + Valuation tabs). Here it links to /predictions?ticker=X (the Predictions page owns the drill-down); the DCF valuation tab and trade-plan view are not rendered on this page
- [ ] "ticker — Company name" label: no company-name endpoint, tickers only
- [ ] "+x.xx% since <first date>" live price change (price lookups on a GET are forbidden: api-inventory finding 17). The "score change" part of the history line is ported
- [ ] Section tiles are plain cards (not collapsible) on this page

## Section 2: All Analyzed Candidates Today (pre-ranking, Predictions cards)
- [ ] Not ported: it re-renders the Predictions page's action-items / all-predictions cards for the day's trending run; the SPA's Predictions page owns those views

## Section 3: Also Flagged Today (GET /screener?min_score=2)
- [x] Heading, badge "raw quant screener feed", explanatory text
- [x] "No universe data cached yet ..." and "Universe is cached but no screener signals yet ..." states
- [x] "N candidate(s) today · signals as of <date>", "Showing X of Y matching filters."
- [x] Excludes tickers already ranked above and tickers on my watchlist; capped at 20 rows
- [x] Tier filter All / Extended / Broad (with the help tooltip)
- [x] Row: ticker (tooltip), tier badge (tier definition tooltip), "score 4.00" coloured (>=4 green, >=2 amber, else grey) with tooltip, signal chips with the per-tier definitions as tooltips, "—" when none
- [x] Watchlist / Full buttons, success message, "No candidates match these filters ..." empty state
- [x] More pages of signals via "Load more signals"
- [ ] Ranking by conviction (persistence boost + outcome adjustment), the "How conviction is scored" hint, "Min days flagged (30d)" slider, "Since first flagged" filter and the "x% since", "x% avg fwd", "n/30d flagged" meta: the screener endpoint carries none of that data (and the since-% needs live prices). Rows are ordered by today's score
