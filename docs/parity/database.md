# Parity: Database (`web/pages/1_📊_Database.py`) -> `web-react/src/pages/database/`  (admin only)

Endpoints: `GET /admin/database/queries`, `/admin/database/queries/{name}`, `/admin/database/counts`, and new `GET /admin/database/dates`
(`api/routers/admin_ops.py`). Only the named read-only queries are used; there is no SQL box. The API returns raw columns, so headers are
mapped client side (`HEADERS` in index.tsx).

## Header and date range
- [x] Header with subtitle "N fundamentals · N news · N research · N predictions" for the chosen range
- [x] Quick selects Today / 7 days / 30 days / All time (All time starts at the earliest date with data)
- [x] From / To date inputs; a start after the end shows a warning instead of querying
- [x] "N dates with data" note
- [x] "Database not found. Run `python main.py --daily` to initialise it." when the file is missing
- [x] Loading and error states for dates, counts and every table

## Tabs
- [x] Fundamentals / News / Research / Predictions (shared): tab label with row count, lazy load per open tab, Streamlit column labels (Rev Gth %, Net Margin %, FCF ($), D/E, Score, ...), "No <x> between {from} and {to}."
- [x] Validation (evaluated predictions): model tier select (All models / Higher reasoning / Lower reasoning)
- [x] Events: Total Events, Severity 3, Processed %, Unique Tickers tiles (computed from the loaded events) plus the trigger events table and the 7-day trigger breakdown; empty messages as Streamlit
- [x] Holdings: count only with an explanation (raw holdings are every owner's positions, so the API does not expose them)
- [x] Paging with "Load more" (200 rows a page); a text filter over loaded rows; click-to-sort headers
- [x] Cell text is always rendered as text (a cell containing markup shows as literal text); unknown cells show "—"

## Not ported
- [ ] Raw holdings table with portfolio value / cost / gain tiles (Streamlit showed all owners' rows): deliberately not exposed
- [ ] Row-click detail cards (Financials, Broker Data, Scores, Meta, Panel Verdicts, Prediction): the API returns flat rows; would need per-table detail endpoints
- [ ] AgGrid per-column filter row, pinned columns and number formatters ($x.xxB, %): replaced by sort, one text filter and plain values
- [ ] A few header labels for columns the viewer returns under different names (for example Top Strength / Top Risk) fall back to Title Case of the raw column
- [ ] Trigger events and breakdown ignore the date range (the named queries take no date; they return the latest 500 events and the last 7 days)
