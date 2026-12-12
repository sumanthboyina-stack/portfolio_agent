"""
Typed domain models for the portfolio intelligence system.

Five core entities — all stdlib dataclasses (no extra dependencies):
  Holding              — one brokerage position
  FundamentalsSnapshot — EDGAR-derived financial metrics for one ticker
  ResearchSnapshot     — sell-side broker consensus + LLM summary
  NewsSummary          — daily news headline pair + sentiment for one ticker
  Prediction           — one APEX horizon prediction row
  UserProfile          — the single user_profile row (mandate limits + preferences)
  UserNotificationPrefs — the single user_notifications row (channel, thresholds, quiet hours)

Design:
  - DB read functions return typed models; write functions keep their existing
    flat-arg signatures (no breakage).
  - Dict-compat API (__getitem__, get, items) lets existing call-sites that use
    h["field"] or h.get("field") continue to work without changes.
  - to_dict() provides a clean dict for JSON serialisation.
"""

from __future__ import annotations

import os

import json
import math
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


# ── Shared parse helpers ───────────────────────────────────────────────────────

def _parse_json_list(raw: Any) -> list:
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    try:
        result = json.loads(raw)
        return result if isinstance(result, list) else [result]
    except (json.JSONDecodeError, TypeError):
        return []


def _parse_json_dict(raw: Any) -> dict:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (ValueError, TypeError):
        return None


def _safe_int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


# ── Dict-compat mixin ─────────────────────────────────────────────────────────
# Lets existing call-sites use h["field"] and h.get("field", default) unchanged.
# Attribute access (h.ticker) is preferred for new code.

class _DictCompat:
    def __getitem__(self, key: str):
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key) from None

    def get(self, key: str, default=None):
        return getattr(self, key, default)

    def items(self):
        return self.to_dict().items()

    def to_dict(self) -> dict:
        raise NotImplementedError


# ── Holding ────────────────────────────────────────────────────────────────────

# The legacy single-operator owner id: the owner that the CLI / batch pipeline and the one-time backfills of pre-multi-user rows
# (watchlist, restricted list, profile, notifications, ...) resolve to. It is NOT used for web requests: the API takes the owner from the
# signed-in session (api/security/deps.py; a test enforces that api/ never references LOCAL_OWNER or local_context).
# Configure it per deployment with APEX_LOCAL_OWNER. It must equal the owner id already stamped on the existing rows (the `owner` of
# your admin's auth_users row), or that data will not be found. The default is the id this deployment was first created with.
LOCAL_OWNER = (os.environ.get("APEX_LOCAL_OWNER") or "sumanth_b").strip()


# ── Instrument & account taxonomy ──────────────────────────────────────────────
# The single definition of the vocabularies stored in instruments.instrument_type /
# instruments.asset_class and accounts.account_type. Values are the exact strings in the
# database; StrEnum members ARE str, so they compare and bind like plain strings.

class InstrumentType(StrEnum):
    STOCK = "STOCK"
    ETF = "ETF"
    ETN = "ETN"
    MUTUAL_FUND = "MUTUAL_FUND"
    MONEY_MARKET = "MONEY_MARKET"
    TARGET_DATE_FUND = "TARGET_DATE_FUND"
    BOND = "BOND"
    CIT = "CIT"                      # collective investment trust (e.g. 401k fund with no ticker)
    STABLE_VALUE = "STABLE_VALUE"    # 401(k) stable value fund: usually no ticker, cash-like, asset class FIXED_INCOME
    CASH = "CASH"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class AssetClass(StrEnum):
    US_EQUITY = "US_EQUITY"
    INTL_EQUITY = "INTL_EQUITY"
    FIXED_INCOME = "FIXED_INCOME"
    REAL_ESTATE = "REAL_ESTATE"
    COMMODITY = "COMMODITY"
    CASH = "CASH"
    MULTI_ASSET = "MULTI_ASSET"
    UNKNOWN = "UNKNOWN"


class AccountType(StrEnum):
    TAXABLE = "TAXABLE"
    TRADITIONAL_IRA = "TRADITIONAL_IRA"
    ROTH_IRA = "ROTH_IRA"
    ROLLOVER_IRA = "ROLLOVER_IRA"
    SEP_IRA = "SEP_IRA"
    K401 = "401K"
    ROTH_401K = "ROTH_401K"
    B403 = "403B"
    B457 = "457B"
    HSA = "HSA"
    PLAN_529 = "529"
    CASH = "CASH"
    OTHER = "OTHER"


class TaxTreatment(StrEnum):
    TAXABLE = "TAXABLE"
    TAX_DEFERRED = "TAX_DEFERRED"
    TAX_FREE = "TAX_FREE"


class HoldingsSource(StrEnum):
    SNAPSHOT = "snapshot"            # positions table is the source of truth (broker file / manual entry)
    LEDGER = "ledger"                # positions are derived from the transaction ledger (Step 4)


class LotMethod(StrEnum):
    """How a sale picks the tax lots it closes. The method in force when a sale is RECORDED is stored on that sale, so later changes to
    an account's or the default method never rewrite old sales."""
    FIFO = "FIFO"                    # oldest lot first
    LIFO = "LIFO"                    # newest lot first
    HIFO = "HIFO"                    # highest unit cost first (ties: older first)
    SPECIFIC = "SPECIFIC"            # the sale names its lots and quantities


class TransactionType(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    DEPOSIT = "DEPOSIT"              # cash in from outside
    WITHDRAWAL = "WITHDRAWAL"        # cash out to outside
    DIVIDEND = "DIVIDEND"
    INTEREST = "INTEREST"
    EMPLOYER_MATCH = "EMPLOYER_MATCH"
    FEE = "FEE"
    SPLIT = "SPLIT"                  # stock split / reverse split: share count and unit cost change, total basis does not
    OPENING_BALANCE = "OPENING_BALANCE"  # what an account held (shares at a unit cost, or cash) the day it became ledger-managed: NOT a trade
    VOID = "VOID"                    # cancels an earlier transaction (the ledger itself is never edited)


LOT_METHODS = frozenset(m.value for m in LotMethod)
DEFAULT_LOT_METHOD = LotMethod.FIFO.value


class ClassificationSource(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"                # a person's override: automatic classification never overwrites it


class RiskProfile(StrEnum):
    """The three investor profiles. Everyone starts as MODERATE; the quiz and a direct pick are both optional."""
    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    AGGRESSIVE = "AGGRESSIVE"


class ProfileSource(StrEnum):
    DEFAULT = "DEFAULT"              # nothing chosen: MODERATE
    QUIZ = "QUIZ"                    # the 3-question quiz decided it
    PICKED = "PICKED"                # the user chose a profile directly


class LimitsSource(StrEnum):
    PROFILE = "profile"              # numeric limits come from risk_profile_settings for the user's profile
    CUSTOM = "custom"                # the user's own user_profile numbers win (what every existing user has)


class GoalType(StrEnum):
    RETIREMENT = "RETIREMENT"
    HOUSE = "HOUSE"
    EDUCATION = "EDUCATION"
    OTHER = "OTHER"                  # the emergency reserve is deliberately NOT a goal: it is one dollar amount


class GoalStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DONE = "DONE"


class HealthStatus(StrEnum):
    """Result of one Portfolio Health check. UNKNOWN means the data to judge it is missing — never read as GOOD."""
    GOOD = "GOOD"
    WATCH = "WATCH"
    ACTION = "ACTION"
    UNKNOWN = "UNKNOWN"


HEALTH_STATUSES = tuple(m.value for m in HealthStatus)

RISK_PROFILES = tuple(m.value for m in RiskProfile)            # ordered most conservative -> most aggressive
PROFILE_SOURCES = frozenset(m.value for m in ProfileSource)
LIMITS_SOURCES = frozenset(m.value for m in LimitsSource)
GOAL_TYPES = frozenset(m.value for m in GoalType)
GOAL_STATUSES = frozenset(m.value for m in GoalStatus)
# Asset classes a target allocation may use. MULTI_ASSET and UNKNOWN are "looked through" (a target-date fund is
# counted by what it holds), never targeted themselves.
ALLOCATION_ASSET_CLASSES = tuple(m.value for m in AssetClass if m not in (AssetClass.MULTI_ASSET, AssetClass.UNKNOWN))

INSTRUMENT_TYPES = frozenset(m.value for m in InstrumentType)
ASSET_CLASSES = frozenset(m.value for m in AssetClass)
ACCOUNT_TYPES = tuple(m.value for m in AccountType)
HOLDINGS_SOURCES = frozenset(m.value for m in HoldingsSource)

# Pooled-fund types: no company fundamentals / EDGAR filings exist for them (used by Step 3 routing).
FUND_INSTRUMENT_TYPES = frozenset({InstrumentType.ETF, InstrumentType.ETN, InstrumentType.MUTUAL_FUND,
                                   InstrumentType.TARGET_DATE_FUND})
RECLASSIFY_AFTER_DAYS = 30           # an automatic classification older than this is re-checked

# What the prediction pipeline does with each kind of security (Step 3):
#   NO_PREDICTION_TYPES       never predicted — there is nothing to forecast (cash, a ticker-less fund).
#   FUND_INSTRUMENT_TYPES     predicted, but the company-fundamentals and DCF-valuation sources have weight 0 and are
#                             never run or scored (a fund has no income statement; a 5/10 placeholder would just drag
#                             its composite toward neutral).
#   NO_COMPANY_FILINGS_TYPES  no EDGAR filings / 8-K guidance to fetch: the funds above plus cash and CITs.
# A STOCK, UNKNOWN (with a price), BOND or OTHER keeps the unchanged stock path.
NO_PREDICTION_TYPES = frozenset({InstrumentType.CASH, InstrumentType.MONEY_MARKET, InstrumentType.CIT,
                                 InstrumentType.STABLE_VALUE})
NO_COMPANY_FILINGS_TYPES = frozenset(FUND_INSTRUMENT_TYPES | NO_PREDICTION_TYPES)

# Instruments with no exchange ticker (401k collective trusts) are keyed "CIT:<slug>". That key is a
# private identifier, never a market symbol: nothing fetches prices or runs predictions for it.
SYNTHETIC_TICKER_PREFIX = "CIT:"


def is_synthetic_ticker(ticker: str | None) -> bool:
    return (ticker or "").upper().startswith(SYNTHETIC_TICKER_PREFIX)


def synthetic_cit_ticker(plan_name: str, fund_name: str) -> str:
    """Stable synthetic key for a ticker-less fund: ``CIT:<PLAN>-<FUND>`` (upper-case slug)."""
    def _slug(s: str) -> str:
        return re.sub(r"[^A-Z0-9]+", "-", (s or "").upper()).strip("-")
    plan, fund = _slug(plan_name), _slug(fund_name)
    if not fund:
        raise ValueError("a fund name is required to key a fund with no ticker")
    return f"{SYNTHETIC_TICKER_PREFIX}{plan}-{fund}" if plan else f"{SYNTHETIC_TICKER_PREFIX}{fund}"


_TAX_TREATMENT = {
    AccountType.TAXABLE: TaxTreatment.TAXABLE,
    AccountType.CASH: TaxTreatment.TAXABLE,
    AccountType.TRADITIONAL_IRA: TaxTreatment.TAX_DEFERRED,
    AccountType.ROLLOVER_IRA: TaxTreatment.TAX_DEFERRED,
    AccountType.SEP_IRA: TaxTreatment.TAX_DEFERRED,
    AccountType.K401: TaxTreatment.TAX_DEFERRED,
    AccountType.B403: TaxTreatment.TAX_DEFERRED,
    AccountType.B457: TaxTreatment.TAX_DEFERRED,
    AccountType.ROTH_IRA: TaxTreatment.TAX_FREE,
    AccountType.ROTH_401K: TaxTreatment.TAX_FREE,
    AccountType.HSA: TaxTreatment.TAX_FREE,        # tax-free when used for qualified medical expenses
    AccountType.PLAN_529: TaxTreatment.TAX_FREE,   # tax-free when used for qualified education expenses
}


def tax_treatment(account_type: str | None) -> TaxTreatment | None:
    """
    Tax treatment implied by an account type. Derived, not stored: it is a pure function of
    account_type, so a stored copy could only ever drift from it. None for an unset/unknown type and
    for OTHER (can't be known); callers must not assume taxable.
    """
    try:
        return _TAX_TREATMENT.get(AccountType(account_type or ""))
    except ValueError:
        return None


def normalize_account_type(value: Any, name: str = "", default: str | None = AccountType.TAXABLE) -> str | None:
    """
    Map any account-type string (a parser's output, an old free-text value, a nickname) to an
    AccountType value. An exact enum value wins; otherwise keywords in the value or *name* decide, most
    specific first ("Roth 401(k)" -> ROTH_401K, "Rollover IRA" -> ROLLOVER_IRA; the legacy "IRA" ->
    TRADITIONAL_IRA). Nothing recognisable -> *default* (TAXABLE for importers; None to leave unset).
    """
    raw = re.sub(r"[\s\-]+", "_", str(value or "").strip().upper())
    if raw in ACCOUNT_TYPES:
        return raw
    text = f"{raw} {name or ''}".upper().replace("_", " ")
    has = lambda pat: re.search(pat, text) is not None
    if has(r"ROTH") and has(r"\b(401|403|457)"):
        return AccountType.ROTH_401K.value
    if has(r"ROTH"):
        return AccountType.ROTH_IRA.value
    if has(r"\b403\s*\(?B"):
        return AccountType.B403.value
    if has(r"\b457"):
        return AccountType.B457.value
    if has(r"\b401"):
        return AccountType.K401.value
    if has(r"\bHSA\b|HEALTH SAVINGS"):
        return AccountType.HSA.value
    if has(r"\b529\b"):
        return AccountType.PLAN_529.value
    if has(r"\bSEP\b"):
        return AccountType.SEP_IRA.value
    if has(r"ROLLOVER"):
        return AccountType.ROLLOVER_IRA.value
    if has(r"\bIRA\b|TRADITIONAL|\bTRAD\b"):
        return AccountType.TRADITIONAL_IRA.value
    if raw in ("OTHER", "UNKNOWN"):
        return AccountType.OTHER.value
    return default if default is None else str(default)


_ASSET_CLASS_KEYWORDS = (          # first match wins; checked against the lower-cased legacy text
    (("cash", "money market", "money_market"), AssetClass.CASH),
    (("fixed", "bond", "treasur", "debt"), AssetClass.FIXED_INCOME),
    (("real estate", "real_estate", "reit"), AssetClass.REAL_ESTATE),
    (("commodit", "gold", "silver", "crude"), AssetClass.COMMODITY),
    (("multi", "allocation", "balanced", "target"), AssetClass.MULTI_ASSET),
    (("intl", "international", "foreign", "emerging", "global ex", "ex-us", "ex us"), AssetClass.INTL_EQUITY),
    (("us equity", "us_equity", "u.s.", "domestic", "equity", "stock", "large cap", "small cap", "mid cap"), AssetClass.US_EQUITY),
)


def map_legacy_asset_class(text: str | None) -> str:
    """Free-text asset_class (any earlier value) -> AssetClass value; anything unmappable -> UNKNOWN."""
    t = (text or "").strip()
    if not t:
        return AssetClass.UNKNOWN.value
    if t.upper() in ASSET_CLASSES:
        return t.upper()
    low = t.lower()
    for keys, cls in _ASSET_CLASS_KEYWORDS:
        if any(k in low for k in keys):
            return cls.value
    return AssetClass.UNKNOWN.value


@dataclass
class Holding(_DictCompat):
    """One position row as read from the `holdings` view (id = position_id)."""
    ticker: str
    id: int | None = None
    description: str | None = None
    shares: float | None = None
    avg_cost: float | None = None
    cost_basis_total: float | None = None
    current_price: float | None = None
    current_value: float | None = None
    account_name: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    broker: str | None = None
    sector: str | None = None
    as_of_date: str | None = None
    synced_at: str | None = None
    price_as_of: str | None = None   # trading date current_price was observed
    account_id: int | None = None    # accounts.account_id — the account's real identity
    portfolio_id: int | None = None
    version: int | None = None       # optimistic-concurrency token for set_position()
    source_import_id: int | None = None
    instrument_id: int | None = None  # instruments.instrument_id — the security's permanent identity
    instrument_type: str | None = None   # InstrumentType value (UNKNOWN until classified)
    asset_class: str | None = None       # AssetClass value
    sub_asset_class: str | None = None
    leverage_factor: float | None = None  # 1.0 normal, 2.0 / 3.0 leveraged, negative = inverse
    proxy_ticker: str | None = None       # analytics-only stand-in for a ticker-less fund; never a holding
    classification_source: str | None = None  # 'auto' or 'manual' (a person's override)
    vested_value: float | None = None     # retirement plans: the vested part of current_value, when a statement states it (None = not stated)

    def __post_init__(self) -> None:
        self.ticker = self.ticker.upper()

    @classmethod
    def from_db_row(cls, row: dict) -> "Holding":
        return cls(
            ticker=row["ticker"],
            id=row.get("id"),
            description=row.get("description"),
            shares=_safe_float(row.get("shares")),
            avg_cost=_safe_float(row.get("avg_cost")),
            cost_basis_total=_safe_float(row.get("cost_basis_total")),
            current_price=_safe_float(row.get("current_price")),
            current_value=_safe_float(row.get("current_value")),
            account_name=row.get("account_name"),
            account_number=row.get("account_number"),
            account_type=row.get("account_type"),
            broker=row.get("broker"),
            sector=row.get("sector"),
            as_of_date=row.get("as_of_date"),
            synced_at=row.get("synced_at"),
            price_as_of=row.get("price_as_of"),
            account_id=_safe_int(row.get("account_id")),
            portfolio_id=_safe_int(row.get("portfolio_id")),
            version=_safe_int(row.get("version")),
            source_import_id=_safe_int(row.get("source_import_id")),
            instrument_id=_safe_int(row.get("instrument_id")),
            instrument_type=row.get("instrument_type"),
            asset_class=row.get("asset_class"),
            sub_asset_class=row.get("sub_asset_class"),
            leverage_factor=_safe_float(row.get("leverage_factor")),
            proxy_ticker=row.get("proxy_ticker"),
            classification_source=row.get("classification_source"),
            vested_value=_safe_float(row.get("vested_value")),
        )

    @property
    def unrealized_gain_loss(self) -> float | None:
        if self.current_value is not None and self.cost_basis_total is not None:
            return round(self.current_value - self.cost_basis_total, 2)
        return None

    @property
    def unrealized_gain_loss_pct(self) -> float | None:
        if self.cost_basis_total and self.cost_basis_total > 0 and self.current_value is not None:
            return round(
                (self.current_value - self.cost_basis_total) / self.cost_basis_total * 100, 2
            )
        return None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticker": self.ticker,
            "description": self.description,
            "shares": self.shares,
            "avg_cost": self.avg_cost,
            "cost_basis_total": self.cost_basis_total,
            "current_price": self.current_price,
            "current_value": self.current_value,
            "account_name": self.account_name,
            "account_number": self.account_number,
            "account_type": self.account_type,
            "broker": self.broker,
            "sector": self.sector,
            "as_of_date": self.as_of_date,
            "synced_at": self.synced_at,
            "price_as_of": self.price_as_of,
            "account_id": self.account_id,
            "instrument_id": self.instrument_id,
            "instrument_type": self.instrument_type,
            "asset_class": self.asset_class,
            "sub_asset_class": self.sub_asset_class,
            "leverage_factor": self.leverage_factor,
            "proxy_ticker": self.proxy_ticker,
            "classification_source": self.classification_source,
            "vested_value": self.vested_value,
            "version": self.version,
            "unrealized_gain_loss": self.unrealized_gain_loss,
            "unrealized_gain_loss_pct": self.unrealized_gain_loss_pct,
        }


# ── UserProfile ────────────────────────────────────────────────────────────────

# Horizon labels as stored in user_profile.preferred_horizons; days = int(label[:-1]).
ALL_HORIZON_LABELS = ("5d", "21d", "63d", "250d")


@dataclass
class UserProfile(_DictCompat):
    """The single user_profile row: identity, mandate limits, preferences."""
    id: int = 1
    display_name: str | None = None
    base_currency: str = "USD"
    timezone: str = "America/Chicago"
    max_sector_pct: float = 25.0
    max_issuer_pct: float = 15.0
    max_per_candidate_pct_of_cash: float = 0.4
    max_post_trade_position_pct: float = 0.15
    sector_exclusions: list = field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None
    # compliance
    employer: str | None = None
    pre_clearance_required: bool = True
    blackout_start: str | None = None   # ISO date, inclusive
    blackout_end: str | None = None     # ISO date, inclusive
    disclaimer_accepted_at: str | None = None
    # horizons the user wants generated/shown; default = all four (no filtering)
    preferred_horizons: list = field(default_factory=lambda: list(ALL_HORIZON_LABELS))
    owner: str | None = None
    # Where the numeric limits above come from: 'profile' (risk_profile_settings for the user's investor profile) or
    # 'custom' (the max_* numbers on this row). A bare UserProfile() is 'custom': its numbers are the ones in force.
    limits_source: str = "custom"
    version: int = 1                    # optimistic-concurrency token (API ETag)

    @classmethod
    def from_db_row(cls, row: dict) -> "UserProfile":
        defaults = cls()

        def _num(key: str, default: float) -> float:
            # NULL falls back to the default; an explicit 0.0 is kept as-is.
            v = _safe_float(row.get(key))
            return default if v is None else v

        return cls(
            id=row.get("id") or 1,
            display_name=row.get("display_name"),
            base_currency=row.get("base_currency") or defaults.base_currency,
            timezone=row.get("timezone") or defaults.timezone,
            max_sector_pct=_num("max_sector_pct", defaults.max_sector_pct),
            max_issuer_pct=_num("max_issuer_pct", defaults.max_issuer_pct),
            max_per_candidate_pct_of_cash=_num(
                "max_per_candidate_pct_of_cash", defaults.max_per_candidate_pct_of_cash
            ),
            max_post_trade_position_pct=_num(
                "max_post_trade_position_pct", defaults.max_post_trade_position_pct
            ),
            sector_exclusions=_parse_json_list(row.get("sector_exclusions")),
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
            employer=row.get("employer"),
            pre_clearance_required=(
                defaults.pre_clearance_required
                if row.get("pre_clearance_required") is None
                else bool(row.get("pre_clearance_required"))
            ),
            blackout_start=row.get("blackout_start") or None,
            blackout_end=row.get("blackout_end") or None,
            disclaimer_accepted_at=row.get("disclaimer_accepted_at") or None,
            # NULL (pre-migration row) → all horizons; an explicit list is kept as-is
            preferred_horizons=(
                list(ALL_HORIZON_LABELS)
                if row.get("preferred_horizons") is None
                else _parse_json_list(row.get("preferred_horizons"))
            ),
            owner=row.get("owner"),
            limits_source=row.get("limits_source") or defaults.limits_source,
            version=_safe_int(row.get("version")) or 1,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "base_currency": self.base_currency,
            "timezone": self.timezone,
            "max_sector_pct": self.max_sector_pct,
            "max_issuer_pct": self.max_issuer_pct,
            "max_per_candidate_pct_of_cash": self.max_per_candidate_pct_of_cash,
            "max_post_trade_position_pct": self.max_post_trade_position_pct,
            "sector_exclusions": self.sector_exclusions,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "employer": self.employer,
            "pre_clearance_required": self.pre_clearance_required,
            "blackout_start": self.blackout_start,
            "blackout_end": self.blackout_end,
            "disclaimer_accepted_at": self.disclaimer_accepted_at,
            "preferred_horizons": self.preferred_horizons,
            "owner": self.owner,
            "limits_source": self.limits_source,
        }


# ── UserNotificationPrefs ──────────────────────────────────────────────────────

NOTIFICATION_CHANNELS = ("none", "email", "slack")     # the LEGACY single channel column (deprecated; routing replaces it)


class Channel(StrEnum):
    """Where a notification can be delivered. Only ACTIVE_CHANNELS have a sender; the rest are reserved."""
    EMAIL = "EMAIL"
    PUSH = "PUSH"              # phone push through ntfy
    WHATSAPP = "WHATSAPP"      # stub: no sender yet
    SMS = "SMS"                # stub: no sender yet
    SLACK = "SLACK"            # kept for compatibility with the legacy 'slack' value; no sender


class AlertCategory(StrEnum):
    """What a notification is about — routing is chosen per category."""
    MARKET_EVENT = "MARKET_EVENT"
    PORTFOLIO_HEALTH = "PORTFOLIO_HEALTH"
    COMPLIANCE = "COMPLIANCE"
    DAILY_DIGEST = "DAILY_DIGEST"
    SYSTEM = "SYSTEM"


class ContentLevel(StrEnum):
    BRIEF = "BRIEF"            # no amounts, position sizes or portfolio values: safe on a lock screen
    DETAILED = "DETAILED"      # may include them (email only; push is always BRIEF)


class QuietMode(StrEnum):
    SUPPRESS = "SUPPRESS"      # drop what arrives in quiet hours
    DEFER = "DEFER"            # hold it and send when quiet hours end


ACTIVE_CHANNELS = frozenset({Channel.EMAIL, Channel.PUSH})       # the only channels that can deliver today
CHANNELS = tuple(m.value for m in Channel)
ALERT_CATEGORIES = tuple(m.value for m in AlertCategory)
CONTENT_LEVELS = tuple(m.value for m in ContentLevel)
QUIET_MODES = tuple(m.value for m in QuietMode)


@dataclass
class UserNotificationPrefs(_DictCompat):
    """The single user_notifications row: personal filter on event notifications."""
    id: int = 1
    channel: str = "none"
    min_severity_threshold: int = 3
    min_conviction_threshold: int | None = None
    quiet_hours_start: str | None = None   # "HH:MM" in the profile's timezone
    quiet_hours_end: str | None = None     # "HH:MM"; start > end spans midnight
    created_at: str | None = None
    updated_at: str | None = None
    content_level: str = "BRIEF"           # BRIEF | DETAILED (push is always BRIEF)
    quiet_hours_mode: str = "DEFER"        # DEFER | SUPPRESS
    digest_time: str = "07:30"             # "HH:MM" in the profile's timezone

    @classmethod
    def from_db_row(cls, row: dict) -> "UserNotificationPrefs":
        defaults = cls()
        sev = _safe_int(row.get("min_severity_threshold"))
        return cls(
            id=row.get("id") or 1,
            channel=row.get("channel") or defaults.channel,
            min_severity_threshold=defaults.min_severity_threshold if sev is None else sev,
            min_conviction_threshold=_safe_int(row.get("min_conviction_threshold")),
            quiet_hours_start=row.get("quiet_hours_start") or None,
            quiet_hours_end=row.get("quiet_hours_end") or None,
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
            content_level=row.get("content_level") or defaults.content_level,
            quiet_hours_mode=row.get("quiet_hours_mode") or defaults.quiet_hours_mode,
            digest_time=row.get("digest_time") or defaults.digest_time,
        )

    @property
    def enabled(self) -> bool:
        """The LEGACY gate (deprecated): the old single channel is not 'none'. New code reads routing."""
        return self.channel != "none"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "channel": self.channel,
            "min_severity_threshold": self.min_severity_threshold,
            "min_conviction_threshold": self.min_conviction_threshold,
            "quiet_hours_start": self.quiet_hours_start,
            "quiet_hours_end": self.quiet_hours_end,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "content_level": self.content_level,
            "quiet_hours_mode": self.quiet_hours_mode,
            "digest_time": self.digest_time,
        }


# ── AccessRequest ──────────────────────────────────────────────────────────────

@dataclass
class AccessRequest(_DictCompat):
    """One access_requests row: an uninvited visitor's request to be added to
    the auth allow-list. See portfolio_agent/tools/access_requests_db.py."""
    id: int
    name: str
    email: str
    message: str = ""
    status: str = "pending"
    created_at: str | None = None
    reviewed_at: str | None = None

    @classmethod
    def from_db_row(cls, row: dict) -> "AccessRequest":
        return cls(
            id=row["id"],
            name=row["name"],
            email=row["email"],
            message=row.get("message") or "",
            status=row.get("status") or "pending",
            created_at=row.get("created_at"),
            reviewed_at=row.get("reviewed_at"),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "message": self.message,
            "status": self.status,
            "created_at": self.created_at,
            "reviewed_at": self.reviewed_at,
        }


# ── AuthUser ───────────────────────────────────────────────────────────────────

@dataclass
class AuthUser(_DictCompat):
    """One auth_users row: an invited login, bound to an OIDC identity after
    first sign-in. See portfolio_agent/tools/auth_users_db.py."""
    id: int
    email: str
    owner: str
    role: str = "member"
    enabled: bool = True
    issuer: str | None = None
    subject: str | None = None
    created_at: str | None = None
    last_login_at: str | None = None

    @classmethod
    def from_db_row(cls, row: dict) -> "AuthUser":
        return cls(
            id=row["id"],
            email=row["email"],
            owner=row["owner"],
            role=row.get("role") or "member",
            enabled=bool(row.get("enabled", 1)),
            issuer=row.get("issuer"),
            subject=row.get("subject"),
            created_at=row.get("created_at"),
            last_login_at=row.get("last_login_at"),
        )

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "owner": self.owner,
            "role": self.role,
            "enabled": self.enabled,
            "issuer": self.issuer,
            "subject": self.subject,
            "created_at": self.created_at,
            "last_login_at": self.last_login_at,
        }


# ── FundamentalsSnapshot ───────────────────────────────────────────────────────

@dataclass
class FundamentalsSnapshot(_DictCompat):
    """EDGAR-derived financial metrics for one ticker (one row per filing date)."""
    ticker: str
    as_of_date: str
    id: int | None = None
    filing_type: str = ""
    filing_date: str = ""
    revenue_growth_yoy_pct: float | None = None
    net_margin: float | None = None
    fcf: float | None = None
    debt_to_equity: float | None = None
    fundamental_score: int | None = None
    key_strengths: list[str] = field(default_factory=list)
    key_risks: list[str] = field(default_factory=list)
    summary: str = ""
    raw_filing_ref: str = ""
    model_name: str | None = None
    model_provider: str | None = None
    updated_at: str | None = None
    guidance_text: str | None = None
    guidance_date: str | None = None
    guidance_direction: str | None = None  # raised | maintained | lowered | withdrawn | none

    def __post_init__(self) -> None:
        self.ticker = self.ticker.upper()

    @classmethod
    def from_db_row(cls, row: dict) -> "FundamentalsSnapshot":
        return cls(
            ticker=row["ticker"],
            as_of_date=row.get("as_of_date") or "",
            id=row.get("id"),
            filing_type=row.get("filing_type") or "",
            filing_date=row.get("filing_date") or "",
            revenue_growth_yoy_pct=_safe_float(row.get("revenue_growth_yoy_pct")),
            net_margin=_safe_float(row.get("net_margin")),
            fcf=_safe_float(row.get("fcf")),
            debt_to_equity=_safe_float(row.get("debt_to_equity")),
            fundamental_score=_safe_int(row.get("fundamental_score")),
            key_strengths=_parse_json_list(row.get("key_strengths")),
            key_risks=_parse_json_list(row.get("key_risks")),
            summary=row.get("summary") or "",
            raw_filing_ref=row.get("raw_filing_ref") or "",
            model_name=row.get("model_name"),
            model_provider=row.get("model_provider"),
            updated_at=row.get("updated_at"),
            guidance_text=row.get("guidance_text"),
            guidance_date=row.get("guidance_date"),
            guidance_direction=row.get("guidance_direction"),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticker": self.ticker,
            "as_of_date": self.as_of_date,
            "filing_type": self.filing_type,
            "filing_date": self.filing_date,
            "revenue_growth_yoy_pct": self.revenue_growth_yoy_pct,
            "net_margin": self.net_margin,
            "fcf": self.fcf,
            "debt_to_equity": self.debt_to_equity,
            "fundamental_score": self.fundamental_score,
            "key_strengths": self.key_strengths,
            "key_risks": self.key_risks,
            "summary": self.summary,
            "raw_filing_ref": self.raw_filing_ref,
            "model_name": self.model_name,
            "model_provider": self.model_provider,
            "updated_at": self.updated_at,
            "guidance_text": self.guidance_text,
            "guidance_date": self.guidance_date,
            "guidance_direction": self.guidance_direction,
        }


# ── ResearchSnapshot ───────────────────────────────────────────────────────────

@dataclass
class ResearchSnapshot(_DictCompat):
    """Sell-side broker consensus + LLM summary (one row per ticker)."""
    ticker: str
    id: int | None = None
    raw_fetched_at: str | None = None
    consensus: str = ""
    consensus_mean: float | None = None
    num_analysts: int | None = None
    price_target_avg: float | None = None
    price_target_median: float | None = None
    price_target_high: float | None = None
    price_target_low: float | None = None
    current_price: float | None = None
    upside_to_mean_pct: float | None = None
    latest_upgrade_date: str = ""
    recent_upgrades: list[dict] = field(default_factory=list)
    quarterly_ratings: list[dict] = field(default_factory=list)
    rec_trend: list[dict] = field(default_factory=list)
    finnhub_pt: dict | None = None
    last_llm_run_date: str | None = None
    highlights: list[str] = field(default_factory=list)
    research_score: int | None = None
    summary: str = ""
    model_name: str | None = None
    model_provider: str | None = None
    updated_at: str | None = None

    def __post_init__(self) -> None:
        self.ticker = self.ticker.upper()

    @classmethod
    def from_db_row(cls, row: dict) -> "ResearchSnapshot":
        return cls(
            ticker=row["ticker"],
            id=row.get("id"),
            raw_fetched_at=row.get("as_of_date") or row.get("raw_fetched_at"),
            consensus=row.get("consensus") or "",
            consensus_mean=_safe_float(row.get("consensus_mean")),
            num_analysts=_safe_int(row.get("num_analysts")),
            price_target_avg=_safe_float(row.get("price_target_avg")),
            price_target_median=_safe_float(row.get("price_target_median")),
            price_target_high=_safe_float(row.get("price_target_high")),
            price_target_low=_safe_float(row.get("price_target_low")),
            current_price=_safe_float(row.get("current_price")),
            upside_to_mean_pct=_safe_float(row.get("upside_to_mean_pct")),
            latest_upgrade_date=row.get("latest_upgrade_date") or "",
            recent_upgrades=_parse_json_list(row.get("recent_upgrades")),
            quarterly_ratings=_parse_json_list(row.get("quarterly_ratings")),
            rec_trend=_parse_json_list(row.get("rec_trend")),
            finnhub_pt=_parse_json_dict(row.get("finnhub_pt")) or None,
            last_llm_run_date=row.get("last_llm_run_date"),
            highlights=_parse_json_list(row.get("highlights")),
            research_score=_safe_int(row.get("research_score")),
            summary=row.get("summary") or "",
            model_name=row.get("model_name"),
            model_provider=row.get("model_provider"),
            updated_at=row.get("updated_at"),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticker": self.ticker,
            "raw_fetched_at": self.raw_fetched_at,
            "consensus": self.consensus,
            "consensus_mean": self.consensus_mean,
            "num_analysts": self.num_analysts,
            "price_target_avg": self.price_target_avg,
            "price_target_median": self.price_target_median,
            "price_target_high": self.price_target_high,
            "price_target_low": self.price_target_low,
            "current_price": self.current_price,
            "upside_to_mean_pct": self.upside_to_mean_pct,
            "latest_upgrade_date": self.latest_upgrade_date,
            "recent_upgrades": self.recent_upgrades,
            "quarterly_ratings": self.quarterly_ratings,
            "rec_trend": self.rec_trend,
            "finnhub_pt": self.finnhub_pt,
            "last_llm_run_date": self.last_llm_run_date,
            "highlights": self.highlights,
            "research_score": self.research_score,
            "summary": self.summary,
            "model_name": self.model_name,
            "model_provider": self.model_provider,
            "updated_at": self.updated_at,
        }


# ── NewsSummary ────────────────────────────────────────────────────────────────

@dataclass
class NewsSummary(_DictCompat):
    """Daily news headline pair + sentiment for one ticker (one row per ticker per day)."""
    ticker: str
    date: str
    id: int | None = None
    headline_1: str = ""
    headline_2: str = ""
    sentiment: str = "NEUTRAL"    # POSITIVE | NEUTRAL | NEGATIVE
    sentiment_score: float = 0.0  # -1.0 to 1.0
    top_themes: list[str] = field(default_factory=list)
    trending: str = ""
    source: str = ""
    model_name: str | None = None
    model_provider: str | None = None
    updated_at: str | None = None

    _VALID_SENTIMENTS = frozenset({"POSITIVE", "NEUTRAL", "NEGATIVE"})

    def __post_init__(self) -> None:
        self.ticker = self.ticker.upper()
        if self.sentiment not in self._VALID_SENTIMENTS:
            self.sentiment = "NEUTRAL"
        self.sentiment_score = max(-1.0, min(1.0, float(self.sentiment_score)))

    @classmethod
    def from_db_row(cls, row: dict) -> "NewsSummary":
        raw = row.get("top_themes")
        if isinstance(raw, list):
            themes = raw
        elif isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                themes = parsed if isinstance(parsed, list) else [str(parsed)]
            except (json.JSONDecodeError, ValueError):
                themes = [t.strip() for t in raw.split(",") if t.strip()]
        else:
            themes = []

        return cls(
            ticker=row["ticker"],
            date=row.get("date") or "",
            id=row.get("id"),
            headline_1=row.get("headline_1") or "",
            headline_2=row.get("headline_2") or "",
            sentiment=row.get("sentiment") or "NEUTRAL",
            sentiment_score=float(row.get("sentiment_score") or 0.0),
            top_themes=themes,
            trending=row.get("trending") or "",
            source=row.get("source") or "",
            model_name=row.get("model_name"),
            model_provider=row.get("model_provider"),
            updated_at=row.get("updated_at"),
        )

    @property
    def is_positive(self) -> bool:
        return self.sentiment == "POSITIVE"

    @property
    def is_negative(self) -> bool:
        return self.sentiment == "NEGATIVE"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticker": self.ticker,
            "date": self.date,
            "headline_1": self.headline_1,
            "headline_2": self.headline_2,
            "sentiment": self.sentiment,
            "sentiment_score": self.sentiment_score,
            "top_themes": self.top_themes,
            "trending": self.trending,
            "source": self.source,
            "model_name": self.model_name,
            "model_provider": self.model_provider,
            "updated_at": self.updated_at,
        }


# ── HorizonDistribution ────────────────────────────────────────────────────────

@dataclass
class HorizonDistribution:
    """Probability distribution (integers summing to 100) across 5 return buckets."""
    strong_down: float | None = None    # < -5%
    moderate_down: float | None = None  # -5% to -1%
    flat: float | None = None           # -1% to +1%
    moderate_up: float | None = None    # +1% to +5%
    strong_up: float | None = None      # > +5%

    @classmethod
    def from_row(cls, row: dict) -> "HorizonDistribution":
        return cls(
            strong_down=_safe_float(row.get("p_strong_down")),
            moderate_down=_safe_float(row.get("p_moderate_down")),
            flat=_safe_float(row.get("p_flat")),
            moderate_up=_safe_float(row.get("p_moderate_up")),
            strong_up=_safe_float(row.get("p_strong_up")),
        )

    def to_dict(self) -> dict:
        return {
            "strong_down": self.strong_down,
            "moderate_down": self.moderate_down,
            "flat": self.flat,
            "moderate_up": self.moderate_up,
            "strong_up": self.strong_up,
        }


# ── Prediction ─────────────────────────────────────────────────────────────────

_VALID_PREDICTIONS     = frozenset({"BULLISH", "BEARISH", "NEUTRAL"})
_VALID_RECOMMENDATIONS = frozenset({"STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"})
_INT_SCORE_FIELDS      = ("confidence", "fundamental_score", "research_score",
                          "macro_score", "news_score")


@dataclass
class Prediction(_DictCompat):
    """One APEX horizon prediction row (one per ticker per horizon per day)."""
    ticker: str
    prediction: str          # BULLISH | BEARISH | NEUTRAL
    recommendation: str      # STRONG_BUY | BUY | HOLD | SELL | STRONG_SELL
    id: int | None = None
    created_at: str = ""
    prediction_date: str = ""
    horizon_days: int | None = None
    prediction_type: str | None = None
    evaluation_date: str | None = None
    predicted_direction: str | None = None
    predicted_return_low: float | None = None
    predicted_return_high: float | None = None
    conviction_score: float | None = None
    confidence: int | None = None
    target_price: float | None = None
    fundamental_score: int | None = None
    research_score: int | None = None
    macro_score: int | None = None
    news_score: int | None = None
    composite_score: float | None = None
    reasoning: str = ""
    reasoning_text: str | None = None
    panel_summary: dict = field(default_factory=dict)
    data_sources: list = field(default_factory=list)
    model_name: str | None = None
    model_provider: str | None = None
    start_price: float | None = None
    pt_mean: float | None = None
    pt_median: float | None = None
    pt_high: float | None = None
    pt_low: float | None = None
    pt_num_analysts: int | None = None
    pt_current_price: float | None = None
    distribution: HorizonDistribution = field(default_factory=HorizonDistribution)
    used_fallback: bool = False
    actual_return: float | None = None
    actual_direction: str | None = None
    outcome: str | None = None
    error_magnitude: float | None = None
    evaluation_status: str = "pending"
    evaluated_at: str | None = None
    actual_bucket: str | None = None
    brier_score: float | None = None
    log_loss: float | None = None
    # Scope & provenance (see prediction_db): shared_market | private | legacy_unclassified
    scope: str | None = None
    origin: str | None = None
    origin_run_id: str | None = None
    origin_time_utc: str | None = None
    owner_scope: str | None = None
    evidence_refs: dict = field(default_factory=dict)
    policy_version: str | None = None
    model_used: str | None = None
    guardrail_version: str | None = None
    history_lineage: list = field(default_factory=list)
    context_digest: str | None = None
    trigger_type: str | None = None
    trigger_event_id: int | None = None
    guardrail_flags: list = field(default_factory=list)
    raw_conviction_score: float | None = None

    def __post_init__(self) -> None:
        self.ticker = self.ticker.upper().strip()
        # Normalize enums — clamp to a known-good default rather than raising,
        # so DB rows with legacy values still deserialize cleanly.
        if self.prediction not in _VALID_PREDICTIONS:
            self.prediction = "NEUTRAL"
        if self.recommendation not in _VALID_RECOMMENDATIONS:
            self.recommendation = "HOLD"
        # Clamp integer scores to [1, 10].
        for _f in _INT_SCORE_FIELDS:
            _v = getattr(self, _f)
            if _v is not None:
                setattr(self, _f, max(1, min(10, int(round(_v)))))
        # Clamp composite_score to [1.0, 10.0].
        if self.composite_score is not None:
            self.composite_score = max(1.0, min(10.0, round(float(self.composite_score), 4)))
        # Ensure distribution is always a HorizonDistribution instance, never a plain dict.
        # Python dataclasses don't enforce types at construction time, so guard here.
        if isinstance(self.distribution, dict):
            d = self.distribution
            self.distribution = HorizonDistribution(
                strong_down=d.get("strong_down"),
                moderate_down=d.get("moderate_down"),
                flat=d.get("flat"),
                moderate_up=d.get("moderate_up"),
                strong_up=d.get("strong_up"),
            )

    @classmethod
    def from_db_row(cls, row: dict) -> "Prediction":
        return cls(
            ticker=row["ticker"],
            prediction=row.get("prediction") or "NEUTRAL",
            recommendation=row.get("recommendation") or "HOLD",
            id=row.get("id"),
            created_at=row.get("created_at") or "",
            prediction_date=row.get("as_of_date") or row.get("prediction_date") or "",
            horizon_days=_safe_int(row.get("horizon_days")),
            prediction_type=row.get("prediction_type"),
            evaluation_date=row.get("evaluation_date"),
            predicted_direction=row.get("predicted_direction"),
            predicted_return_low=_safe_float(row.get("predicted_return_low")),
            predicted_return_high=_safe_float(row.get("predicted_return_high")),
            conviction_score=_safe_float(row.get("conviction_score")),
            confidence=_safe_int(row.get("confidence")),
            target_price=_safe_float(row.get("target_price")),
            fundamental_score=_safe_int(row.get("fundamental_score")),
            research_score=_safe_int(row.get("research_score")),
            macro_score=_safe_int(row.get("macro_score")),
            news_score=_safe_int(row.get("news_score")),
            composite_score=_safe_float(row.get("composite_score")),
            reasoning=row.get("reasoning") or "",
            reasoning_text=row.get("reasoning_text"),
            panel_summary=_parse_json_dict(row.get("panel_summary")),
            data_sources=_parse_json_list(row.get("data_sources")),
            model_name=row.get("model_name"),
            model_provider=row.get("model_provider"),
            start_price=_safe_float(row.get("start_price")),
            pt_mean=_safe_float(row.get("pt_mean")),
            pt_median=_safe_float(row.get("pt_median")),
            pt_high=_safe_float(row.get("pt_high")),
            pt_low=_safe_float(row.get("pt_low")),
            pt_num_analysts=_safe_int(row.get("pt_num_analysts")),
            pt_current_price=_safe_float(row.get("pt_current_price")),
            distribution=HorizonDistribution.from_row(row),
            used_fallback=bool(row.get("used_fallback")),
            actual_return=_safe_float(row.get("actual_return")),
            actual_direction=row.get("actual_direction"),
            outcome=row.get("outcome"),
            error_magnitude=_safe_float(row.get("error_magnitude")),
            evaluation_status=row.get("evaluation_status") or "pending",
            evaluated_at=row.get("evaluated_at"),
            actual_bucket=row.get("actual_bucket"),
            brier_score=_safe_float(row.get("brier_score")),
            log_loss=_safe_float(row.get("log_loss")),
            scope=row.get("scope"),
            origin=row.get("origin"),
            origin_run_id=row.get("origin_run_id"),
            origin_time_utc=row.get("origin_time_utc"),
            owner_scope=row.get("owner_scope"),
            evidence_refs=_parse_json_dict(row.get("evidence_refs")),
            policy_version=row.get("policy_version"),
            model_used=row.get("model_used"),
            guardrail_version=row.get("guardrail_version"),
            history_lineage=_parse_json_list(row.get("history_lineage")),
            context_digest=row.get("context_digest"),
            trigger_type=row.get("trigger_type"),
            trigger_event_id=_safe_int(row.get("trigger_event_id")),
            guardrail_flags=_parse_json_list(row.get("guardrail_flags")),
            raw_conviction_score=_safe_float(row.get("raw_conviction_score")),
        )

    @property
    def is_bullish(self) -> bool:
        return self.recommendation in ("BUY", "STRONG_BUY")

    @property
    def is_bearish(self) -> bool:
        return self.recommendation in ("SELL", "STRONG_SELL")

    @property
    def horizon_label(self) -> str:
        if self.horizon_days is not None:
            return {5: "5d", 21: "21d", 63: "63d"}.get(self.horizon_days, f"{self.horizon_days}d")
        return self.prediction_type or "?"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "scope": self.scope,
            "origin": self.origin,
            "origin_run_id": self.origin_run_id,
            "origin_time_utc": self.origin_time_utc,
            "evidence_refs": self.evidence_refs,
            "history_lineage": self.history_lineage,
            "model_used": self.model_used,
            "policy_version": self.policy_version,
            "ticker": self.ticker,
            "created_at": self.created_at,
            "prediction_date": self.prediction_date,
            "horizon_days": self.horizon_days,
            "horizon_label": self.horizon_label,
            "prediction_type": self.prediction_type,
            "evaluation_date": self.evaluation_date,
            "predicted_direction": self.predicted_direction,
            "predicted_return_low": self.predicted_return_low,
            "predicted_return_high": self.predicted_return_high,
            "conviction_score": self.conviction_score,
            "prediction": self.prediction,
            "recommendation": self.recommendation,
            "confidence": self.confidence,
            "target_price": self.target_price,
            "fundamental_score": self.fundamental_score,
            "research_score": self.research_score,
            "macro_score": self.macro_score,
            "news_score": self.news_score,
            "composite_score": self.composite_score,
            "reasoning": self.reasoning,
            "reasoning_text": self.reasoning_text,
            "panel_summary": self.panel_summary,
            "data_sources": self.data_sources,
            "model_name": self.model_name,
            "model_provider": self.model_provider,
            "start_price": self.start_price,
            "pt_mean": self.pt_mean,
            "pt_median": self.pt_median,
            "pt_high": self.pt_high,
            "pt_low": self.pt_low,
            "pt_num_analysts": self.pt_num_analysts,
            "pt_current_price": self.pt_current_price,
            "distribution": self.distribution.to_dict(),
            "used_fallback": self.used_fallback,
            "actual_return": self.actual_return,
            "actual_direction": self.actual_direction,
            "outcome": self.outcome,
            "error_magnitude": self.error_magnitude,
            "evaluation_status": self.evaluation_status,
            "evaluated_at": self.evaluated_at,
            "actual_bucket": self.actual_bucket,
            "brier_score": self.brier_score,
            "log_loss": self.log_loss,
            "guardrail_version": self.guardrail_version,
            "context_digest": self.context_digest,
            "trigger_type": self.trigger_type,
            "trigger_event_id": self.trigger_event_id,
            "guardrail_flags": self.guardrail_flags,
            "raw_conviction_score": self.raw_conviction_score,
        }


# ── Portfolio summary (pure) ──────────────────────────────────────────────────

def _min_max(values: list) -> dict:
    vals = [v for v in values if v]
    return {"oldest": min(vals) if vals else None, "newest": max(vals) if vals else None}


def summarize_holdings(holdings: list, cash_rows: list[dict] | None = None) -> dict:
    """
    Portfolio-level totals with their coverage made explicit, over whatever
    holdings (dicts or Holding rows) and cash rows the caller passes — a whole
    portfolio or one account.

    securities_value sums ONLY positions that have a current_value; positions
    without one are counted in unvalued_count and listed, never treated as $0.
    Cash is tracked separately (cash_balance) and never added to
    securities_value; total_value is the same number, kept for older callers.
    `freshness` keeps statement date, import time and price observation date
    apart because they answer different questions.
    """
    cash_rows = cash_rows or []
    valued = [h for h in holdings if h.get("current_value") is not None]
    unvalued = [h for h in holdings if h.get("current_value") is None]
    securities_value = sum(h["current_value"] for h in valued)
    costed = [h for h in valued if h.get("cost_basis_total") is not None]
    cost_known = len(costed)
    cost = sum(h["cost_basis_total"] for h in costed)
    value_costed = sum(h["current_value"] for h in costed)          # gain is value minus cost over positions that have BOTH, never value of the rest
    cash_total = sum(c["amount"] for c in cash_rows if c.get("amount") is not None)

    by_sector: dict[str, float] = {}
    by_broker: dict[str, dict] = {}
    for h in holdings:
        bb = by_broker.setdefault(h.get("broker") or "unknown", {"count": 0, "value": 0.0, "unvalued": 0})
        bb["count"] += 1
        value = h.get("current_value")
        if value is None:
            bb["unvalued"] += 1
            continue
        bb["value"] += value
        sector = h.get("sector") or "Unknown"
        by_sector[sector] = by_sector.get(sector, 0.0) + value

    synced = [h.get("synced_at") for h in holdings]
    return {
        "total_value": round(securities_value, 2),
        "securities_value": round(securities_value, 2),
        "holding_count": len(holdings),
        "valued_count": len(valued),
        "unvalued_count": len(unvalued),
        "unvalued_tickers": sorted({h["ticker"] for h in unvalued}),
        "cost_basis": round(cost, 2),
        "cost_known_count": cost_known,
        "unrealized": round(value_costed - cost, 2) if cost_known else None,
        "unrealized_pct": round((value_costed - cost) / cost * 100, 2) if cost else None,
        "cost_value": round(value_costed, 2),                       # value of the positions whose cost is known (what "unrealized" covers)
        "cash_balance": round(cash_total, 2),
        "cash_accounts": len(cash_rows),
        "cash_included": False,
        "brokers": sorted(by_broker),
        "by_broker": {b: {"count": v["count"], "value": round(v["value"], 2), "unvalued": v["unvalued"]}
                      for b, v in sorted(by_broker.items())},
        "by_sector": {k: round(v, 2) for k, v in sorted(by_sector.items(), key=lambda kv: -kv[1])},
        # Kept for older callers: this is the NEWEST import time, not price age.
        "last_synced_at": _min_max(synced)["newest"],
        "freshness": {
            "statement_date": _min_max([h.get("as_of_date") for h in holdings]),
            "imported_at": _min_max(synced),
            "price_as_of": _min_max([h.get("price_as_of") for h in holdings]),
            "price_missing": sum(1 for h in holdings if h.get("current_price") is None),
        },
    }
