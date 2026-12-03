# Portfolio page parity (Streamlit `web/pages/5_💼_Portfolio.py` -> `web-react/src/pages/portfolio/`)

Checked = ported and covered by a Vitest or Playwright test, or by the API tests, as noted. Unchecked = not ported (reason given).
Sections are selected with `?section=` (overview | holdings | watchlist | accounts | health), like the Streamlit segmented control.

## Page shell
- [x] Header "Portfolio" + subtitle, five sections Overview / Holdings / Watchlist / Accounts & Imports / Health (index.tsx)
- [x] Only the selected section renders and fetches (index.tsx)
- [x] "Go to section" buttons (Set up accounts, View holdings and allocation, Open accounts and transactions, Manage accounts) (Overview.tsx, Holdings.tsx)
- [x] Flash messages after a write (Flash in parts.tsx; each section)

## Overview (wealth_overview.py)
- [x] Tracked-assets caption, 4 metrics (Tracked assets, Investments, Cash on file, Unrealized gain/loss with % and hints) (Overview.tsx; test)
- [x] "N positions have no current value" warning (Overview.tsx)
- [x] Accounts list (title, broker, Investments, Cash "Not reported", "x of y positions valued"), empty state + Set up accounts (Overview.tsx)
- [x] Financial goals (active only, type, target, "By", empty state, "Manage goals and profile" link to /profile) (Overview.tsx)
- [x] Recent account activity list with green / red / primary amount colours and empty state (Overview.tsx; test)
- [ ] "<year> activity" summary (dividends, deposits, sale proceeds, purchases): no endpoint (needs `ledger_view.activity_overview` exposed); not added in this pass
- [ ] Adding / editing goals here: the Streamlit Overview only links to Profile; goals are edited on the Profile page

## Holdings (page + portfolio_cards.py)
- [x] Scope selector (All accounts (n) + each account, label broker · name (masked)) (Holdings.tsx; e2e)
- [x] Onboarding empty state "Add your portfolio" with Import holdings / Add manually (Holdings.tsx; test)
- [x] Header "My Portfolio · scope", "Holdings last imported", "Quotes as of", "(n missing)", Update holdings, Manage accounts (Holdings.tsx)
- [x] Value summary: Imported securities value, Cash (separate), Unrealized gain/loss (+ % and coverage hint), Positions (Holdings.tsx; test)
- [x] Valued / cash / unavailable-prices / cost-basis-known line, and the statement / last imported / prices-as-of freshness line (Holdings.tsx)
- [ ] "Refresh prices" button: the price refresh is unscoped (all owners) and has no owner-scoped endpoint (docs/security-debt.md: becomes an admin job). Not ported
- [x] Holdings table: search (ticker / description / account), group by account with per-account value and count, compact mode, column picker, type and asset-class filters, sortable columns (Holdings.tsx)
- [ ] Type / asset class filters are single-select (Streamlit was multi-select)
- [ ] "Leverage" column: not in the holdings API model
- [x] Totals line: Value (n of m valued), Cost (n with cost basis), Unrealized $ and % only over rows with both (Holdings.tsx; same rules as the Streamlit page)
- [x] Unknown values are "—", never 0 (Holdings.tsx; test "shows unknown values as a dash")
- [x] Select a row -> edit shares / avg cost; save sends If-Match (row version) + X-CSRF-Token (Holdings.tsx EditPosition; test)
- [x] Remove position with explicit confirm (EditPosition; test)
- [x] 409 / 412 -> "This changed since you loaded it — reload", and the data refetches (usePfMutation invalidates on settle; test)
- [x] Add a position dialog (existing account or "Create new account…", ticker, shares, avg cost), duplicate -> clear message (AddPosition.tsx; test, e2e)
- [x] Update holdings dialog = the shared import flow (Imports.tsx)
- [x] Section tiles: My Holdings, Holdings, Sector Allocation, Performance as cards (always expanded; not collapsible)
- [ ] Rebalance scenario ("Generate scenario", recommended allocation, reduce list, impact): needs the portfolio optimiser exposed as an endpoint plus a staleness key; not added
- [x] Sector allocation donut + table (Sector / Asset class / Instrument type radio, Unknown / Unclassified notes, unvalued count) (Charts.tsx AllocationCard)
- [x] Performance: security type radio, period 1M/3M/6M/1Y/All, views Value / Unrealized gain/loss / Recorded value change / Investment return, window line, return metric and notes (Charts.tsx; NEW endpoint `GET /portfolio/trend`)
- [x] "No price history for this scope yet" info and "No history rows match this filter" (Charts.tsx)
- [ ] Value ($) as stacked per-position bars with funds hatched and the legend expander: the SPA draws the total value as a line instead (the endpoint returns no per-ticker series)
- [ ] "Recorded value change" per-ticker lines (hidden until clicked) and the index overlays
- [ ] Benchmark comparison metrics (S&P 500, Nasdaq, Dow, Vs. S&P 500) and "Benchmark dates": needs live market data; a GET must not call the network (security-debt.md, finding 17). The metric shows "—" with a hint
- [ ] History coverage line, "Repair legacy history", "Estimate missing history": unscoped writers (admin job kinds), no owner-scoped endpoint

## Watchlist
- [x] Metrics With Fundamentals / With Predictions, capacity bar "Capacity: n/70 (p%)" (Watchlist.tsx; test)
- [x] Search, "Show tickers missing fundamentals", ticker tiles with company name and the three status dots + hover titles (Watchlist.tsx)
- [x] Remove ticker, Add Ticker tile (comma-separated, warning / "All tickers already in watchlist." / "Added: …") (Watchlist.tsx)
- [x] Empty-filter info message (Watchlist.tsx; test)
- [ ] "Did you mean" company-name suggestions: no company search endpoint; typing a company name instead of a ticker is rejected by the API

## Accounts & Imports (accounts_panel.py)
- [x] Account cards: name, masked number, broker, type + tax treatment, plan line (plan, provider, statement date, vested, loan), securities value (x of y valued), cash or "cash unknown", prices-as-of range (Accounts.tsx; test)
- [x] Edit account: name, type, retirement details (plan, provider, vested, loan) for 401K / ROTH_401K / 403B / 457B; sends If-Match (Accounts.tsx EditAccount)
- [x] Archive (If-Match), Archived accounts list with Restore (Accounts.tsx; test for archive)
- [x] Delete account permanently with the explicit warning confirm; 412 -> reload message (Accounts.tsx; test)
- [ ] "Last imported" per account and the "Needs next statement" note for statement-priced funds: not in the account / holding models
- [ ] "Unvested (left out of Health)" in the plan line: needs per-holding vested value (not in the API)
- [x] "What each holding is" table (ticker, name, type, asset class) read-only (Accounts.tsx)
- [ ] Classification override (type, asset class, leverage, proxy ticker): `instruments` is a shared table; an owner's override would change every owner's classification (security-debt.md, product decision pending). Not exposed
- [x] Price for a fund with no ticker (CIT:) via Edit on the holdings table (PATCH /positions/{id}/price with If-Match) (Holdings.tsx)
- [ ] "Add a fund with no ticker (401k)" and the manual fund breakdown form: no endpoints (synthetic instruments are shared)
- [x] Import holdings (Broker, CSV / Excel / PDF upload, name unnumbered accounts, preview with add / update / remove / unchanged counts and per-account changes, ledger-managed accounts compared not applied, Confirm & import, Start over) (Imports.tsx; test, e2e)
- [ ] Statement imports: per-account "Import into" mapping, funds-with-no-ticker choices, "Look up possible tickers"; the API accepts `account_map` / `funds` but the UI only sends labels and `remove_missing`
- [x] Add a position manually (AddPosition.tsx)
- [ ] Import history table: `import_runs` has no owner column, so there is no owner-scoped read (security-debt.md)

## Ledger (ledger_panel.py)
- [x] Account picker, Ledger / Snapshot / Paper / Lots / Since badges (Ledger.tsx)
- [x] Transactions: filters (type, ticker, date range, show voided), struck-through voided rows, notes (voids #, voided by #, contribution source), clearance badges, load more (Ledger.tsx)
- [x] Void with required reason + explicit confirm (Ledger.tsx)
- [x] Add transaction: Buy, Sell (lot method), Deposit (money source), Withdrawal, Dividend, Interest, Fee; realized-gain and "no pre-clearance approval" messages (Ledger.tsx)
- [ ] Add transaction types Employer match and Split: no endpoints
- [x] Open lots table with "unknown" basis (Ledger.tsx)
- [ ] Realized gains by year, ledger summary line (cash, realized gain), clearance count badges: no endpoints
- [ ] Activity tab, Reconcile tab, Export CSVs, "Save past activity as history" and Remove saved history, Switch to ledger / back to snapshot: no endpoints for these (history import endpoints exist but the UI is not built)
- [x] CSV import: suggest columns -> map -> preview (new / duplicate / skipped / invalid, row table, dry-run error) -> import (Ledger.tsx; multipart helper upload.ts)
- [x] Lot method setting (PATCH /accounts/{id}/lot-method with If-Match) (Ledger.tsx)

## Health (portfolio_health.py)
- [x] Four status counts, "no single overall score" caption, profile line (Health.tsx)
- [x] Scope selector, count chips with hover explanations, checks sorted ACTION > WATCH > UNKNOWN > GOOD, disclaimer, "no portfolio yet" empty state (Health.tsx)
- [ ] "What changed" tile (since last snapshot / ~30 days), unvested-employer-money caption, per-check Details (notes, metrics JSON): `/health-card` returns checks without these

## Cross-cutting
- [x] Loading / error / empty states for every query (each section; tests)
- [x] Account numbers only masked (`account_masked`); no raw number anywhere in the page (test + e2e assert)
- [x] No localStorage / sessionStorage, no innerHTML, no owner ids sent (lint + e2e assert)
- [x] Uploads send X-CSRF-Token with credentials (upload.ts; test). Shared-file need: move the helper into src/api/client.ts as `api.upload`
