"""
Validation page (the user-facing "is APEX reliable?" page): scorecards for the viewer's Portfolio, Watchlist and the shared Opportunities
group, the prediction history table, and the Plans & Simulation tab. Composes `validation_view` + `validation_scorecard` + `plan_validation`
(the exact numbers the Streamlit page showed); no Streamlit, no HTTP types.

Portfolio / Watchlist are the VIEWER's own tickers: an empty list is an empty group, never "everything". Opportunities are market-only shared
forecasts, identical for every viewer.
"""

from __future__ import annotations

import time

from portfolio_agent.services.views import validation_view as vv
from portfolio_agent.tools import plan_validation as pv
from portfolio_agent.tools import validation_scorecard as sc
from portfolio_agent.tools.prediction_db import CURRENT_SYSTEM_VERSION, ROLE_LABELS, VALIDATION_ROLES

LOOKBACK = 90                          # default window (days of predictions that count); the page lets the person change it
MIN_LOOKBACK, MAX_LOOKBACK = 14, 365
PRICE_AUTO_MAX_TICKERS = 60            # price-based baselines need one fetch per ticker: skipped for a very large list
H_LABELS = {5: "5-Day", 21: "21-Day", 63: "63-Day", 250: "250-Day"}
ROW_TITLES = [("ranking", "Do BUY picks win?"), ("direction", "Is the direction right?"),
              ("probabilities", "Are the chances good?"), ("ranges", "Does it land in range?")]
GROUPS = [("Portfolio", "Portfolio", "the tickers you hold"), ("Watchlist", "Watchlist", "the tickers on your watchlist"),
          ("Opportunities", "New Opportunities", "tickers APEX found by itself (trending headlines, the morning screen) that nobody holds or watches")]
_LEVEL = {sc.LEVEL_TOO_EARLY: "too early to judge", sc.LEVEL_EARLY: "still early"}
_CACHE: dict = {}
_TTL = 600.0


def py(v):
    """numpy / NaN -> plain JSON-safe python, recursively."""
    if isinstance(v, dict):
        return {str(k): py(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [py(x) for x in v]
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            return None
    if isinstance(v, float) and v != v:
        return None
    return v


def item_out(it: sc.ScoreItem) -> dict:
    return {"key": it.key, "title": it.title, "display": it.display, "verdict": it.verdict,
            "tooltip": (sc.plain_tooltip(it) + "\n" + sc.verdict_tooltip(it))[:600], "row_tooltip": sc.plain_tooltip(it).split("\n")[0][:300]}


def _group_cards(ctx, portfolio, watchlist, lookback: int = LOOKBACK) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for label, seg, _desc in GROUPS:
        if (seg == "Portfolio" and not portfolio) or (seg == "Watchlist" and not watchlist):
            continue
        df = vv._load_evaluated_predictions_df(lookback, None, seg, portfolio, watchlist, roles=VALIDATION_ROLES)
        if df.empty or not df["horizon_days"].notna().any():
            continue
        use_prices = int(df["ticker"].nunique()) <= PRICE_AUTO_MAX_TICKERS
        key = (ctx.actor, seg, use_prices, lookback)
        hit = _CACHE.get(key)
        if hit and time.monotonic() - hit[0] < _TTL:
            cards = hit[1]
        else:
            try:
                cards = vv.build_scorecards(df, use_prices=use_prices)
            except Exception:                       # never let the yardstick take the page down
                out[label] = {"error": f"Could not compute the {label.lower()} scorecard.", "tickers": int(df["ticker"].nunique()), "prices": use_prices}
                continue
            _CACHE[key] = (time.monotonic(), cards)
        out[label] = {"cards": cards, "tickers": int(df["ticker"].nunique()), "prices": use_prices}
    return out


def board(ctx, lookback: int = LOOKBACK) -> dict:
    lookback = max(MIN_LOOKBACK, min(MAX_LOOKBACK, int(lookback)))
    portfolio = vv._load_portfolio_tickers(ctx)
    watchlist = vv._load_watchlist_tickers(ctx)
    groups = _group_cards(ctx, portfolio, watchlist, lookback)
    out_groups = []
    for label, seg, desc in GROUPS:
        g = groups.get(label)
        entry = {"label": label, "description": desc, "has_results": False, "n_dates": None, "best_horizon": None, "tickers": 0,
                 "level": None, "level_label": None, "error": None, "note": None, "horizons": []}
        if g is None:
            if seg == "Watchlist" and watchlist:
                entry["note"] = "forecast weekly and on material news · results start about a week after the first forecast"
        elif "error" in g:
            entry["error"] = g["error"]
        else:
            cards = g["cards"]
            best = max(cards, key=lambda h: (cards[h].evidence.n_dates, -h))
            ev = cards[best].evidence
            entry.update(has_results=True, n_dates=ev.n_dates, best_horizon=best, tickers=g["tickers"], level=ev.level,
                         level_label=_LEVEL.get(ev.level, "established"))
            for h in sorted(cards):
                c = cards[h]
                entry["horizons"].append({
                    "horizon_days": h, "n_dates": c.evidence.n_dates, "items": [item_out(i) for i in c.items],
                    "by_recommendation": py(c.by_recommendation), "trend": [{"date": str(d), "value": py(v)} for d, v in c.trend]})
        out_groups.append(entry)
    ok = [g for g in groups.values() if "cards" in g]
    horizons = sorted({h for g in ok for h in g["cards"]})
    selected = (max(horizons, key=lambda h: (sum(g["cards"][h].evidence.n_dates for g in ok if h in g["cards"]), -h)) if horizons else None)
    return {"system_version": CURRENT_SYSTEM_VERSION, "lookback_days": lookback, "min_lookback_days": MIN_LOOKBACK, "max_lookback_days": MAX_LOOKBACK, "established_dates": sc.ESTABLISHED_DATES, "groups": out_groups,
            "horizons": horizons, "chart_horizon": selected, "all_prices": all(g["prices"] for g in groups.values()) if groups else True,
            "row_titles": [{"key": k, "title": t} for k, t in ROW_TITLES]}


def history(ctx, wrong_only: bool, lookback: int = LOOKBACK) -> list[dict]:
    lookback = max(MIN_LOOKBACK, min(MAX_LOOKBACK, int(lookback)))
    from portfolio_agent.tools.validation_engine import get_recent_evaluated_predictions

    pt, wt = set(vv._load_portfolio_tickers(ctx)), set(vv._load_watchlist_tickers(ctx))

    def groups_of(p: dict) -> list[str]:
        t = str(p.get("ticker") or "").upper()
        return [n for n, hit in (("Portfolio", t in pt), ("Watchlist", t in wt), ("Opportunities", p.get("trigger_type") == "trending_opportunity")) if hit]

    preds = [dict(p, _group=" + ".join(g)) for p in get_recent_evaluated_predictions(limit=5000, lookback_days=lookback, roles=VALIDATION_ROLES)
             if (g := groups_of(p))]
    filtered = sorted([p for p in preds if not wrong_only or str(p.get("outcome") or "").startswith("wrong")],
                      key=lambda p: p.get("as_of_date") or p.get("prediction_date") or "", reverse=True)
    out = []
    for i, p in enumerate(filtered):
        p = py(p)
        dist = {k: p.get(k) for k in ("p_strong_down", "p_moderate_down", "p_flat", "p_moderate_up", "p_strong_up")}
        out.append({
            "key": f"{p.get('ticker')}-{p.get('as_of_date')}-{p.get('horizon_days')}-{i}",
            "date": p.get("as_of_date") or p.get("prediction_date"), "group": p["_group"], "ticker": p.get("ticker") or "",
            "horizon_days": p.get("horizon_days"), "predicted_direction": p.get("predicted_direction"), "start_price": p.get("start_price"),
            "predicted_return_low": p.get("predicted_return_low"), "predicted_return_high": p.get("predicted_return_high"),
            "actual_return": p.get("actual_return"), "distribution": dist, "bucket": p.get("actual_bucket"),
            "outcome": p.get("outcome") or p.get("evaluation_status"), "conviction_score": p.get("conviction_score"),
            "excess_return": p.get("excess_return"),
            "source": ROLE_LABELS.get(p.get("prediction_role"), p.get("prediction_role")),
        })
    return out


# ── Plans & Simulation ───────────────────────────────────────────────────────

_MIN_N = pv.MIN_CELL_N


def _pct(v, digits: int = 0) -> str:
    return f"{v * 100:.{digits}f}%" if isinstance(v, (int, float)) else "—"


def _pts(v) -> str:
    return f"{v * 100:+.1f} pts" if isinstance(v, (int, float)) else "—"


def _ci(lo, hi, fmt=_pct) -> str:
    return f"{fmt(lo)} to {fmt(hi)}" if lo is not None and hi is not None else "interval needs 3+ dates"


def edge_headline(edge: dict) -> tuple[str, str]:
    if not edge.get("n") or edge.get("edge") is None:
        return "—", "No matured plans yet."
    lo, hi, e = edge["lo"], edge["hi"], edge["edge"]
    if lo is None:
        return _pts(e), "Too few prediction dates for an interval yet, so this is a preview, not a finding."
    if lo > 0:
        return _pts(e), "The model's calls beat the stock's own odds: the interval is above zero."
    if hi < 0:
        return _pts(e), "The model's calls did worse than the stock's own odds: the interval is below zero."
    return _pts(e), "Indistinguishable from zero: the simulator alone would have been about as good."


def _item(key, display, verdict_, n, n_dates, value=None, lo=None, hi=None) -> sc.ScoreItem:
    return sc.ScoreItem(key=key, title="", plain_question="", value=value, display=display, ci_low=lo, ci_high=hi, baseline=0.0,
                        baseline_label="", n=n, n_dates=n_dates, verdict=verdict_, one_line_reason="", help_text="")


def plan_items(r: dict) -> list[sc.ScoreItem]:
    nd, e = r["n_dates"], r["edge"]
    if not e.get("n") or e.get("edge") is None:
        edge_item = _item("plan_edge", "—", sc.TOO_EARLY, 0, nd)
    else:
        edge_item = _item("plan_edge", _pts(e["edge"]), sc.verdict(nd, e.get("lo"), e.get("hi"), 0.0), e["n"], nd, e["edge"], e.get("lo"), e.get("hi"))
    b = r["brier"]
    if b.get("skill") is None:
        cal = _item("plan_calibration", "—", sc.TOO_EARLY, b.get("n", 0), nd)
    else:
        cal = _item("plan_calibration", f"{b['skill'] * 100:+.0f}%", sc.verdict(nd, b.get("gain_lo"), b.get("gain_hi"), 0.0), b["n"], nd, b["skill"])
    dg = r["disagreement"]
    if dg["n_disagree"] < _MIN_N or dg["n_confident"] < _MIN_N or dg.get("rate_disagree") is None or dg.get("rate_confident") is None:
        dis = _item("plan_disagree", "—", sc.TOO_EARLY, dg["n_disagree"], nd)
    else:
        diff = dg["rate_disagree"] - dg["rate_confident"]
        v = sc.TOO_EARLY if nd < sc.MIN_DATES_FOR_VERDICT else (sc.NOT_WORKING if dg["significantly_worse"] else sc.UNPROVEN)
        dis = _item("plan_disagree", _pts(diff), v, dg["n_disagree"], nd, diff)
    return [edge_item, cal, dis]


PLAN_ROWS = [("plan_edge", "Does the model add edge?"), ("plan_calibration", "Is the simulator's chance right?"),
             ("plan_disagree", "Do doubted calls do worse?")]
_cache_plans: dict = {"at": 0.0, "report": None}


def plans() -> dict:
    now = time.monotonic()
    if _cache_plans["report"] is None or now - _cache_plans["at"] > _TTL:
        _cache_plans.update(at=now, report=pv.plan_report())
    report = _cache_plans["report"]
    if not report:
        return {"has_plans": False, "columns": [], "rows": []}
    horizons = sorted(report)
    best = max(horizons, key=lambda h: (report[h]["n_dates"], report[h]["n"]))
    rb = report[best]
    items = {h: plan_items(report[h]) for h in horizons}
    nd = rb["n_dates"]
    level = "too_early" if nd < sc.MIN_DATES_FOR_VERDICT else ("early" if nd < sc.ESTABLISHED_DATES else "established")
    edge = rb["edge"]
    headline, reading = edge_headline(edge)
    rel = [{"mean_pred": r["mean_pred"], "realized": r["realized"], "n": r["n"], "lo": r["lo"], "hi": r["hi"]} for r in rb["reliability"] if r["n"] >= _MIN_N]
    conv = [{"band": c["band"], "n": c["n"], "target_pct": (None if c["target_rate"] is None or c["n"] < _MIN_N else round(c["target_rate"] * 100, 1)),
             "range": (_ci(c["lo"], c["hi"]) if c["n"] >= _MIN_N else None)} for c in rb["conviction"]]
    bl = rb["blend"]
    return py({
        "has_plans": True, "best_horizon": best, "n_dates": nd, "level": level, "established_dates": sc.ESTABLISHED_DATES,
        "columns": [{"horizon_days": h, "label": H_LABELS.get(h, f"{h}-Day"),
                     "tooltip": f"Plans with a {h}-day time stop. {report[h]['n']} played out so far, over {report[h]['n_dates']} days."} for h in horizons],
        "rows": [{"key": k, "title": t, "items": [item_out(items[h][i]) for h in horizons]} for i, (k, t) in enumerate(PLAN_ROWS)],
        "details": {"edge_headline": headline, "edge_reading": reading, "realized": _pct(edge.get("realized"), 1), "simulator_said": _pct(edge.get("mean_sim"), 1),
                    "edge_range": _ci(edge.get("lo"), edge.get("hi"), _pts), "edge_n": edge["n"], "reliability": rel, "conviction": conv,
                    "blend": {"status": bl["status"], "n": bl["n"], "min_n": bl.get("min_n"), "valid": bool(bl.get("valid"))}},
    })


def cap_banner(ctx) -> dict:
    """The weekly sim check recommends it, a person flips it (admin only). Never raises: no recommendation -> recommend False."""
    from portfolio_agent.services import investor_service as svc
    try:
        from portfolio_agent.tools.engine_settings_db import get_sim_settings
        if get_sim_settings()["sim_guardrail_mode"] == "cap":
            return {"recommend": False, "is_admin": False, "detail": None, "weeks_significant": 0, "weeks_checked": 0}
        rec = pv.sim_cap_recommendation()
    except Exception:
        return {"recommend": False, "is_admin": False, "detail": None, "weeks_significant": 0, "weeks_checked": 0}
    if not rec["recommend"]:
        return {"recommend": False, "is_admin": False, "detail": None, "weeks_significant": 0, "weeks_checked": 0}
    latest = (rec.get("latest") or {}).get("per_horizon", {})
    detail = "; ".join(f"{h}d: {_pct(v['rate_disagree'])} vs {_pct(v['rate_confident'])} (n={v['n_disagree']}/{v['n_confident']}, p={v['p_value']:.3f})"
                       for h, v in sorted(latest.items()) if v.get("significantly_worse") and v.get("p_value") is not None)
    try:
        svc.require_admin(ctx)
        is_admin = True
    except Exception:
        is_admin = False
    return {"recommend": True, "is_admin": is_admin, "detail": detail or None, "weeks_significant": rec["weeks_significant"], "weeks_checked": rec["weeks_checked"]}


def switch_to_cap(ctx) -> None:
    from portfolio_agent.services import investor_service as svc
    svc.update_sim_settings(ctx, {"sim_guardrail_mode": "cap"}, reason="recommended by the weekly plan validation")
