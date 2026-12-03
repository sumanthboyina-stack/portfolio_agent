# Parity: Chat (`web/pages/4_🤖_Chat.py`) -> `web-react/src/pages/chat/`

Endpoints: `GET/POST/DELETE /chat/sessions`, `GET /chat/sessions/{id}/messages`, `POST /chat/sessions/{id}/messages` (SSE), `GET /attention`,
`GET /chat/ticker-context/{ticker}` (new: `api/routers/chat_context.py`, view `portfolio_agent/services/views/chat_ticker_context_view.py`).

**Not exercised: no real LLM stream.** Every test (Vitest and Playwright) feeds a fixture or a `page.route` stub for the message POST. The real
`api/chat_service.py` generator was never driven end to end from this page, so token streaming, plan and prediction events from a live model are
unverified here.

## Sessions
- [x] Conversation list grouped by date (Today / Yesterday / ... via `groupSessions`), newest first (index.tsx)
- [x] New conversation button; delete per conversation with an accessible label (index.tsx `newChat`, `removeSession`)
- [x] Deleting the open conversation returns to `/chat`
- [x] Unknown or malformed session id in the URL is ignored (regex check) instead of being requested
- [x] Loading, empty and error states for the sessions and messages queries

## Messages and send box
- [x] Message history with user / assistant bubbles; assistant text through `Markdown` (DOMPurify), never raw HTML (index.tsx, `Markdown`)
- [x] Stored prediction messages render the prediction card
- [x] Hero with Stock Analysis / Financial Chat prompt buttons when the conversation is empty
- [x] Attention nudges ("needs attention") as one-click prompts, from `/attention`
- [x] Send box: 4000 character cap (`maxLength`) and a live "n / 4000" counter; Enter sends, Shift+Enter is a newline; disabled while streaming
- [x] A failed send puts the typed text back in the box

## Streaming
- [x] Incremental SSE parser (CRLF / LF / CR, chunk boundaries, comments, multi-line data) (stream.ts `SseParser`), unit tested at 1-character chunks
- [x] Steps log ("Fetching data...") with tool / result / warn / info icons (index.tsx `StepLog`)
- [x] Answer streams token by token; a `reset` token clears the partial answer (turn.ts `applyEvent`)
- [x] Plan card (ticker, sources with Live / Stored, gaps, weights, regime) (ChatCards.tsx `PlanCard`)
- [x] Prediction card (recommendation pill, horizons, targets, reasoning as Markdown) (ChatCards.tsx `PredictionCard`)
- [x] After a predict turn: "TICKER: prediction saved (N horizons)" and "changed from X" notices
- [x] Policy / compliance panel beside a prediction (permission alert, fit caption, your position) via the new ticker-context endpoint, read-only (the Streamlit page wrote a policy decision while rendering; this does not)
- [x] Abort when the user switches or leaves the conversation (AbortController); no auto-retry of the POST (stream.ts, tested)
- [x] The POST goes through one documented `fetch` in stream.ts (needed for a streaming body); CSRF header and credentials are set there; 401 redirects to login
- [x] 409 (conversation full / a reply in progress) shows the server's reason; 429 shows "Try again in ..." from Retry-After and the daily-budget text

## Not ported
- [ ] Price chart and prediction-history expander under a fresh prediction card: no endpoint exposes them to this page
- [ ] Trade plan and sizing block, and the owner-plan form under a prediction: no endpoint; needs a decision on where trade sizing lives
- [ ] `route.suggest` hint for a bare ticker ("did you mean to analyse?"): the router result is not in the stream
- [ ] Company name in the ticker label (needs a lookup per ticker; the label shows the ticker only)
- [ ] Mid-stream recovery if the tab is closed: the turn is stored server side when it completes, but the page does not resume a turn in progress
