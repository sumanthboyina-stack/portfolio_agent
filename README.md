# APEX

A personal investment research assistant that runs a structured multi-analyst pipeline on your portfolio holdings and watchlist tickers. It pulls financial data from multiple public sources, runs a four-role AI analyst panel through a weighted deliberation, stores predictions in a local SQLite database, and measures its own accuracy over time.

---

## What it does

- **Daily pipeline** — fetches fundamentals (EDGAR XBRL + 8-K guidance), sell-side research (Finnhub consensus), news (RSS + Finnhub), short interest (FINRA, twice-monthly refresh), and macroeconomic data (FRED) for every ticker in your portfolio and watchlist
- **APEX predictions** — four analyst roles (Fundamental, Research, Macro, News) each score their domain 1–10; a dynamic weight engine blends the scores into a composite recommendation across multiple time horizons (5d, 21d, 63d, 250d)
- **Event-driven triggers** — material news (severity ≥ 3, detected from the news filter log) fires intraday predictions outside the normal batch schedule. Held, watchlist and trending tickers are all scored, so any of them can raise a material-news event; held and watchlist tickers are forecast on a scheduled cadence as well. Earnings, SEC 8-K, rating-change, and macro-event detectors are wired into the pipeline but not yet implemented (they return empty lists today)
- **8-K guidance extraction** — each fundamentals run fetches the latest EX-99.1 exhibit from SEC EDGAR, extracts the forward guidance/outlook section, and passes it into the Fundamental analyst's prompt. LLM outputs a `guidance_direction` (raised / maintained / lowered / withdrawn / none); text and direction are stored in the `fundamentals` table
- **Short interest (FINRA)** — settlement dates are computed deterministically (mid-month + end-of-month, with an 8-business-day publication lag). When new data is due, one paginated FINRA API call fetches the full file; rows are filtered to your ticker universe and stored in `short_interest`. Trend direction and days-to-cover are computed in Python and injected into the Research prompt
- **Prediction history** — every recommendation is written to SQLite with the start price; outcome is evaluated when the horizon matures using actual closing prices
- **Validation layer** — nightly job computes directional accuracy, high/low conviction accuracy, Brier score, and log-loss; results are broken down by horizon, ticker, and model
- **Web app** (React SPA + FastAPI API, see `web-react/` and `api/`) — authenticated browser UI for investment research, portfolio holdings and allocation, investment accounts, transaction ledgers, financial goals, predictions, validation, and recent activity. **Validation** compares Portfolio, Watchlist and Opportunities (tickers APEX found on its own) side by side. **My Wealth** gives an owner-scoped overview of tracked brokerage assets; it is not a complete net-worth statement and does not link goal targets to account balances.

## What it does NOT do

- **No order execution.** The system never connects to a broker, never places trades, and has no access to your brokerage accounts. All output is read-only research.
- **No real-time price feeds.** Prices are fetched from Yahoo Finance on a delayed basis (typically 15–20 minutes during market hours). Intraday precision is not available.
- **No options, derivatives, or alternatives.** Coverage is stocks and funds (ETFs, ETNs, mutual funds, target-date funds). Cash, money-market funds and ticker-less funds are held but never forecast.
- **No tax advice.** The ledger tracks cost basis, tax lots and a SHORT / LONG holding-period flag (and exports realized gains by lot), but the system does not model wash-sale rules, the average-cost method, or your tax situation, and it calculates no tax.
- **No guarantee of accuracy.** The validation layer exists precisely because forecasts are unreliable. Past accuracy in the validation database does not predict future accuracy.
- **Not a registered investment adviser.** See the disclaimer at the bottom of this file.

---

## Setup

### Prerequisites

- Python 3.11+
- A virtual environment

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Environment variables

Copy `.env.example` to `.env` and fill in the values you want to use. Keys marked **required** will cause the pipeline to fail without them; optional keys enable additional data sources or model providers.

| Variable | Required | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | **Yes** | Claude models (Sonnet) for APEX predictions |
| `OPENAI_API_KEY` | Recommended | GPT-4o and GPT-5.4 — the default APEX fallback models (and any challenger), see [Model providers](#model-providers) |
| `FRED_API_KEY` | Recommended | Macroeconomic data (rates, inflation, labor, credit). Free at [fred.stlouisfed.org](https://fred.stlouisfed.org/docs/api/api_key.html) |
| `FINNHUB_API_KEY` | Recommended | Sell-side consensus, price targets, news, SEC filings. Free tier available at [finnhub.io](https://finnhub.io) |
| `FINRA_API_KEY` | Recommended | Short interest data (FINRA Datasets API). Bearer token; twice-monthly pulls |
| `EDGAR_USER_AGENT` | Recommended | SEC EDGAR filing pull (`Firstname Lastname email@domain.com` format). If unset, EDGAR requests are still sent with a placeholder contact string read once at import, so set it for SEC fair-access compliance. (N-PORT fund data has no fallback: without it that source reports `NPORT_NOT_CONFIGURED`.) |
| `MISTRAL_API_KEY` | Optional | Mistral. Lower-reasoning models (`Mistral-Small`, `Ministral-8B`) sit in the news / fundamentals / research / clearance / technical chains; higher-reasoning models (`Mistral-Large`, `Magistral-Medium`) are APEX prediction models and last in the analyst / reasoning chains. A free-tier key may not include Large / Medium / Magistral ("not available in your subscription tier") or rate-limits them; those then fail over to the next model |
| `DEEPSEEK_API_KEY` | Optional | DeepSeek (`DeepSeek-Chat`) — an APEX prediction model, usable in the random pool or as a fallback/challenger. Get a key and add credit at [platform.deepseek.com](https://platform.deepseek.com/). Without credit the API answers "Insufficient Balance" and APEX falls back to the next model |
| `NVIDIA_NIM_API_KEY` | Optional | NVIDIA NIM ([build.nvidia.com](https://build.nvidia.com)): the `nvapi-…` secret, not the key's UUID. Adds Nemotron Ultra / Kimi K3.1 Pro (higher reasoning: analyst and reasoning chains, and selectable APEX models) and Nemotron Super VL / Lightning (lower reasoning: triage, flash and fast chains). They join the chains only when this is set, after the existing models. Verify with `python -m scripts.check_nvidia_models`. The build.nvidia.com key is a trial key (rate limited, expires 2027-06-13) |
| `GROQ_API_KEY` | Optional | Additional model provider in the multi-model failover chain |
| `GOOGLE_API_KEY` / `GEMINI_API_KEY` | Optional | Not used: no current failover chain contains a Gemini model (see [Batch pipeline phases](#batch-pipeline-phases-fundamentals-research-news)) |
| `OPENROUTER_API_KEY` | Optional | Multi-provider routing via LiteLLM |

### Configure your portfolio and watchlist

Edit `config/portfolio.yaml` — add your holdings with ticker, share count, and optionally average cost and broker:

```yaml
holdings:
  - ticker: AAPL
    shares: 50
    avg_cost: 145.00
    account: Fidelity
    broker: fidelity
```

Edit `config/watchlist.yaml` to add tickers you want tracked but don't hold. Group them by category if you want organized filtering in the UI.

### Web login (Entra ID)

The web app signs in with Entra ID (OIDC, server-side sessions) plus an invite-only allow-list check — nobody can reach a page without both a real login and an invited, enabled row. Configuration comes from environment variables only (see `api/settings.py` and `deploy/.env.example`).

1. Register an Entra app and set `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET`, `ENTRA_METADATA_URL`, `AUTH_REDIRECT_URI` and a 32+ character `SESSION_SECRET`.
2. Seed yourself as the first admin — **`--owner` must be `portfolio_agent.domain.LOCAL_OWNER`** (set by `APEX_LOCAL_OWNER`; defaults to the id this deployment was created with), not a placeholder string, or your session's identity won't match any of your existing data:
   ```bash
   python main.py --auth-invite you@example.com --owner "$APEX_LOCAL_OWNER" --role admin
   ```
3. Sign in, then invite/disable further users from the Users section on the Profile page (admin only).

`--auth-list` and `--auth-disable EMAIL` manage users from the CLI the same way.

### Run the app

```bash
./run_api.sh                                          # API on http://127.0.0.1:8000
cd web-react && npm run dev                           # UI on http://localhost:5173 (proxies /api)
../.venv/bin/python ../scripts/dev_stack.py           # alternative: API + a stub identity provider, dev only
```

### Run the daily pipeline manually

```bash
./run_daily.sh          # full morning batch
python main.py --daily  # same, inline
```

### Schedule automated runs (macOS launchd or cron)

The pipeline is designed to run on a daily cadence. Suggested cron schedule (CST):

```cron
30  6  * * 1-5   /path/to/portfolio-agent/run_daily.sh        # morning batch
0   17 * * 1-5   /path/to/portfolio-agent/run_validate.sh     # evening batch (validation + calibration + snapshot)
```

The Schedule page in the web app can also trigger manual runs from the browser.

### Deploying to Azure

See `docker-compose.yml` and `deploy/`. SQLite needs a persistent local disk and exactly one API and one worker, so the intended target is a single Azure VM with a managed disk running the compose stack (not App Service or Container Apps). Secrets come from Key Vault as environment variables.

---

## Holdings taxonomy: what each holding is, and what each account is

**Instruments.** Every security carries an `instrument_type` (`STOCK`, `ETF`, `ETN`, `MUTUAL_FUND`, `MONEY_MARKET`, `TARGET_DATE_FUND`, `BOND`, `CIT`, `STABLE_VALUE`, `CASH`, `OTHER`, `UNKNOWN`), an `asset_class` (`US_EQUITY`, `INTL_EQUITY`, `FIXED_INCOME`, `REAL_ESTATE`, `COMMODITY`, `CASH`, `MULTI_ASSET`, `UNKNOWN`), an optional `sub_asset_class` (e.g. `LARGE_CAP_GROWTH`, `EMERGING_MARKETS`, `TREASURY`, `HIGH_YIELD`), a `leverage_factor` (1.0 normal, 2.0 / 3.0 leveraged, negative = inverse) and, for funds, `expense_ratio` (a fraction), `fund_family` and `category`. The vocabularies are defined once in `portfolio_agent/domain.py`.

- **Automatic classification** (`portfolio_agent/services/instrument_classifier.py`) uses Yahoo Finance's `quoteType` first, then name/category keywords (leveraged/inverse, target-date, money market, ETN). "Short-Term Treasury" and "Ultra-Short Bond" funds are *not* flagged inverse. It runs after an import or a manual add commits — never inside a database transaction — and a failed lookup leaves the instrument as it was (it never raises into an import or the pipeline). Automatic classifications older than 30 days are re-checked.
- **Manual override** (Accounts → *What each holding is*): a classification you set is never overwritten by the automatic check. The instrument row is shared, so an override applies in every account that holds that security. Every change is recorded in the audit log.
- **Backfill** existing holdings once: `python -m scripts.backfill_instrument_classification --dry-run`, then without `--dry-run`. Safe to re-run.
- **Funds with no ticker** (a 401(k) collective investment trust): add them under Accounts → *Add a fund with no ticker*. They are keyed `CIT:<PLAN>-<FUND>`, priced by hand, and never sent to a price provider or the prediction pipeline. An optional **proxy ticker** (e.g. `VOO` for an S&P 500 CIT) is used for analytics only and is never shown as your holding.
- **Portfolio page** shows type, asset class and leverage columns, filters by type / asset class, and groups the allocation chart by sector, asset class or instrument type.

**Accounts.** `account_type` is one of `TAXABLE`, `TRADITIONAL_IRA`, `ROTH_IRA`, `ROLLOVER_IRA`, `SEP_IRA`, `401K`, `ROTH_401K`, `403B`, `457B`, `HSA`, `529`, `CASH`, `OTHER`; every importer maps its output to these (the old `IRA` became `TRADITIONAL_IRA`, and the previous value is kept in `account_type_legacy`). The **tax treatment** shown on each account (taxable / tax-deferred / tax-free) is derived from the type, not stored. Two columns are in use: `holdings_source` (`snapshot`, the default, or `ledger` — see [Transaction ledger](#transaction-ledger-and-tax-lots)) and `is_paper` — paper accounts are excluded from your holdings, totals, cash and the pipeline universe (there is no paper-trading UI yet).

---

## Data sources

| Source | What it provides | Notes |
|---|---|---|
| **Yahoo Finance** (`yfinance`) | VIX, S&P 500, real-time/delayed quotes, historical prices for validation, short interest fallback (`sharesShort`, `shortRatio`) | 15–20 min delayed during market hours |
| **FRED** (St. Louis Fed) | Fed funds rate, Treasury yields (10Y/2Y/3M), CPI, Core CPI, PCE, PPI, NFP, unemployment, jobless claims, HY credit spread (ICE BofA), DXY | 1-hour in-process cache; free API key required |
| **Finnhub** | Sell-side consensus ratings (1=Strong Buy … 5=Strong Sell), analyst price targets, news headlines, economic calendar | Free tier has rate limits; some features require paid plan |
| **EDGAR** (SEC.gov) | 10-K / 10-Q XBRL financial data; latest 8-K EX-99.1 exhibit for forward guidance extraction | Requires `EDGAR_USER_AGENT` in `.env` |
| **FINRA Datasets API** | Short interest by settlement date: shares short, previous shares, % change, avg daily volume, days-to-cover | Bearer token (`FINRA_API_KEY`); ~twice-monthly refresh; yfinance used as fallback |
| **RSS feeds** | Supplemental news headlines per ticker | No API key required |
| **Computed / hard-coded** | FOMC meeting dates (2026), NFP/CPI/PCE estimated release dates, FINRA settlement date calendar | Deterministic; updated manually each year |

All data is stored locally in `data/portfolio.db` (SQLite). Nothing is sent to external servers except the API calls listed above.

---

## Pipeline phases

Each morning run executes in sequence:

1. **News** — per ticker, pulls headlines from Finnhub (Yahoo Finance only as a fallback when Finnhub returns none); RSS feeds supply market-level news and trending tickers. Triage and the batched LLM scoring pass use the `triage` failover chain; stores in the `news_daily_update` table (plus `news_filter_log`)
2. **Short Interest Check** — computes the current FINRA settlement date (deterministic, no network); if new data is due, pulls it in one paginated batch and writes to `short_interest` table; otherwise skips (cheap single DB query)
3. **Research** — fetches Finnhub analyst consensus, price targets, and recent rating changes; injects pre-computed short interest trend summary per ticker; stores in `research` table
4. **Fundamentals** — (funds, money market and cash are left out first — they file nothing with the SEC; see [Instrument routing](#instrument-routing-funds-vs-stocks)) extracts revenue, net margin, FCF, debt/equity from the latest EDGAR filing; fetches the latest 8-K EX-99.1 exhibit and extracts the guidance/outlook section; passes guidance text and financial data together to the LLM, which outputs `guidance_direction`; stores in `fundamentals` table
5. **APEX** — runs the 4-analyst panel for each portfolio ticker on today's scheduled horizons; reads macro snapshot live at prediction time; stores recommendations in `predictions` table
6. **After APEX** the morning batch also runs valuation, risk and technical flags, the universe screen, the scoring snapshot and a price backfill. **Risk and technical flags** run on an event-driven cadence (a price move, a severity-3 event, a new filing or a holdings change; otherwise weekly): risk flags are computed per owner, technical flags are shared and rule-based with no LLM.

The **evening batch** additionally refreshes fund data, records provisional marks for open 63d / 250d calls, takes health snapshots and delivers due notifications.

**Event detection** runs at the start of the APEX phase. `detect_material_news` reads the news filter log and fires event-driven predictions for high-severity items. `detect_earnings`, `detect_sec_8k`, `detect_rating_changes`, and `detect_macro_events` are implemented as stubs and return no events today.

The **Macro snapshot** is pulled live at APEX time (not cached to disk) and injected into each ticker's context alongside the stored fundamentals/research/news.

---

## Prediction schedule and horizons

**Trading calendar.** `prediction_db.is_trading_day` uses the NYSE's full-day closures (New Year's Day, MLK Day, Washington's Birthday, Good Friday, Memorial Day, Juneteenth from 2022, Independence Day, Labor Day, Thanksgiving, Christmas), with a weekend holiday observed on the Friday before or the Monday after, except that a Saturday January 1 is not observed on the Friday. Columbus Day and Veterans Day are trading days. One-off closures (days of mourning, weather) are not modelled.

Predictions are generated on a cadence keyed to the horizon length, not every day:

| Horizon | Label | Scheduled on |
|---|---|---|
| 5 days | ~1 week | Every Monday that is a trading day (a holiday Monday skips that week) |
| 21 days | ~1 month | Every Monday that is a trading day |
| 63 days | ~1 quarter | First trading day of each month |
| 250 days | ~1 year | First trading day of each quarter |

That table is the **seed default**. The live cadence is stored in the database (`engine_settings.horizon_cadence_json`, one rule per
horizon) and edited by an admin under **Profile → Admin → Schedule cadence** (audited, versioned with `expected_version`,
reset-to-defaults). Allowed rules: `weekly_monday`, `monthly_first_trading_day`, `quarterly_first_trading_day`, `never`; so,
for example, 250d can run monthly instead of quarterly, or any horizon's routine run can be switched off. The scheduler reads it
on every run (`config.get_event_driven_config()`), so a change applies on the next batch, and the Schedule page's Morning card
shows what is stored. If the setting cannot be read, the seed cadence is used.

**Event-driven overrides** — material news events above the severity threshold fire an immediate intraday APEX run regardless of the schedule. Held and watchlist tickers are forecast on an event (a watchlist-only ticker uses `watchlist_severity_threshold`); other tickers need their own event to enter discovery. (The legacy `--force-all` path uses a different, older horizon schedule.)

Intraday Track B (non-portfolio discovery) runs only for tickers with an unforecast severity-3 event (every run) or a morning math-screen score of 2+ (first intraday run of the day), capped at 5 tickers per pass; headline-trending symbols alone no longer trigger research or a forecast.

Suggested batch times (CST): Morning 06:30 · Intraday checks 11:00, 13:00, 15:00 · Evening 17:00–17:30. These are set by your cron schedule, not enforced by the code: the times in `portfolio_agent/config.py` are defaults that nothing reads.

---

## Model providers

### APEX predictions

APEX uses one **champion** model for every prediction, so the validation record compares like with like over time. If the champion times out (90 s), hits a provider/quota error, or returns unparseable output, APEX tries each **fallback** model in order. If every model fails, the ticker is skipped — no placeholder is written to the database.

| Setting (`engine_settings`) | Default | Meaning |
|---|---|---|
| `apex_champion_model` | `Claude-Sonnet` | Model used for every prediction |
| `apex_fallback_models` | `["GPT-5.4", "GPT-4o", "NV-Nemotron-Ultra-550B"]` | Tried in this order, only when the model before it failed |
| `apex_challenger_model` | none (off) | Optional second model run on the same prompt for comparison |
| `apex_challenger_sample_pct` | `0` | % of tickers (0–100) that also get a challenger run |
| `apex_selection_mode` | `champion` | `champion` = one fixed model for everything; `random_pool` = each ticker draws one model from `apex_random_pool` |
| `apex_random_pool` | `["GPT-5.4", "DeepSeek-Chat"]` | The models a ticker can draw in `random_pool` mode (at least 2 different ones) |

Model labels: `Claude-Sonnet`, `GPT-4o`, `GPT-5.4` (`GPT-5` and `o3` were retired by OpenAI on 2026-12-14; they stay registered only so old predictions keep their label, never select them), `NV-Nemotron-Ultra-550B` and `NV-Kimi-K3.1-Pro` (NVIDIA NIM, `NVIDIA_NIM_API_KEY`), `DeepSeek-Chat` (DeepSeek's API, `DEEPSEEK_API_KEY`), `Mistral-Large` and `Magistral-Medium` (`MISTRAL_API_KEY`), plus the OpenRouter labels `OR-Grok-4.3` and `OR-Qwen3.7-Max`. The defaults live in `portfolio_agent/tools/apex_dual_run.py`.

**Random pool (OpenAI or DeepSeek).** With `apex_selection_mode = random_pool`, each ticker's prediction is made by **one** model drawn from the pool, not by all of them. The draw is a hash of (ticker, date): random across tickers (about half each for two models), but the same ticker gets the same model all day, so a re-run or a second horizon never flips it. The drawn model is that run's champion (`prediction_role = champion`, `model_name` records which); the other pool members and then `apex_fallback_models` follow in order if it fails. A model whose account is out of credit (or that fails authentication or its subscription tier) is marked dead for 600 seconds and skipped as a draw instead of failing on every ticker that would have drawn it. A model that is rate-limited (HTTP 429) is skipped for 90 seconds. A batch run whose APEX phase mostly failed (at least 5 tickers, half or more failed) finishes as `degraded` ("Finished with failures" on the Schedule page) and notifies every portfolio owner once. The configured `apex_champion_model` is ignored while the pool is on. Predictions from different models share one validation record, so compare them on Validation QA → Models rather than reading the combined number as one model's skill.

**Changing the plan.** `python -m scripts.apex_models` shows the plan and whether each provider key is set; `python -m scripts.apex_models --pool GPT-5.4 DeepSeek-Chat` turns the pool on, `--champion GPT-5` goes back to one fixed model, `--fallbacks GPT-4o GPT-5.4` sets the fallbacks, `--challenger DeepSeek-Chat --challenger-pct 20` shadow-runs a model. From code: `update_engine_settings(updated_by=..., apex_selection_mode=..., apex_random_pool=[...], apex_champion_model=..., apex_fallback_models=[...], apex_challenger_model=..., apex_challenger_sample_pct=...)` in `portfolio_agent.tools.engine_settings_db` (`apex_challenger_model=None` turns the challenger off).

Every stored prediction records its `prediction_role`:

| Role | Shown to users | Counted in default validation |
|---|---|---|
| `champion` | Yes | Yes |
| `fallback` — champion failed that run | Yes | Yes |
| `challenger` — shadow run on a deterministic sample of tickers | Never | Only on Validation QA → Roles (paired champion-vs-challenger comparison) |
| `legacy_random` — made before champion selection, when each run picked a random model | Yes (history) | Only with **Include legacy predictions** switched on |

Which model ran and why is logged with `event_type` `apex_model_plan` (once per phase), `apex_model_select` (role + reason per attempt), `apex_retry`, `apex_complete`, `apex_exhausted`, `apex_challenger`, `apex_skip_dead`, `apex_timeout` and `apex_skip`.

### Batch pipeline phases (fundamentals, research, news)

These phases use a multi-model failover chain per tier (`portfolio_agent/_models.py`, `FAILOVER_CHAINS`). Models are tried in order until one succeeds:

- **triage** (news) and **flash** (fundamentals, research): Groq GPT-OSS-120B → Groq GPT-OSS-20B → Mistral-Small → Ministral-8B → Cloudflare low-tier models → NV-Nemotron-Super-VL-120B → NV-Nemotron-Lightning-30B *(NVIDIA key set)* → OR-Nemotron-Nano → GPT-4o-mini → GPT-4o
- **fast** (clearance): the same chain without OR-Nemotron-Nano
- **analyst** (macro, risk): GPT-5.4 → GPT-4o → OR-Claude-Opus-4.8 → OR-Qwen3.7-Max → OR-Grok-4.3 → NV-Nemotron-Ultra-550B → NV-Kimi-K3.1-Pro *(NVIDIA key set)* → Mistral-Large → Magistral-Medium
- **reasoning** (interactive APEX and synthesis): Claude-Sonnet → GPT-5.4 → GPT-4o → the OpenRouter, NVIDIA (when keyed) and Mistral high-reasoning models

No batch tier contains a Gemini or Claude model. A model is not skipped for lack of a key: it fails and the next one is tried (an authentication error counts as a failure). The macro snapshot, dynamic weight computation, short interest trend computation, and validation are fully deterministic — no LLM is involved.

---

## Investor profile, target allocation and emergency reserve

Everything here is **optional** and everyone starts with zero input: a **Moderate** profile and a **$3,000 emergency cash reserve**. Edit it on the **Profile** page. (This is an educational tool, not investment advice.)

- **Three profiles** — Conservative, Moderate, Aggressive — each with a target allocation (US stocks / international stocks / bonds / cash, with a band around each target), concentration limits (position, issuer, sector, share of new cash per candidate), a limit on leveraged/inverse funds, and the instrument types it allows.
- **The quiz** is three optional questions: *when will you need most of this money*, *how would you react to a 20% drop*, *what matters most*. The first sets a **ceiling** (under 3 years → Conservative, 3–10 → Moderate, 10+ → Aggressive); the other two set a **preference** (points 0/1/2 each; 0–1 Conservative, 2–3 Moderate, 4 Aggressive). You get the more careful of the two. A skipped question counts as the middle answer, so skipping the whole quiz is Moderate.
- **Or just pick** a profile. If you answered the time-horizon question and pick something riskier than it suggests, you tick a one-line acknowledgment; that is recorded, audited, and shown as a small flag on your profile.
- **Emergency cash reserve** is one **dollar amount**: yours if you set it, otherwise the global default ($3,000). Only cash in taxable and cash accounts counts toward it — cash inside a 401(k) or IRA isn't available in an emergency without penalties or taxes. It is not a goal and not a number of months. USD only.
- **Custom allocation** (optional) replaces your profile's targets with your own (targets must add up to 100, each band must contain its target). *Use profile default* switches back.
- **Concentration limits** come from your profile (`limits_source = profile`, the default for new users) or from your own numbers on the profile page (`custom`). Everyone who existed before this feature was set to `custom`, so no existing limit changed.
- **Goals** (retirement, house, education, other) are optional notes; they never enter the policy, the health checks or any forecast. (Their names are only read to build the private-term list that keeps personal terms out of shared output.)

**Where it lives.** No config files: all of it is in the database. The global tables — `risk_quiz_settings` (questions, options, points, cap rule, thresholds), `risk_profile_settings` (one row per profile) and `portfolio_settings` (the default reserve) — are seeded from code constants, versioned (`version`, `updated_at`, `updated_by`), updated with `expected_version`, and can be reset to defaults. They are **admin-only**, enforced in the service (an enabled `auth_users` admin) and not just hidden in the UI; admins edit them under **Profile → Investor settings**. A person's own profile, reserve, custom allocation and goals are private, owner-scoped tables (`investor_profile` keeps history; `target_allocation_custom`; `investment_goals`), written only through `services/investor_service.py` with an audit event per change.

**Effective policy.** `tools/portfolio_policy.py` combines all of the above into one fingerprinted `EffectivePolicy` (the four original limits in the same units, plus profile, source, target bands, leveraged/inverse limit, allowed types, reserve and its source, limits source, and the settings versions used). The fingerprint changes with anything that changes a computation — including the reserve and the settings behind it — and never with your name, employer, notification settings or goals.

**Privacy.** None of this is ever read by the shared market forecasts or the prediction pipeline; a test enforces that boundary.

---

## Fund data and look-through

A fund is not one thing you own — it is a basket. The app opens the baskets so concentration checks count what you really hold.

**Data.** `tools/fund_data_providers.py` defines a `FundDataProvider` interface (profile, holdings, sector weights, asset-class weights, optional country weights). `YFinanceFundProvider` is the one implemented: it exposes only a fund's **top 10 holdings**, so each fund records its `holdings_coverage`; `NPortProvider` gives full holdings from SEC filings and `IssuerCSVProvider` an issuer's own daily file (both below), combined by a configurable provider chain. A failed or missing piece becomes a reason code on the fund, never an exception. Shared tables (market data, no owner): `fund_profiles` (expense ratio for the **exact share class**, family, category, AUM, share class and `share_class_group`, coverage, `as_of`, `source`, `fetched_at`), `fund_holdings`, `fund_sector_weights`, `fund_asset_class_weights`. Refresh (`services/fund_data_service.py`) happens outside any transaction, four funds at a time, guarded by a TTL (ETFs 24 h, mutual funds 168 h by default), and runs in the daily APEX phase.

**SEC N-PORT (full holdings).** `NPortProvider` (`tools/sec_nport.py`) reads a registered fund's newest public **N-PORT** filing from EDGAR in three requests: the ticker is looked up in SEC's `company_tickers_mf.json` (kept in the shared `sec_fund_ids` table, re-downloaded after `sec_fund_ids_refresh_days`, default 7), the fund's series id gives its latest `NPORT-P` filing through EDGAR's browse feed, and the filing's `primary_doc.xml` holds every position. Weights are fractions of net assets (`pctVal` / 100). Positions are identified by **CUSIP / ISIN, not ticker**, so they are stored that way (`fund_holdings.cusip`, `.isin`; `symbol` stays empty until identifier mapping): nothing is guessed. **Derivatives and short positions are not holdings**: they stay out of the holdings list, the coverage figure and the asset-class mix, and their net weight is kept in `fund_profiles.derivative_short_weight`. A holding is flagged `holding_is_fund` when the filing's issuer category is a registered fund or its name says fund / ETF (Vanguard files its underlying funds as ordinary corporations, so the name test is needed; it is best-effort until an instrument classification is available). N-PORT has no sector weights and no expense ratio, so those stay missing (`FUND_SECTORS_MISSING`). A fund with no filing (a unit investment trust such as SPY, or a non-US fund) gets `NPORT_NOT_FILED`; an unset contact string gets `NPORT_NOT_CONFIGURED`; any HTTP / parse failure becomes `FUND_FETCH_FAILED`, never an exception. **SEC fair access:** the User-Agent comes only from the `EDGAR_USER_AGENT` environment variable (SEC asks for a descriptive contact; it is never stored, logged or shown), and requests are throttled by one process-wide limiter to at most 10 a second (`nport_requests_per_second`, default 8, cannot be set above 10). All SEC I/O happens with no database transaction open. Tests use recorded SEC responses (`tests/fixtures/sec`) and make no network calls. 

**Issuer holdings files and the provider chain.** `IssuerCSVProvider` (`tools/issuer_holdings.py`) reads an ETF issuer's own daily holdings file (iShares CSV, SPDR spreadsheet): complete, current, and it already carries each holding's **ticker and sector**, so it needs no identifier mapping and gives a real sector mix (GICS names translated to the app's, as a share of the equity part). Cash and money-market lines go to the asset-class mix; futures and negative weights to `derivative_short_weight`. Which funds: rows of `fund_issuer_sources` (ticker, issuer, url, enabled), **seeded disabled**; nothing is downloaded from an issuer until an admin checks a URL and enables it (**Profile → Admin → Fund sources**). URLs must be https on the issuer's own domain (`ishares.com`, `ssga.com`), re-checked at fetch time. **The two seeded URLs and the test fixtures are unverified: no request was made to either issuer, and the fixtures are synthetic, written from the documented layouts, so a real file may need parser adjustments (an unreadable file is a reason code, never an exception).**

The **provider chain** (`tools/fund_provider_chain.py`, now what `default_provider()` returns) asks sources in the order stored in `portfolio_settings.fund_provider_order_json` (default `["issuer_csv", "nport", "yfinance"]`) and merges them **per piece**: holdings from the fresh source that explains the most of the fund (ties: earlier in the order); the derivative/short weight and as-of date from that source; the asset-class mix from the holdings source's own if it has one; the sector mix from the first fresh source that has one; the profile field by field (expense ratio, category and share class only yfinance has; AUM and family from N-PORT or yfinance). The merged data records which source supplied each piece (`fund_profiles.source_detail_json`). A source is asked only if it could still add a missing piece, so a fresh, complete issuer file means N-PORT is not called. **Per-source staleness** is judged on the data's own as-of date against `issuer_csv_max_age_days` (3), `nport_max_age_days` (150) and `yfinance_max_age_days` (7); stale data is passed over for the next source, and when only stale data exists it is used and the fund carries `FUND_DATA_STALE` (never hidden). `fund_holdings_complete_pct` (90) is how much of a fund fresh holdings must explain to stop the chain looking elsewhere. The save is one transaction (a failed refresh leaves the previous fund intact), and a refresh that returns **no** holdings never wipes the stored ones (`FUND_HOLDINGS_KEPT_PREVIOUS`). The **evening batch** refreshes every held fund in any portfolio (TTL-guarded), and **Fund sources → Refresh all fund data now** does the same ignoring the TTL (admin-only, audited). The Fund sources tab also lists each stored fund's source, as-of date, age against its limit, and explained vs mapped coverage. Fund data refresh scheduling itself is still the existing TTL (ETFs 24 h, mutual funds 168 h); the per-source limits decide which data is trusted, not when to fetch. Exposures are now version `portfolio-exposures/2.1`, so cached results from the old shape are not reused.

**CUSIP / ISIN → ticker.** N-PORT identifies holdings by CUSIP / ISIN, so before a fund's data is stored `fund_data_service` maps them (`tools/identifier_mapping.py`) through [OpenFIGI](https://www.openfigi.com/api). Results are cached in the shared `security_identifiers` table **including "not found"**, and an identifier is looked up again only after `mapping_refresh_days` (default 30). **Only public security identifiers are sent, never anything about a portfolio.** The API key is optional and is the `OPENFIGI_API_KEY` environment variable (never stored, logged or shown); without it OpenFIGI's lower limits apply, and the batch size (`openfigi_batch_size`, default 10) is capped at 10 and requests are spaced 2.4 s apart (with a key: up to 100 per request, 0.24 s apart). A run looks up at most `openfigi_max_ids_per_refresh` (default 300) **new** identifiers, largest holdings first; the rest are picked up by later refreshes as the cache fills. A CUSIP that is not found is retried as the holding's ISIN. A transient failure (HTTP 429 / 5xx, timeout, malformed answer) is not cached and stops that run's lookups. `openfigi_enabled = 0` uses only what is already stored and sends nothing. **Holdings that cannot be mapped stay keyed by CUSIP** (`CUSIP:037833100`, or `ISIN:…`): they are real exposures, the same security reached through two funds is one exposure, and nothing is guessed. Coverage is reported two ways: `holdings_coverage` (what the holdings explain) and `mapped_coverage` (how much of that has a ticker; `fund_mapped_coverage_pct` in the look-through result), with reason codes `FUND_HOLDINGS_UNMAPPED` and `LOOKTHROUGH_UNMAPPED_HOLDINGS` when they differ. Once a fund-of-funds' holdings have tickers, the funds inside it are opened like any other fund.

**Funds with no data** (a 401(k) collective trust, a stable value fund): your own **manual breakdown** (asset-class mix, optional sector mix, from a plan fact sheet) wins, else the data of the instrument's `proxy_ticker` (labeled "via proxy X", analytics only, never a holding), else **UNKNOWN**. A fund's own provider data always comes first. The manual breakdown is private and owner-scoped (`fund_manual_breakdown`, history kept, audited).

**The engine** (`tools/lookthrough.py`, pure and deterministic): per scope (household, each account, each tax treatment; paper accounts excluded) it computes issuer exposure with the funds it came *via*, sector and asset-class weights, international share, coverage %, an overlap report, leveraged/inverse exposure (× `leverage_factor`), and concentration (top 1/5/10, HHI, effective N, normalized by coverage). Whatever a fund's named holdings don't explain stays in a `<FUND>_other` bucket; a fund with no data is `<FUND>_unknown`. Funds inside funds (target-date funds) are opened up to `lookthrough_max_depth` with a cycle guard; missing levels, cycles and depth limits are reason codes.

**In the assessment.** Issuer and sector checks use look-through when it explains at least `lookthrough_min_coverage_pct` (default 80 %) of your money, and each check's `detail` says how the number splits ("87.50% = 75.00% direct + 12.50% via funds"). Below that they use the direct numbers and carry `LOOKTHROUGH_PARTIAL`: over the limit is still reported as breached, but under it is **never** reported as "not breached" — it is UNKNOWN, and sizing is withheld. Two new advisory checks: leveraged/inverse share vs your profile's limit, and whether the instrument type is allowed by your profile. A portfolio with no funds is computed exactly as before. Fund-data fetch times and your manual breakdowns are part of the cache key.

**Staleness.** `tools/price_freshness.py`: a mutual fund prices once a day (NAV posts around 21:00 ET), so yesterday's NAV is current until then; a stock or ETF is judged against the 16:00 close. A missing price date is unknown, never fresh.

**Settings** (all in `portfolio_settings`, admin-only, versioned, reset to defaults — **Profile → Investor settings → Fund data & health**): `etf_data_ttl_hours`, `mutual_fund_data_ttl_hours`, `lookthrough_min_coverage_pct`, `lookthrough_max_depth`, `high_expense_ratio_pct`, `health_snapshot_enabled`, `sec_fund_ids_refresh_days`, `nport_requests_per_second`, `nport_http_timeout_seconds`, `openfigi_enabled`, `openfigi_batch_size`, `mapping_refresh_days`, `openfigi_max_ids_per_refresh`, `issuer_csv_max_age_days`, `nport_max_age_days`, `yfinance_max_age_days`, `fund_holdings_complete_pct`, `fund_provider_order_json`.

**Privacy.** The shared fund tables hold market data about the fund only. The module that reads them for the forecast path (`tools/instrument_reference.py`) never imports the private manual-breakdown or proxy logic; a test enforces it. Look-through itself runs on your holdings and is private.

---

## Portfolio Health

A checkup of **your own** portfolio against **your own** profile and limits — the **Health** page (and a card on Today). Educational, not investment, tax or legal advice; it never tells you to trade.

**No single score.** Each check is one of four statuses, and the page shows how many are **ACTION / WATCH / UNKNOWN / GOOD**:

| Status | Meaning |
|---|---|
| **GOOD** | inside your limit or band |
| **WATCH** | close to a limit (default: at 80% of it) or outside a band |
| **ACTION** | over a limit, or far outside a band (default: more than 2 band-widths from the target) |
| **UNKNOWN** | the data to judge it is missing or too partial — **never** shown as GOOD |

**The checks** (household-wide unless noted): *stock / other allocation*, *bonds and international*, *excess cash* (each against your profile's target bands); *emergency reserve*; *concentration* (largest single security, largest issuer and sector **counting what your funds hold**, against your profile's limits); *diversification* (effective number of holdings and average correlation); *leveraged / inverse funds*; *fund fees*; *risk profile* (still on the default → a nudge to take the quiz; above-cap pick acknowledged → WATCH); *restricted list*; *data quality* (unpriced or unclassified holdings, out-of-date prices, stale or missing fund data, CITs / stable value with no breakdown or proxy, partial look-through).

- **Emergency reserve** counts **only** cash and money-market holdings in **taxable and cash accounts** — never a 401(k), IRA, HSA, 529 or paper account. ACTION with the dollar shortfall if below your reserve (your own amount or the default, and it says which); GOOD at or above; UNKNOWN when no cash balance is known (or the only cash is in an account whose type isn't set).
- **Fund fees** show the weighted expense ratio, funds above the "high" line, and the **estimated** annual fund expenses in dollars (labeled as estimated). A cheaper-class note appears only for the **same fund** in another share class we have data for — never a different product, and never a recommendation.
- **Position concentration** looks at single securities; an index fund's own weight is judged through what it holds (issuer / sector look-through). When fund contents are only partly known, a check that would be GOOD becomes UNKNOWN (and a breach is still reported as a breach).
- If too much of the portfolio can't be classified, an "under the band" verdict is UNKNOWN rather than a false alarm (over the band is still over).

**Scopes.** *Household*, each *account*, and each *tax treatment* (taxable / tax-deferred / tax-free). A slice gets the checks that make sense on a slice (concentration, diversification, leveraged / inverse, fees, data quality), judged on its own value against the same limits; targets, the reserve, profile and restricted list belong to the whole household. Paper accounts are excluded everywhere.

**History.** One snapshot per day (taken the first time you open the page or the Today card that day, and by the evening batch), shown as *what changed since the last snapshot* and *since about 30 days ago*. Stored in `health_snapshots` (private, owner-scoped); each new day's snapshot writes an audit event. Turn snapshots off with the `health_snapshot_enabled` setting.

**Notifications.** A check that **becomes ACTION** notifies once — only ACTION, never WATCH, at severity 4, through your own notification settings (channel, minimum severity, quiet hours). The de-duplication key is `health:<check>:<date the run of ACTION began>` (an account-level check that becomes ACTION uses `health:account:<account id>:<check>:<date>`), so an ongoing problem doesn't repeat daily; if it clears and comes back it notifies again. Delivery goes through the notification outbox (see Notifications below). Plan positions with unvested employer money are valued at the vested amount (`health_exclude_unvested`, default on) and the unvested part is reported separately.

**Chat.** The `get_portfolio_health` tool is read-only and owner-scoped: it returns your statuses and summaries, never anyone else's, and takes no snapshot and sends nothing.

**Where the numbers live.** Everything is in the database, none in config files. Your profile, reserve and limits are yours (Profile page). The shared rules — the band multiple, the WATCH fraction, effective-holdings and correlation levels, the unknown-share tolerance, the unpriced and stale-fund-data levels — are columns of `portfolio_settings` (versioned, admin-only, reset to defaults), edited under **Profile → Investor settings → Health thresholds**. All logic is in `tools/portfolio_health.py` (pure checks over gathered inputs); no language model decides any number, label or status. History and notifications go through `services/health_service.py`.

---

## Notifications: channels, contacts, routing and settings

*(Complete: the data model, the outbox, the delivery worker, the email / phone-push senders, the alert sources — market events, Portfolio Health, compliance and the daily digest — and the screens. WhatsApp and SMS are reserved, with no sender.)*

**Channels.** `EMAIL` (Gmail SMTP) and `PUSH` (phone push through [ntfy](https://ntfy.sh)) are the only channels that can ever deliver. `WHATSAPP` and `SMS` exist in the code as stubs and cannot be turned on; `SLACK` is kept only so the old `slack` value still reads. **Alert categories:** `MARKET_EVENT`, `PORTFOLIO_HEALTH`, `COMPLIANCE`, `DAILY_DIGEST`, `SYSTEM`.

**Contacts** (private, per person). Your sign-in email becomes a **verified** email contact automatically (your identity provider already verified it). You may add **one** alternate email, which receives nothing until it is verified by a code (next step). Push gets an unguessable topic, `apex-` plus 32 random characters — on a public ntfy server the topic *is* the password, so treat it like one: it is shown only to you, never logged, and you can replace it if it leaks. Addresses are personal data and never appear raw in logs, audit events or error messages — only as a short tag.

**Routing** (private, per person): a grid of category × channel. A new person gets: market events → push + email; portfolio health → email; compliance → push + email; daily digest → email, **off**; system → every active channel. A channel receives a message only if **all five** hold: it is an active channel and switched on globally (email also needs an SMTP host and a from-address), routing is on for that category, you have a contact on it, that contact is verified, and it is not opted out.

**Your preferences:** content level (`BRIEF` — no amounts, position sizes or portfolio values, safe on a lock screen — or `DETAILED`; push is always brief), what to do with alerts in your quiet hours (`DEFER` until they end, or `SUPPRESS`), and the digest time (default 07:30 in your profile timezone), alongside the existing severity and conviction thresholds.

**Upgrading.** The old single `channel` setting is kept (deprecated, still readable) and was migrated once: `email` → email routing on for exactly what it covered (market events, portfolio health); `none` or `slack` → everything off. Anyone added after this release gets the defaults above. Re-running the migration never changes a choice you made since.

**Global settings** (admin only; versioned, reset-to-defaults; edited under **Profile → Notification settings**): which channels are on, the SMTP server and sender, the ntfy server, rate and retry limits, verification-code rules, the public app URL, and a dry-run switch. WhatsApp / SMS cannot be enabled, and email cannot be enabled without an SMTP host and a from-address.

**Secrets live only in environment variables — never in the database, a file, a log or a screen.** The database stores just the variable *name*; the admin screen shows each as *present* or *missing*, never the value:

| Variable (default name) | Used for |
|---|---|
| `APEX_SMTP_USERNAME`, `APEX_SMTP_PASSWORD` | Gmail SMTP login (an *app password*, not your Google password) |
| `APEX_NTFY_TOKEN` | optional ntfy access token (for a protected or self-hosted server) |
| `APEX_NOTIFY_SIGNING_KEY` | signs the one-click unsubscribe links in emails |

**How delivery works.** A producer calls `notification_service.notify(owner, category, dedup_key=…, title=…, brief=…)`. That applies the person's filters (minimum severity / conviction, quiet hours in *their* timezone), fans out to every deliverable channel and **only writes rows to the outbox** — no network call, and it never raises into the caller. A separate worker (`python -m scripts.send_notifications`) claims due rows, sends them with no database connection open, and records the result. Quiet hours either **defer** the message until they end or **suppress** it, as the person chose. Over `max_messages_per_user_per_hour` a message is **folded into the next digest, not dropped** — but a digest reaches a person only if their digest is switched on (it is off by default), so with the digest off the held-back messages are not delivered. A transient failure is retried after `retry_backoff_seconds × 2^(attempt−1)` (capped at a day); after `retry_max_attempts` — or at once for a permanent error such as a bad login — the row is `FAILED` and an administrator can requeue it. The same thing is never enqueued twice for the same person and channel, and an opt-out made *after* a message was queued is honoured at send time. With the global `dry_run` setting on, the worker only logs what it would send.

### Where you manage it
**Profile → Notifications** (everyone): your contacts — the verified sign-in email, **one** alternate email (verified with a 6-digit code), and phone push (your private topic, a QR code, *Send test*, and *I got it* to verify it); the grid of which alert types go to which channel (Email and Phone push are live; WhatsApp and SMS are shown disabled, "Coming later"); brief or detailed messages; quiet hours and whether to hold or drop what arrives in them; your digest time; the severity and conviction thresholds; *Send test* buttons; and your own last 50 notifications. Each part saves with its own button (not "Save profile"). The old single "Channel" dropdown is gone — routing replaces it.

**Profile → Notification settings** (administrators only): the channel switches, SMTP and ntfy servers, sender, limits and a **dry-run** switch; each secret environment variable shown only as *present* or *missing* (never its value); and the outbox — counts by status, and recent failures with the recipient **masked**, the error, and a *Retry* button.

**Unsubscribe link.** Every email ends with a signed link to the **Unsubscribe** page, which needs no login. It asks for one click to confirm (so mail scanners that open links cannot opt anyone out by accident) and stops emails to that one address only; you can opt back in under *Profile → Notifications*.

### What sends a notification

| Category | Trigger | Who is told | Text |
|---|---|---|---|
| `MARKET_EVENT` | an event the detector finds (material news, …) | **every person who holds the ticker in a real (non-paper) account or watches it** — nobody else, each judged by their own routing, severity, quiet hours and content level | "APEX: NVDA - material news (severity 4). Open APEX for details." plus, for any clearance decision other than allowed, a note such as "[BLOCKED: no new trade currently permitted]" (the word follows the decision, so pending-approval and unknown also annotate) — information only, it never stops the alert |
| `PORTFOLIO_HEALTH` | a Portfolio Health check *becomes* ACTION (once per run of ACTION; never WATCH) | that person | the check's name only — no amounts, no account names; the email's detailed text adds the full summary |
| `COMPLIANCE` | a pre-clearance approval recorded or withdrawn · an approval expiring within 24 hours · your restricted list changed for a ticker you **hold** | that person | informational: "…was recorded", "…was withdrawn; no new trade is currently permitted", "…expires within 24 hours" |
| `DAILY_DIGEST` | at each person's digest time, in their timezone | that person, **email only**, **off by default** | one email: the Health checks needing action or a watch, the day's events on tickers they hold or watch, and anything held back by the hourly limit. **Skipped when there is nothing to say**, and at most one per person per day |
| `SYSTEM` | reserved | every active channel | — |

Every notification is **informational** — never phrased as a trade instruction — and the brief text (always used for push) has **no amounts, position sizes or portfolio values**. De-duplication keys: `event:<event id>`, `health:<check>:<date the ACTION run began>` (with the account for an account-level check), `approval:<id>:<event>`, `approval:<id>:expiring:<expiry>`, `restricted:<ticker>:<added|removed>:<time>`, `digest:<local date>`. A notification failure never breaks the detector, a health run, a page, or a compliance record (the approval and restricted-list stores notify best-effort *after* their own commit).

The clock-driven alerts (expiring approvals, digests) are queued by `python -m scripts.send_notifications` (run it from cron every few minutes) and by the evening batch, just before delivery.

### Setting up email (Gmail)
1. Use a Google account with **2-Step Verification** on (Google Account → Security).
2. Create an **app password**: Google Account → Security → 2-Step Verification → *App passwords* → name it "APEX" → copy the 16-character password. (It is *not* your Google password, and it can be revoked any time.)
3. Put the secrets in the environment of whatever runs the pipeline and the web app — a `.env` file next to `main.py` works locally, App Settings on Azure. **Never** in the database or a committed file:
   ```
   APEX_SMTP_USERNAME=you@gmail.com
   APEX_SMTP_PASSWORD=<the 16-character app password>
   APEX_NOTIFY_SIGNING_KEY=<a long random string, e.g. from: python -c "import secrets; print(secrets.token_urlsafe(32))">
   ```
4. In the settings (admin) set `email_from_address` to the **same Gmail address** (Gmail rewrites any other From address) and `app_base_url` to where APEX is reachable (e.g. `https://apex.example.com`) — it is used for "Open in APEX", "Manage notifications" and the unsubscribe link. Gmail's free limit is about 500 messages a day.
5. Turn email on, send yourself a test notification, then switch off `dry_run`.

### Setting up phone push (ntfy)
1. Install the **ntfy** app — iOS (App Store) or Android (Google Play / F-Droid).
2. In APEX, open your notification settings → *Phone push*. APEX generates your private topic (`apex-` plus 32 random characters) and shows it with a QR code.
3. In the ntfy app tap **+**, choose *Subscribe to topic*, and enter the topic (or scan the QR code). If you use a self-hosted server, set the server URL in the app too.
4. Tap *Send test* in APEX, then **I got it** once it appears on the phone — that verifies the contact.
5. Push text is always the brief form: no amounts, position sizes or portfolio values, so it is safe on a lock screen.

On the public server **ntfy.sh the topic is the only thing keeping others out** — anyone who learns it can read your pushes. Keep it private; *Replace topic* generates a new one if it leaks. For stronger protection run your own ntfy server, protect it with access control, set `ntfy_base_url` to it and put its access token in `APEX_NTFY_TOKEN`.

### Scheduling the worker
Run the worker every few minutes — it is safe to run concurrently and at any time:
```cron
*/5 * * * *   /path/to/portfolio-agent/run_notifications.sh
```
The evening batch also delivers whatever is due at its end. `python -m scripts.send_notifications --status` prints the outbox counts by status.

### Enabling WhatsApp or SMS later
Both are stubs today (`WhatsAppSender`, `SmsSender` in `services/notification_senders.py`) and return "skipped: channel not implemented". Each class's `TODO` lists what a real one needs — Twilio or the Meta Cloud API; phone numbers in E.164 form verified by a code; approved WhatsApp message templates; SMS A2P 10DLC registration; STOP handling. To enable one later: implement its `send()`, lift the "cannot be turned on" validation in `notification_settings_db` and the "not available yet" refusal in `notification_contacts_db`, and add the channel to `domain.ACTIVE_CHANNELS`.

---

## Instrument routing: funds vs stocks

What the pipeline does with a ticker depends on its `instrument_type` (see [Holdings taxonomy](#holdings-taxonomy-what-each-holding-is-and-what-each-account-is)). Tickers nobody holds — watchlist, trending, extras — are classified at the start of each phase too.

| Type | EDGAR / 8-K guidance | Fundamentals + DCF valuation | APEX forecast |
|---|---|---|---|
| `STOCK`, `UNKNOWN` (priced), `BOND`, `OTHER` | fetched | run, weighted as before | yes — unchanged path |
| `ETF`, `ETN`, `MUTUAL_FUND`, `TARGET_DATE_FUND` | skipped cleanly (no error noise) | not run; weight 0 | yes — Research, Macro, News only |
| `MONEY_MARKET`, `CASH`, `CIT` (ticker-less), `STABLE_VALUE` | skipped | not run | no — logged as `[skip] … nothing to forecast` |
| `UNKNOWN` with no price | — | — | no — logged as `type unknown and no price available` |

Each stored prediction records the `instrument_type` and `leverage_factor` it was made under (older rows show as *Unclassified* in validation until you run `python -m scripts.backfill_instrument_classification --stamp-predictions`).

**Which horizons each type gets** is a database setting (`engine_settings.instrument_type_horizons_json`, admin-editable under **Profile → Investor settings → Horizons by type**, versioned, reset to defaults). Seeded: stocks / ETFs / ETNs / bonds / other / unknown 5, 21, 63, 250 days; mutual funds and target-date funds 63 and 250 (they price once a day); CITs, stable value, cash and money market none. The daily phase intersects this with the day's scheduled horizons per ticker, and skips a ticker (with a logged reason) when nothing is left.

**Fund context.** A fund's forecast context carries `fund_context`: a compact summary of its top holdings, sector and asset-class mix, expense ratio and the concentration of what is known (top-10 %, HHI, effective N), read from the **shared** fund tables only (see below). With no stored data it is `{"status": "UNKNOWN", "reason_code": "FUND_DATA_UNAVAILABLE"}`.

---

## Short interest (FINRA)

FINRA publishes settlement-date short interest data twice per month: approximately the 15th and the last business day of each month. Data is available ~8 business days after the settlement date.

**How it works:**

1. At the start of each pipeline run, `_latest_settlement_date()` computes the most recently published settlement date using only calendar math — no network call
2. If that date is already in the local DB (`short_interest_meta`), the step is skipped in milliseconds
3. If new data is due, one paginated FINRA API call downloads the full file (~8,000 rows); rows are filtered to your ticker universe in Python and written to `short_interest`
4. Trend direction (rising / stable / falling) and squeeze pressure (high / elevated / low) are computed from the last 2–3 settlement records entirely in Python — no LLM arithmetic
5. The compact summary is injected into each ticker's Research prompt block; the Research analyst scores short interest as a signal alongside consensus and price targets
6. **Fallback**: if the DB has no history for a ticker (e.g. first run before a refresh cycle fires), `yfinance` `Ticker.info` provides `sharesShort`, `shortRatio`, and `shortPercentOfFloat` with no new dependencies. Note that the Research prompt's short-interest line is built from stored FINRA rows only, so this fallback does not reach the prompt today
7. "Business days" here are weekdays only; market holidays are not modelled. The FINRA file is one logical download fetched in several pages

---

## 8-K guidance extraction (EDGAR)

Each fundamentals run calls `get_earnings_guidance(ticker)` in `tools/edgar.py`:

1. Fetches the latest 8-K accession number (form exactly `8-K`; `8-K/A` is ignored) from `data.sec.gov/submissions/{CIK}.json`
2. Parses the filing folder HTML at `www.sec.gov/Archives/edgar/data/` to find the EX-99.1 exhibit filename
3. Downloads the exhibit, strips HTML tags, decodes entities, and extracts the forward guidance/outlook section using priority-ordered regex patterns (most specific phrases matched first)
4. The guidance text is extracted up to 3,000 characters (that is what is stored) and truncated to 2,500 characters when appended to the fundamentals data block passed to the LLM
5. The LLM outputs `guidance_direction`: `"raised"` / `"maintained"` / `"lowered"` / `"withdrawn"` / `"none"`. The prompt tells it that a raise can add 1–2 points to `fundamental_score` and that lowered/withdrawn guidance subtracts 1–2 points; this is a prompt instruction only, not enforced or validated in code
6. `guidance_text`, `guidance_date`, and `guidance_direction` are stored in the `fundamentals` table

Note: some companies (e.g. Apple since 2020) do not provide quantitative quarterly guidance. In those cases the LLM sets `guidance_direction: "none"` and scores purely on trailing financials.

---

## Trade plans and the Exit Planner

Every shared UP forecast on the 5, 21 and 63 day horizons gets a deterministic trade plan: an entry (the forecast's as-of close), a stop, a target and a time stop (the horizon, in trading days). The model sets none of these numbers; they are a pure function of the prices, the ATR, the settings and the rule (`tools/trade_plan.py`). The model's own upper return is shown beside the plan as `llm_target`, for comparison only. **Nothing here places an order and nothing here is a short sale.**

Plans are immutable: one row per forecast, never updated or deleted. A new rule set gets a new version (`trade-plan-v2`; older rows stay `trade-plan-v1` and are never rewritten by a backfill).

### Stop and target rules

| Stop rule | Long stop | Parameter |
|---|---|---|
| `atr` (default) | entry − k × ATR14 | k, default `plan_stop_atr_mult[h]` |
| `pct` | entry × (1 − p) | p as a fraction |
| `range_low` | lowest low of the last N completed daily bars up to the forecast date | N, default `plan_range_lookback_days[h]` (5 / 10 / 20) |
| `range_mid` | midpoint of the highest high and lowest low over the same N bars | N (refused unless below the entry) |
| `price` | your own price | the price (private, see below) |

| Target rule | Long target | Parameter |
|---|---|---|
| `r_multiple` (default) | entry + R × risk | R, default `plan_target_r_multiple[h]` |
| `price` | your own price | the price (private) |

Prices round to the cent: the stop **down** (away from the entry), the target and entry half-up. Risk per share is the entry minus the rounded stop, and reward:risk is recomputed from the rounded prices. Shared plans always use the default rules (`plan_default_stop_rule`, `plan_default_target_rule`).

### Why a plan is refused

The first reason that applies is reported:

| Reason | Meaning |
|---|---|
| `down` / `flat` / `no_direction` | A shared plan exists only for UP. (A stored DOWN row keeps the older `not_up` code, which old v1 rows also use.) |
| `unsupported_horizon` | Only 5, 21 and 63 days; 250d has no plan. |
| `missing_price`, `missing_atr`, `missing_range` | The input the rule needs was not available as of the forecast date. |
| `invalid_rule`, `invalid_rule_param` | An unknown rule, or a missing or out-of-range value. |
| `stop_not_below_entry`, `stop_at_or_below_zero` | The stop is not a real stop. |
| `too_volatile` | The stop is wider than `plan_max_stop_pct[h]` of the entry. |
| `too_tight` | The stop is inside normal noise: closer than `plan_min_stop_pct` of the entry (the spread / tick floor, 0.05%) or than `plan_min_stop_atr_frac[h]` of a day's ATR (0.5 / 0.75 / 1.0). The message gives the dollars, e.g. "The stop is $0.42 under the entry, inside half a day's typical move ($0.61). Widen it." There is no bid/ask feed, so `min_risk_floor(..., spread=None)` is where a real spread plugs in later. |
| `target_not_above_entry`, `below_min_rr` | The target is not above the entry, or reward:risk is under `plan_min_reward_risk`. |

### Your own plan, and protective exits (private)

Anything that depends on one person lives in an owner-scoped table (`custom_trade_plans`), written only through `investor_service.create_custom_plan` (authorised, one transaction, audited, history kept: a new plan supersedes the old one, which is never edited). The shared forecast path never reads it.

- **Your stop and target.** On an UP forecast you can set your own stop (any rule above, including a price) and target. The same checks apply, and a refused plan is recorded with its reason.
- **Protective exit.** A DOWN forecast has no shared plan and never a short. If you **hold** the stock, you see a protective exit: a stop (same rules) that caps the damage if the call is right, the model's own trim level (`entry × (1 + predicted_return_high)`, shown only when above the entry, display only), and the horizon as the time stop. It has no target and is not simulated. If you do not hold the stock you see nothing.

### History replay

Each stored plan is replayed against the stock's own past bars (`tools/plan_simulator.py`), using the plan's own rule: the range rules are recomputed on every past day from bars up to that day only. A plan with a `price` stop is replayed as fixed prices. Protective exits are not simulated. The replay is not a forecast.

### Settings

All `plan_*` settings are admin-only (Investor profile → Admin → Trade plan), versioned with `expected_version`, audited, and resettable to the seeds: `plan_stop_atr_mult`, `plan_target_r_multiple`, `plan_min_reward_risk`, `plan_max_stop_pct`, `plan_max_loss_pct_by_risk_profile`, and (new) `plan_min_stop_pct`, `plan_min_stop_atr_frac`, `plan_range_lookback_days`, `plan_default_stop_rule` (`atr` / `range_low` / `range_mid`) and `plan_default_target_rule` (`r_multiple`). A change applies to new plans only.

## Dynamic weight engine

The four analyst scores are not combined with fixed weights. The weight engine adjusts based on market conditions at prediction time:

- **Horizon** — shorter horizons (5d) weight News and Research heavily; longer horizons (63d+) shift weight to Fundamentals and Macro
- **VIX level** — elevated volatility boosts the Macro analyst's weight
- **Yield curve** — an inverted curve shifts additional weight to Macro
- **S&P trend** — strong 1-month momentum tilts toward News and Research
- **Event type** — earnings releases boost Fundamental and Research weights; macro surprises boost Macro weight
- **Instrument type** — for an ETF, ETN, mutual fund or target-date fund the Fundamentals and Valuation weights are exactly 0 on every horizon and the remaining sources (Research, Macro, News) are renormalised to sum to 1.0, each still subject to the floor. Stocks are unaffected.

The actual weights used for each prediction are stored in the database alongside the recommendation and are visible in the Predictions page.

---

## Transaction ledger and tax lots

Positions can be typed in or imported as snapshots (`holdings_source = snapshot`, the default for every account), or derived from a ledger of transactions (`holdings_source = ledger`). The two coexist account by account.

**Tables** (`tools/ledger_db.py`, created by the holdings migration, idempotent): `transactions` is the ledger and is **append-only**. Database triggers refuse any `UPDATE` or `DELETE`, so a mistake is corrected with a `VOID` row that points at the transaction it cancels (the original stays, marked voided). Each row records who wrote it, when, and an optional `external_id` that makes a write idempotent. `tax_lots` and `lot_closures` are **derived**: rebuilt by replay (`tools/ledger_engine.py`, pure and deterministic) in the same transaction as every ledger change, never edited. A lot is keyed by `open_transaction_id`, the id of the transaction that opened it, so it keeps its identity however often lots are rebuilt. `accounts.lot_method` (NULL = use the default) and `portfolio_settings.default_lot_method` (seed `FIFO`; admin-editable under **Profile → Admin → Fund data**) choose the tax-lot method.

**Transactions:** `BUY`, `SELL`, `DEPOSIT`, `WITHDRAWAL`, `DIVIDEND`, `INTEREST`, `EMPLOYER_MATCH` (cash, or shares that open a lot with no cash movement), `FEE`, `SPLIT`, `VOID`, and `OPENING_BALANCE` (written only by `switch_to_ledger`, below). The service layer also keeps a separate saved **activity history** (not transactions) imported from broker history files. A buy's basis is quantity × price + fees; a sale's proceeds are quantity × price − fees, split across the lots it closes in proportion to quantity. A split multiplies the open lots' shares and divides their unit cost (total basis unchanged) and is effective at the start of its day. A closure is `LONG` when held more than 365 days, else `SHORT`.

**Lot methods:** `FIFO`, `LIFO`, `HIFO` (highest unit cost first), and `SPECIFIC` (the sale names its lots and quantities). The method is resolved when a sale is **recorded** (the sale's own choice, else the account's, else the default) and **stored on the sale**, so changing a setting later never rewrites a past sale. `SPECIFIC` is per sale and cannot be a standing default.

**Service verbs** (`services/ledger_service.py`; ownership checked, one database transaction, one audit event each): `record_trade`, `record_cash_transfer`, `record_income`, `record_employer_match`, `record_fee`, `record_split` (once per account that held the ticker on the date), `void_transaction` (reason required), `set_account_lot_method`, and the reads `list_transactions`, `get_lots`, `get_closures`, `get_ledger_summary`. Every write **replays the whole account ledger with the new row first**: selling shares that were not held at that date, or voiding a buy that a later sale depends on, is refused and nothing is written. Trades cannot be dated in the future, and a backdated entry is replayed in date order. Accounts whose `holdings_source` is `snapshot` take transactions as **history only** (stored, not validated, no lots), because the snapshot, not the ledger, is the truth there. An account with ledger transactions cannot be hard-deleted (archive it).

**Snapshot and ledger accounts.** `switch_to_ledger(account, opening_date)` makes a snapshot account ledger-managed: what it holds that day becomes its **opening balance**, one `OPENING_BALANCE` row per position (shares at a unit cost = cost basis ÷ shares) and one for cash. **These are not trades and nothing is inferred about how the account got there.** A position with no known cost basis is refused (a tax lot needs a unit cost) unless you give `basis_overrides` or explicitly `allow_unknown_basis` (opened at 0 and reported, so later gains on it are overstated and flagged); short positions are refused. The account records `ledger_start_date`: transactions dated before it stay in the ledger as history but are not replayed, and none can be added before it. From then on **positions and cash are derived**: every ledger write (and a void) re-derives the account's tax lots, positions (shares, average cost, cost basis from the open lots; price, sector and position ids kept; fully sold positions removed) and cash in the same transaction, and `rebuild_positions_from_ledger` repeats that on demand to repair drift. Hand edits are refused for a ledger account (`LedgerManaged`): add / set / remove position, record cash, and importing a broker snapshot over it (a broker **file** that covers a ledger account is not an error: the rest of the import goes through, and that account's rows are **compared with its ledger** — shown in the preview and reported after the import, audited once, nothing changed); a price update is market data and still works. `switch_to_snapshot` hands the account back: positions and cash stay as last derived, tax lots are cleared, the transactions remain as history, and switching to the ledger again needs a fresh opening balance. **Reconciliation** (`reconcile_account`) compares the ledger (optionally as of a date) with a broker statement (`[{ticker, shares, optional cost_basis_total}]` and cash): each ticker is `MATCH`, `DIFFERENT`, `ONLY_IN_LEDGER` or `ONLY_IN_STATEMENT`, within a share and a cash tolerance. It only **reports**: it never writes a transaction or edits a position to make them agree, because that would be inventing a trade; a person decides what happened and records it or voids a wrong row. A ledger created before `OPENING_BALANCE` existed is upgraded in place (the table is rebuilt with every row and id preserved).

**Compliance (pre-clearance).** When a BUY or SELL is recorded on a non-paper account and the owner's profile has `pre_clearance_required` on (the default), it is checked against `trade_approvals` through `clearance.evaluate_ledger_clearance` for an approval **covering ticker + side + trade date** (an approval for the side, "buy" / "sell", or a general "trade" one; read **as of the trade date**, so a later grant does not cover an earlier trade and a later revoke does not un-cover one). The trade is **never blocked** (it already happened): the result is stored on the row as `clearance_status` (`approved` with `clearance_approval_id`, `missing`, `not_required`, or `unknown` when the approvals could not be read) and audited. A paper account is not checked (`clearance_status` stays empty). `missing` enqueues **one** brief `COMPLIANCE` notification per transaction (`dedup_key = ledger_clearance:<txn id>`, ticker, side and date only, **no amounts**) after the trade has committed. **Portfolio Health:** the compliance check turns **ACTION** when any recorded, not-voided trade has `clearance_status = missing` (and **WATCH** for `unknown`), listing the tickers; with nothing flagged it is exactly the restricted-list check as before. Restricted-list and blackout rules are not part of this check.

**CSV import and export.** `suggest_csv_mapping` → `preview_transactions_csv` → `import_transactions_csv` (`tools/ledger_csv_import.py` is the pure part). The file's columns are mapped to `date`, `type`, `ticker`, `quantity`, `price`, `amount`, `fees`, `external_ref` and `contribution_source` (a first guess is suggested from the headers); types go through an alias table (Bought → BUY, Contribution → DEPOSIT ...) and an unknown type makes that row **invalid**, never a guess. The **preview** writes nothing: each row is new / duplicate / invalid with its errors and warnings, and the new rows are dry-run through the ledger replay so a sale the holdings cannot support is reported before anything is applied. The import is **all or nothing** in one transaction and refuses if any row is invalid; every row goes through the normal verb (validation, lots, clearance check, audit) and is tagged with its `import_runs` row (`broker = csv_transactions`, rows added, duplicates `skipped`) and its `contribution_source`. **Deduplication:** by `external_ref` if the file has one, else by (account, trade_date, type, ticker, quantity, cash amount) matched **by count** against the account's non-voided transactions, so two genuinely identical trades in one file are both kept the first time and a re-import adds nothing. **Only ledger accounts** accept an import (a snapshot account is rejected: switch it first). Mapping presets exist for Fidelity ("History for Account") and Vanguard ("OfxDownload") transaction files; other brokers use the generic column mapping. `export_transactions_csv` writes every transaction of an account, voided rows and VOID rows included and marked, and `export_realized_gains_csv` the realized gains by lot (SHORT / LONG, method, optionally one year) for taxes; text cells that a spreadsheet would run as a formula are prefixed with an apostrophe.

**On the Accounts page** (**Transactions & ledger** tile; the panel is `web/components/ledger_panel.py`, every number comes from `web/data/ledger.py`, which goes through the service layer with the caller's context so another owner's account is always refused). Pick an account, then: **Transactions** (filters by type, ticker, date and clearance; voided rows and the void entries that cancel them are shown struck through; void with a required reason), **Add** (one form per transaction type; a snapshot account says its entries are history only), **Lots & gains** (open lots; realized gains by lot with short / long totals and a year filter), **Reconcile** (paste what the broker statement shows and see MATCH / DIFFERENT / ONLY_IN_LEDGER / ONLY_IN_STATEMENT; nothing is changed), **Import / export** (the three-step CSV import with column mapping and preview; downloads of the transactions and realized-gains CSVs) and **Ledger settings** (the account's lot method; switching a snapshot account to the ledger shows the opening balances it would record, asks for a unit cost for any position without a cost basis, and needs an explicit confirmation; switching back). Clearance badges (Cleared / No approval / Not required / Unchecked) appear on every trade, with a count at the top of the panel. Not built (TODO hooks only): money-weighted performance (IRR), a paper-trading UI, wash-sale adjustment, choosing specific lots in the form (the service supports them), and broker sync.

**Portfolio performance** (Portfolio → Performance) offers 1M / 3M / 6M / 1Y / All windows, a Modified Dietz return chain across consecutive observed snapshots, and S&P 500 / Nasdaq / Dow Jones comparisons over the same observed dates. In the All securities view, ledger-managed accounts include ledger cash, external cash flows, distributions, and recorded transaction fees. Stocks-only and funds-only views are security-only subsets and exclude account cash and ledger fees. Statement-managed accounts infer flows from observed share changes; their historical cash and complete fees are unavailable, so those returns are security-only estimates. Benchmark closes are auto-adjusted and provide a market-return proxy. The screen states the actual return and benchmark dates and the limits of available history.

**Not modelled:** wash sales, the average-cost method, cash in lieu of fractional shares, and any tax calculation beyond the SHORT / LONG flag.

## Horizon-scaled return buckets

A +6% move is strong over 5 days and unremarkable over 250. The cut-offs that define FLAT / moderate / strong therefore
scale with the forecast horizon, and they live in the database (`engine_settings.horizon_bucket_edges_json`), not in code:

| Horizon | FLAT within | wrong-significant beyond | strong beyond |
|---|---|---|---|
| 5d | ±1% | 2% | ±5% |
| 21d | ±2% | 4% | ±8% |
| 63d | ±4% | 7% | ±12% |
| 250d | ±8% | 15% | ±25% |

(Code constants are only the seed.) Admins edit them under **Profile → Admin → Return buckets**; the change is audited,
uses `expected_version`, and has a reset-to-defaults.

* **Versioned.** Every change bumps `engine_settings.bucket_edges_version` and appends the table to the append-only
  `bucket_edges_history`. Version 1 is the original fixed ±1% / ±5% / 2% for every horizon; the 5-day edges of every later
  version equal it, so existing 5-day results do not move.
* **A prediction is always scored with the edges it was made under** (`predictions.bucket_edges_version`), because that is
  the range the model was shown. Changing the edges never rescores old rows; pre-existing rows are version 1.
* **Prompt and scorer share one source** (`tools/bucket_edges.py`): the prompt's per-horizon ranges are rendered by
  `describe()` from the same edges the scorer uses, and a test parses the prompt back to prove they cannot drift.
* **Cohorts never mix edges.** Rolling metrics are keyed by edges version (grouped by `canonical_version`, so a horizon whose
  edges did not change is not split); a scorecard is one horizon x one edges cohort and shows its edges; a metric over rows
  with different edges raises.

## Long-horizon validation (63d and 250d)

Over a quarter or a year the UP / DOWN / FLAT label mostly tracks market drift, so the headline for 63d and 250d is
**beat-the-benchmark accuracy**: of the UP and DOWN calls that have matured, how many beat (UP) or lagged (DOWN) SPY. FLAT
calls make no benchmark claim and are not scored.

* **Effective N.** A ticker's overlapping long windows are one observation, not many, so the headline number is computed on the
  non-overlapping calls (`effective_n`), with a Wilson 95% interval. While `effective_n` is below 30 the page shows a
  **"too early to judge"** flag: the number is displayed, not offered as evidence. The raw count and an always-UP baseline sit
  beside it.
* **Provisional tracking.** Each evening the open (not yet matured) 63d / 250d calls get an interim mark, their return so far
  against SPY's return so far, in the separate table `prediction_provisional_marks` (latest mark per prediction). The Validation
  QA page shows it under its own "Provisional" heading. It never writes to `predictions`, no final metric reads it, and a row's
  mark disappears from the report the moment the row matures and its real result takes over.
* **Trading-day evaluation dates.** A NEW prediction's `evaluation_date` is `horizon_days` trading days after the forecast
  (`prediction_db.trading_day_evaluation_date`; weekends and NYSE holidays are skipped), not a weekday offset that counts
  holidays. Rows already stored keep the date they were given and are never rewritten.

## Validation methodology

Every prediction is evaluated when its horizon matures:

**Layer 1 — Outcome assignment** (nightly, no LLM)
- Fetches the actual closing price on the maturity date from Yahoo Finance
- Computes actual return: `(end_price − start_price) / start_price`
- Assigns a directional outcome: correct if the predicted direction matches the sign of the actual return
- Maps actual return to one of five buckets using the versioned, horizon-scaled edges the prediction was made under (see [Horizon-scaled return buckets](#horizon-scaled-return-buckets)); for 5d at version 1: strong\_down (<−5%), moderate\_down (−5% to −1%), flat (−1% to +1%), moderate\_up (+1% to +5%), strong\_up (>+5%)
- Computes Brier score and log-loss from the probability distribution the model provided at prediction time

**Layer 2 — Rolling metrics** (nightly, incremental)
- Aggregates L1 outcomes into directional accuracy, high/low conviction accuracy, Brier score, and log-loss
- Rolling metrics are stored as plain means; the breakdowns by prediction role (champion / fallback / challenger / legacy) and instrument type (stock vs ETF vs mutual fund …, with leveraged funds counted separately — Validation QA → *Instrument types*) are computed when read, along with horizon, ticker and model views
- Reference baselines are 0.25 for Brier score (coin-flip) and ln(2) ≈ 0.693 for log-loss; scorecards also compare against baselines computed on their own sample

**Layer 3 — Pattern analysis** (weekly)
- Statistical segment mining finds systematic biases (which horizons are weakest, which conditions the model over- or under-weights); a language model only narrates the segments that were statistically confirmed

Validation results are visible in the Validation tab of the dashboard. The Brier score and accuracy numbers are the only objective measure of how well the system is performing — check them before acting on any recommendation.

---

## How to interpret recommendations

The system outputs one of five labels: **STRONG\_BUY**, **BUY**, **HOLD**, **SELL**, **STRONG\_SELL**. These map from the composite score as instructed in the analyst prompt (the mapping is a prompt instruction; no code recomputes or enforces it):

| Composite (1–10) | Label |
|---|---|
| ≥ 7.5 | STRONG\_BUY |
| 6.0 – 7.4 | BUY |
| 4.0 – 5.9 | HOLD |
| 2.5 – 3.9 | SELL |
| < 2.5 | STRONG\_SELL |

**Confidence** (1–10) reflects analyst agreement, not the strength of the signal. A high-confidence HOLD is not a buy signal. A low-confidence STRONG\_BUY means the analysts disagreed significantly.

**Conviction score** per horizon reflects how decisive the model was within that time window. Low conviction with a spread probability distribution means the model is uncertain — treat those predictions as noise.

**Probability distribution** — each prediction includes a 5-bucket probability distribution over return ranges. A distribution that is spread across all five buckets (e.g., 20/20/20/20/20) means the model has essentially no view. A distribution concentrated in one or two buckets (e.g., 5/10/15/45/25) is a stronger signal, all else equal.

**Funds** — an ETF or fund is forecast from Research, Macro and News only; there is no Fundamental or Valuation score for it (stored as empty, never a 5/10 placeholder) and "no fundamentals" is not counted as a data gap. A leveraged or inverse fund (2x, 3x, −1x…) is flagged in its prompt and record (`leverage_factor`); expect its realised returns to be amplified.

**Data gaps** — if fundamentals or research data is missing for a ticker, the analyst for that domain is score-capped (typically at 5/10) and states "No data." A recommendation generated with two or more data gaps is substantially less reliable.

**Useful questions to ask before acting:**
- Is the prediction from the last day or week, or is it stale?
- What is the validation accuracy for this horizon over the last 60 days?
- Do all four analysts agree, or is one sharply diverging?
- Are there upcoming FOMC decisions, earnings, or macro releases that the model may not yet have priced in?
- What is the macro regime? A RISK\_OFF or HIGH\_VOLATILITY regime degrades the reliability of bullish signals significantly.

---

## Financial disclaimer

**This software is for informational and educational purposes only. It is not investment advice, and nothing generated by this system should be interpreted as a recommendation to buy, sell, or hold any security.**

- This tool is not registered with the SEC, FINRA, or any other regulatory body.
- The authors of this software are not registered investment advisers, broker-dealers, or financial planners.
- Outputs are generated by large language models that can hallucinate, misinterpret data, or produce confidently wrong conclusions.
- Historical validation accuracy does not guarantee future performance. Financial markets are non-stationary; past patterns break without warning.
- This system has no knowledge of your personal financial situation, risk tolerance, tax obligations, investment horizon, or liquidity needs.
- You are solely responsible for any investment decisions you make. Consult a licensed financial adviser before acting on any output from this system.

**Use at your own risk.**
