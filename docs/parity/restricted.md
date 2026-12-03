# Parity: Restricted List (web/pages/8_Restricted_List.py -> web-react/src/pages/restricted/)

## My Restricted Tickers (every member, personal list)
- [x] Page title "Restricted List Manager" (index.tsx)
- [x] Section "My Restricted Tickers" with badge "N blocked" in the danger colour (MyRestricted)
- [x] Caption: blocked from new recommendations for YOU, checked by the clearance agent, each member keeps their own list
- [x] Row per entry: bold ticker, reason or "—" (unknown stays an em dash)
- [x] Remove button per row (explicit two-step confirm "Remove X? Yes, remove / Cancel", an addition: destructive actions must confirm)
- [x] Success "Removed X from your restricted list."
- [x] Empty state "No tickers currently restricted."
- [x] Add form: Ticker (placeholder XYZ), Reason (placeholder "Reason for restriction…"), Add button; ticker upper-cased, blank reason sent as null
- [x] Success "Added X to your restricted list."
- [x] Warning "Enter a ticker." for a blank ticker; an extra client check for characters the API refuses
- [x] Loading, error and 409/412 ("This changed since you loaded it — reload") states for the query and both writes (ErrorNotice)
- [x] Endpoints: GET/POST /restricted, DELETE /restricted/{ticker} (owner from the session only; unversioned by design, see security-debt)

## Pipeline Skip (admin-only shared config)
- [x] Rendered only when useAuth().isAdmin; members never request /admin/pipeline-skip (unit test + Playwright); the API answers 403 to a member regardless
- [x] Section "Pipeline Skip" with badge "N tickers", caption about silently skipped phases and `all`
- [x] Row: ticker, phases joined by ", " or "—", reason or "—", Remove with confirm
- [x] Empty state "No tickers currently skipped in the pipeline."
- [x] Add form: ticker (placeholder IVV), phase choices news / research / fundamentals / all, reason (placeholder "Reason for skipping…")
- [x] Warnings "Enter a ticker." and "Select at least one phase."; successes "Added X to pipeline skip list." / "Removed X from pipeline skip list."
- [x] Endpoints: GET /admin/pipeline-skip, PUT /admin/pipeline-skip/{ticker}, DELETE /admin/pipeline-skip/{ticker}

## Not ported / differences
- [ ] Streamlit's sidebar caption "Restricted List": the SPA has no sidebar
- [ ] The nav entry is `adminOnly` in nav.ts (shared file, not mine) although the page is for every member: see the phase report
- [ ] Phases are checkboxes, not a multiselect dropdown (same choices)
