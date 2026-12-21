"""What sits behind an Opportunity pick, read from stored data only (no price lookups, no model calls): the five-analyst panel, the DCF valuation,
sell-side consensus, the technical flag, and which kinds of data the pick was judged WITHOUT.

All of it is shared market data except `risk` flags, which are the viewer's own (a ticker they hold). Nothing here depends on anyone's book."""

from __future__ import annotations

import re

from portfolio_agent.tools.db import db_conn

PANEL = [("chen_verdict", "fundamentals", "Fundamentals"), ("malhotra_verdict", "valuation", "Valuation"), ("webb_verdict", "research", "Analyst research"),
         ("varga_verdict", "macro", "Macro"), ("park_verdict", "news", "News")]
_VERDICT = re.compile(r"^\s*([A-Za-z_ ]+?)\s*\(\s*(\d+(?:\.\d+)?)\s*/\s*10\s*\)\s*[—–-]*\s*(.*)$", re.S)
LIMITED_AT = 2          # judged without this many of the four kinds of stored data -> "limited data"


def parse_panel(summary: dict | None) -> list[dict]:
    """[{key, label, stance, score, text}] for the analysts that gave a verdict; a verdict that does not parse is shown as text only."""
    out = []
    for field, key, label in PANEL:
        raw = (summary or {}).get(field)
        if not raw or not isinstance(raw, str):
            continue
        m = _VERDICT.match(raw)
        if m:
            out.append({"key": key, "label": label, "stance": m.group(1).strip().upper()[:20], "score": float(m.group(2)), "text": m.group(3).strip()[:400]})
        else:
            out.append({"key": key, "label": label, "stance": None, "score": None, "text": raw.strip()[:400]})
    return out


def _tickers_with(table: str, tickers: list[str], extra: str = "") -> set[str]:
    marks = ",".join("?" for _ in tickers)
    with db_conn() as c:
        return {r[0] for r in c.execute(f"SELECT DISTINCT ticker FROM {table} WHERE ticker IN ({marks}) {extra}", tickers).fetchall()}


def enrich(tickers: list[str], owner: str) -> dict[str, dict]:
    """{TICKER: {valuation, analyst, flags, data_gaps, limited_data}} for the given tickers."""
    from portfolio_agent.tools.research_db import get_all_stored_research
    from portfolio_agent.tools.risk_flags_db import get_flags_for_ticker
    from portfolio_agent.tools.valuation_db import get_valuations_for_tickers

    ts = sorted({t.upper() for t in tickers if t})
    if not ts:
        return {}
    vals = get_valuations_for_tickers(ts)
    research = get_all_stored_research(ts)
    has_fund = _tickers_with("fundamentals", ts)
    has_news = _tickers_with("news_daily_update", ts, "AND row_type = 'ticker' AND as_of_date >= date('now', '-14 days')")
    out: dict[str, dict] = {}
    for t in ts:
        v, r = vals.get(t), research.get(t)
        valuation = None
        if v and v.get("valuation_label"):
            valuation = {"label": v["valuation_label"], "margin_of_safety_pct": v.get("margin_of_safety_pct"), "intrinsic_value": v.get("expected_value") or v.get("intrinsic_base"),
                         "current_price": v.get("current_price"), "as_of": v.get("as_of_date")}
        analyst = None
        if r and (r.num_analysts or r.consensus):
            analyst = {"consensus": (r.consensus or None), "num_analysts": r.num_analysts, "price_target_avg": r.price_target_avg, "upside_to_mean_pct": r.upside_to_mean_pct}
        flags = []
        try:
            for source, row in get_flags_for_ticker(t, owner).items():
                raw = {}
                try:
                    import json
                    raw = json.loads(row.get("raw_json") or "{}")
                except (TypeError, ValueError):
                    pass
                flags.append({"source": source, "flag": bool(row.get("flag")), "score": row.get("score"), "summary": (row.get("summary") or "")[:300] or None,
                              "trend": raw.get("primary_trend"), "momentum": raw.get("momentum"), "as_of": row.get("as_of_date")})
        except Exception:
            flags = []
        gaps = [name for name, ok in (("fundamentals", t in has_fund), ("research", analyst is not None), ("valuation", valuation is not None), ("news", t in has_news)) if not ok]
        out[t] = {"valuation": valuation, "analyst": analyst, "flags": flags, "data_gaps": gaps, "limited_data": len(gaps) >= LIMITED_AT}
    return out
