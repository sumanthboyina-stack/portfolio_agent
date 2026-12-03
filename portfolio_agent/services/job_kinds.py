"""
The ONLY things the worker may run (requirement 19). A job kind is an enum value; each maps to a CONSTANT argv tail (a pipeline CLI mode) or to a
fixed `module:function` the worker imports. Nothing a client sends ever reaches an argv, a shell string, an import path or a log filename.

Pipeline jobs run through the `main.py` entrypoint in their own process, not as an in-process call: the pipeline reads PIPELINE_RUN_ID at import
time and keeps process-global state, so one process per run is what keeps two runs' logs and progress rows from mixing.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class JobKind(str, Enum):
    MORNING = "morning"
    INTRADAY = "intraday"
    EVENING = "evening"
    DAILY = "daily"
    DAILY_FORCE_ALL = "daily_force_all"
    FUNDAMENTALS = "fundamentals"
    RESEARCH = "research"
    NEWS = "news"
    WEEKLY = "weekly"
    REFRESH_PRICES = "refresh_prices"
    REPAIR_HISTORY = "repair_history"
    BACKFILL_PRICE_HISTORY = "backfill_price_history"


@dataclass(frozen=True)
class KindSpec:
    kind: JobKind
    title: str
    description: str
    log_label: str                          # the <kind> part of YYYYMMDD_HHMMSS_<kind>.log (history already parses these)
    cli: tuple[str, ...] | None = None      # constant arguments to main.py
    func: str | None = None                 # "module:function", run by worker.func


SPECS: dict[JobKind, KindSpec] = {s.kind: s for s in (
    KindSpec(JobKind.MORNING, "Morning", "Event detection + scheduled/event APEX predictions", "morning", cli=("--batch", "morning")),
    KindSpec(JobKind.INTRADAY, "Intraday", "Event check + News/Research/Fundamentals/APEX for trending tickers", "intraday", cli=("--batch", "intraday")),
    KindSpec(JobKind.EVENING, "Evening", "Validate matured predictions + recompute metrics + calibration + portfolio snapshot", "evening", cli=("--batch", "evening")),
    KindSpec(JobKind.DAILY, "Daily", "Event-driven daily run", "daily", cli=("--daily",)),
    KindSpec(JobKind.DAILY_FORCE_ALL, "Full Daily", "News + Research + Fundamentals + APEX (all tickers)", "daily", cli=("--daily", "--force-all")),
    KindSpec(JobKind.FUNDAMENTALS, "Fundamentals", "Fundamentals only", "fundamentals", cli=("--daily-fundamentals",)),
    KindSpec(JobKind.RESEARCH, "Research", "Research only", "research", cli=("--daily-research",)),
    KindSpec(JobKind.NEWS, "News", "News triage + news agent only", "news", cli=("--daily-news",)),
    KindSpec(JobKind.WEEKLY, "Weekly Analysis", "LLM pattern analysis of wrong predictions", "weekly", cli=("--weekly-analysis",)),
    KindSpec(JobKind.REFRESH_PRICES, "Refresh prices", "Re-fetch the latest close for every holding (all owners)", "refresh_prices",
             func="portfolio_agent.tools.holdings_prices:refresh_holding_prices"),
    KindSpec(JobKind.REPAIR_HISTORY, "Repair legacy history", "Attribute legacy broker-grain history rows to their account", "repair_history",
             func="portfolio_agent.tools.holdings_db:repair_legacy_history"),
    KindSpec(JobKind.BACKFILL_PRICE_HISTORY, "Estimate missing history", "Backfill missing position-day price rows", "backfill_price_history",
             func="portfolio_agent.tools.holdings_prices:backfill_missing_price_snapshots"),
)}
assert set(SPECS) == set(JobKind)


def spec_for(kind: str) -> KindSpec:
    """Raises ValueError for anything that is not an enum VALUE (case-sensitive, exact)."""
    try:
        return SPECS[JobKind(kind)]
    except ValueError:
        raise ValueError("unknown job kind") from None
