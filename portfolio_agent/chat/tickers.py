"""
Ticker extraction from a chat message: pure, no Streamlit. A bare 1-5 letter token only counts when the app actually knows it (watchlist,
holdings, fundamentals, screener universe, common index ETFs), so ordinary words ("LOWER", "TREND") are never read as symbols.

Mirrors the helpers in web/pages/4_🤖_Chat.py (which Phase 11 deletes); the API uses this copy.
"""

from __future__ import annotations

import re
import time

_STOP = {
    "I","A","AN","THE","AND","OR","IN","ON","AT","TO","FOR","OF","BY","AS","IS",
    "IT","BE","DO","IF","MY","ME","US","BUY","SELL","HOLD","ASK","GET","RUN","SET",
    "NOT","NO","YES","ALL","ANY","ARE","WAS","HAS","HAD","NEW","OLD","WHAT","HOW",
    "WHY","WHEN","WHO","WILL","FROM","WITH","THAN","THAT","THIS","GIVE","TELL",
    "SHOW","MAKE","TAKE","LOOK","FIND","GOOD","NEXT","LAST","BEST","MORE","MOST",
    "ALSO","JUST","ONLY","BOTH","EACH","EVEN","OVER","MUCH","SOME","ABOUT","INTO",
    "STRONG","WEAK","LONG","SHORT","PUT","CAN","TOP","HIGH","LOW","BIG","SOME",
    "VS","VIA","INC","LTD","ETF","CEO","CFO","CTO","COO","IPO","FED","GDP","CPI",
    "PEG","EPS","ROE","ROI","YOY","QOQ","TTM","DCF","FCF","ARR","MRR","EBIT",
    "STOCK","SHARE","PRICE","MARKET","SECTOR","QUARTER","ANNUAL","REPORT","TODAY",
    "WEEK","MONTH","YEAR","LATEST","RECENT","CURRENT","OUTLOOK","VIEW","THESIS",
}
_TICKER_RE = re.compile(r'\b([A-Z]{1,5})\b')

# Company name → ticker mapping for common queries like "analyze Microsoft"
_COMPANY_MAP: dict[str, str] = {
    "MICROSOFT": "MSFT", "APPLE": "AAPL", "GOOGLE": "GOOGL", "ALPHABET": "GOOGL",
    "AMAZON": "AMZN", "META": "META", "FACEBOOK": "META", "NVIDIA": "NVDA",
    "TESLA": "TSLA", "NETFLIX": "NFLX", "SALESFORCE": "CRM", "ORACLE": "ORCL",
    "INTEL": "INTC", "AMD": "AMD", "QUALCOMM": "QCOM", "BROADCOM": "AVGO",
    "CISCO": "CSCO", "IBM": "IBM", "SAP": "SAP", "ADOBE": "ADBE",
    "PAYPAL": "PYPL", "SHOPIFY": "SHOP", "SPOTIFY": "SPOT", "UBER": "UBER",
    "LYFT": "LYFT", "AIRBNB": "ABNB", "SNAPCHAT": "SNAP", "TWITTER": "X",
    "JPMORGAN": "JPM", "MORGAN": "MS", "GOLDMAN": "GS", "BERKSHIRE": "BRK",
    "BERKSHIRE HATHAWAY": "BRK-B", "JOHNSON": "JNJ", "PFIZER": "PFE",
    "MODERNA": "MRNA", "ABBVIE": "ABBV", "UNITEDHEALTH": "UNH",
    "VISA": "V", "MASTERCARD": "MA", "AMEX": "AXP", "AMERICAN EXPRESS": "AXP",
    "WALMART": "WMT", "TARGET": "TGT", "COSTCO": "COST", "HOME DEPOT": "HD",
    "BOEING": "BA", "LOCKHEED": "LMT", "RAYTHEON": "RTX", "EXXON": "XOM",
    "CHEVRON": "CVX", "SHELL": "SHEL", "BP": "BP", "CATERPILLAR": "CAT",
    "DEERE": "DE", "3M": "MMM", "GENERAL ELECTRIC": "GE", "FORD": "F",
    "GM": "GM", "GENERAL MOTORS": "GM", "STELLANTIS": "STLA", "RIVIAN": "RIVN",
    "LUCID": "LCID", "PALANTIR": "PLTR", "SNOWFLAKE": "SNOW", "DATADOG": "DDOG",
    "CROWDSTRIKE": "CRWD", "PALO ALTO": "PANW", "FORTINET": "FTNT",
    "CLOUDFLARE": "NET", "TWILIO": "TWLO", "ZOOM": "ZM", "DOCUSIGN": "DOCU",
    "COINBASE": "COIN", "ROBINHOOD": "HOOD", "BLOCK": "SQ", "SQUARE": "SQ",
}


_COMMON_INDEX_TICKERS = {
    "SPY", "QQQ", "DIA", "VOO", "IWM", "VIX", "VTI", "IVV",
}

_KNOWN: tuple[float, frozenset[str]] = (0.0, frozenset())


def known_tickers(ctx=None, *, ttl: float = 300.0) -> frozenset[str]:
    """Universe of tickers the app knows: the market-wide tables (cached `ttl` seconds) plus THE CALLER'S OWN watchlist and holdings,
    read through ctx-scoped services (never cached across owners, never another owner's rows)."""
    global _KNOWN
    now = time.monotonic()
    if now - _KNOWN[0] > ttl:
        known: set[str] = set(_COMMON_INDEX_TICKERS)
        try:
            from portfolio_agent.services.views.chat_context_view import fundamentals_tickers
            known.update(fundamentals_tickers())
        except Exception:
            pass
        try:
            from portfolio_agent.tools.universe_db import get_tickers
            known.update(t.upper() for t in get_tickers(include_delisted=True))
        except Exception:
            pass
        _KNOWN = (now, frozenset(known))
    mine: set[str] = set()
    if ctx is not None:
        try:
            from portfolio_agent.tools.watchlist_db import load_watchlist_tickers_for
            mine.update(load_watchlist_tickers_for(ctx))
        except Exception:
            pass
        try:
            from portfolio_agent.services.account_service import list_holdings_for
            mine.update(str(h["ticker"] if isinstance(h, dict) else h.ticker).upper() for h in list_holdings_for(ctx))
        except Exception:
            pass
    return _KNOWN[1] | frozenset(mine)


def extract_tickers(text: str, known: frozenset[str]) -> list[str]:
    found: list[str] = []
    upper = text.upper()

    # 1. Check multi-word company names first (longest match wins)
    for name in sorted(_COMPANY_MAP, key=len, reverse=True):
        if name in upper:
            ticker = _COMPANY_MAP[name]
            if ticker not in found:
                found.append(ticker)
            # Remove matched region to avoid double-matching sub-strings
            upper = upper.replace(name, " ", 1)

    # 2. Then match bare uppercase ticker-like tokens -- only accept ones we
    # actually recognize, so ordinary English words (e.g. "LOWER" in "trading
    # lower") can't get misread as ticker symbols.
    for t in dict.fromkeys(_TICKER_RE.findall(upper)):
        if t not in _STOP and t not in found and t in known:
            found.append(t)

    return found
