"""
Shared holdings-import interface — used by the Portfolio page's "Update
holdings" dialog and by the Accounts & Imports page, so there is exactly one
import workflow:

    Choose file → Select/map accounts → Preview changes → Confirm

All parsing, reconciliation and commits live in
portfolio_agent.tools.holdings_import; this module only renders the steps and
keeps the in-progress state in st.session_state["import_flow_<key>"].
"""

from __future__ import annotations

import html
import sys
from datetime import date
from pathlib import Path
from typing import Callable

import pandas as pd
import streamlit as st

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from web.styles import material, fmt_money, SUCCESS, DANGER, WARNING
from web.components.portfolio_cards import _fmt_shares
from portfolio_agent.services.views.portfolio_view import _enrich_prices
from portfolio_agent.domain import ACCOUNT_TYPES, ASSET_CLASSES
from portfolio_agent.services.account_service import (
    DuplicateAccount, DuplicatePosition, add_position, create_account, create_synthetic_instrument,
    delete_account_permanently,
)
from portfolio_agent.tools.holdings_import import (
    BROKER_LABELS, ImportOptions, ImportPlan, ImportResult, ParsedUpload, build_plan, commit_plan, parse_upload,
)
from web.auth import current_context

BROKER_META = {
    "fidelity": {"label": "Fidelity", "color": "#22863A",
                 "instructions": "Fidelity → Accounts & Trade → Portfolio → Positions → Download (CSV)."},
    "vanguard": {"label": "Vanguard", "color": "#9B1C1C",
                 "instructions": "Vanguard → My Accounts → Holdings → Download → CSV."},
    "other":    {"label": "Other broker", "color": "#1D4ED8",
                 "instructions": ("Schwab, E*TRADE, Robinhood, Merrill, Webull, Chase, or any other broker: open the "
                                  "Holdings / Positions page, look for Download or Export (CSV or Excel), upload it here. "
                                  "It is read automatically; cash, money-market and total rows are handled.")},
}
_STEPS = ["Choose file", "Map accounts", "Preview changes", "Confirm"]


def esc(v) -> str:
    """Escape imported/untrusted text before it goes into HTML text or attributes."""
    return html.escape(str(v if v is not None else ""), quote=True)


def bump_holdings_version() -> None:
    """Call after any holdings mutation so derived results (rebalance scenarios) go stale at once."""
    st.session_state["holdings_mutation_seq"] = st.session_state.get("holdings_mutation_seq", 0) + 1


def broker_label(broker: str | None) -> str:
    return BROKER_META.get(broker or "", {}).get("label", BROKER_LABELS.get(broker or "", (broker or "manual").title()))


def reset_import_flow(key: str) -> None:
    st.session_state.pop(f"import_flow_{key}", None)


def _steps_html(active: int) -> str:
    parts = []
    for i, s in enumerate(_STEPS):
        col = "#2563EB" if i == active else ("#059669" if i < active else "#9CA3AF")
        parts.append(f'<span style="color:{col};font-weight:{700 if i == active else 500}">{i + 1} {s}</span>')
    return ('<div style="display:flex;gap:14px;flex-wrap:wrap;font-size:0.78rem;margin:0 0 10px">'
            + '<span style="color:#D1D5DB">→</span>'.join(parts) + "</div>")


def render_import_flow(key: str, on_close: Callable[[], None] | None = None) -> None:
    """
    Render the shared import workflow. On completion the committed
    ImportResult's message is placed in st.session_state["holdings_flash"],
    the holdings version is bumped, `on_close` is called and the page reruns.
    """
    state_key = f"import_flow_{key}"
    state = st.session_state.setdefault(state_key, {"step": "choose", "labels": {}})

    def _close() -> None:
        reset_import_flow(key)
        if on_close:
            on_close()
        st.rerun()

    if state["step"] == "choose":
        st.markdown(_steps_html(0), unsafe_allow_html=True)
        c1, c2 = st.columns([1.2, 3])
        broker = c1.selectbox("Broker", list(BROKER_META), key=f"{key}_broker",
                              format_func=lambda k: BROKER_META[k]["label"],
                              help="Fidelity and Vanguard CSVs are detected automatically; anything else is read by the generic extractor.")
        uploaded = c2.file_uploader("Holdings export (CSV or Excel) or a retirement-plan statement (PDF)", type=["csv", "xlsx", "xls", "pdf"],
                                    key=f"{key}_file")
        with st.container():
            st.caption(BROKER_META[broker]["instructions"])
            st.caption("An import **replaces the complete holdings** of each account in the file (including positions "
                       "added manually to it) and records its cash line separately. Other accounts are untouched.")
        if uploaded is not None:
            sig = (uploaded.name, uploaded.size)
            if state.get("sig") != sig:
                with st.spinner(f"Parsing {uploaded.name}…"):
                    try:
                        parsed = parse_upload(uploaded.read(), uploaded.name, fallback_broker=broker)
                    except Exception as exc:
                        st.error(f"Import failed: {esc(exc)}", icon=material("error"))
                        return
                state.update({"sig": sig, "parsed": parsed, "labels": {},
                              "step": "map" if parsed.unnamed_groups else "preview"})
                st.rerun()
        if on_close and st.button("Cancel", key=f"{key}_cancel0"):
            _close()
        return

    parsed: ParsedUpload = state["parsed"]

    if state["step"] == "map":
        st.markdown(_steps_html(1), unsafe_allow_html=True)
        st.warning(f"{len(parsed.unnamed_groups)} account(s) in this file have no account number. Give each one a "
                   "nickname so it is tracked as its own account (re-use the same nickname next time to update it).",
                   icon=material("warning"))
        for group in parsed.unnamed_groups:
            target = f"'{group}'" if group else "the unnamed account"
            state["labels"][group] = st.text_input(
                f"Nickname for {target}", value=state["labels"].get(group) or group or f"{broker_label(parsed.broker)} account",
                key=f"{key}_label_{group}").strip()
        b1, b2 = st.columns([1, 1])
        ready = all(state["labels"].get(g) for g in parsed.unnamed_groups)
        if b1.button("Continue to preview", type="primary", key=f"{key}_to_preview", disabled=not ready):
            state["step"] = "preview"
            st.rerun()
        if b2.button("Start over", key=f"{key}_restart1"):
            reset_import_flow(key)
            st.rerun()
        return

    if state["step"] == "preview":
        st.markdown(_steps_html(2), unsafe_allow_html=True)
        try:
            plan: ImportPlan = build_plan(parsed, state["labels"], options=_statement_options(key) if parsed.statement is not None else None)
        except Exception as exc:
            st.error(f"Could not prepare the import: {esc(exc)}", icon=material("error"))
            if st.button("Start over", key=f"{key}_restart_err"):
                reset_import_flow(key); st.rerun()
            return
        t = plan.totals
        st.markdown(
            f'<div style="font-size:0.9rem;color:#374151;margin-bottom:6px"><b>{esc(broker_label(plan.broker))}</b> · '
            f'{len(plan.accounts)} account{"s" if len(plan.accounts) != 1 else ""} · statement date '
            f'<b>{esc(plan.statement_date or "not in file (import date will be used)")}</b></div>'
            f'<div style="display:flex;gap:18px;font-size:0.85rem;margin-bottom:10px">'
            f'<span style="color:{SUCCESS}"><b>{t["added"]}</b> to add</span>'
            f'<span style="color:{WARNING}"><b>{t["updated"]}</b> to update</span>'
            f'<span style="color:{DANGER}"><b>{t["removed"]}</b> to remove</span>'
            f'<span style="color:#6B7280"><b>{t["unchanged"]}</b> unchanged</span>'
            f'<span style="color:#6B7280">cash for <b>{t["cash_accounts"]}</b> account{"s" if t["cash_accounts"] != 1 else ""}</span></div>',
            unsafe_allow_html=True,
        )
        if plan.is_statement:
            _render_statement_header(plan, key)
        for a in plan.accounts:
            if a.ledger_managed:
                with st.container(border=True):
                    st.markdown(f"**{esc(a.label)}** · {len(a.rows)} positions in file · managed by its transaction ledger")
                    rec = a.reconciliation
                    if rec is None:
                        st.caption("This account's positions come from its ledger, so the file will not be applied. It could not be compared "
                                   "with the ledger right now.")
                    else:
                        c = rec["summary"]
                        st.caption("This account's positions come from its ledger, so the file will be **compared, not applied**: nothing in it "
                                   f"changes. Today: {c['MATCH']} match, {c['DIFFERENT']} differ, {c['ONLY_IN_LEDGER']} only in the ledger, "
                                   f"{c['ONLY_IN_STATEMENT']} only in the file" + (f"; cash {rec['cash']['status'].lower()}" if rec["cash"] else "") + ".")
                        diff = [{"ticker": p["ticker"], "ledger": p["ledger_shares"], "file": p["statement_shares"], "status": p["status"]}
                                for p in rec["positions"] if p["status"] != "MATCH"]
                        if diff:
                            st.dataframe(pd.DataFrame(diff), hide_index=True, width="stretch")
                continue
            with st.container(border=True):
                cash_txt = f" · cash {fmt_money(a.cash_amount)}" if a.cash_amount is not None else " · no cash line (cash will be unknown)"
                st.markdown(f"**{esc(a.label)}** · {len(a.rows)} positions in file, {a.existing_count} stored now{cash_txt}")
                rows = ([{"change": "add", "ticker": x, "shares": next(r.get("shares") for r in a.rows if r["ticker"] == x), "was": None} for x in a.added]
                        + [{"change": "update", "ticker": u["ticker"], "shares": u["new_shares"], "was": u["old_shares"]} for u in a.updated]
                        + [{"change": "remove", "ticker": x, "shares": None, "was": None} for x in a.removed])
                if rows:
                    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                                 column_config={"change": st.column_config.TextColumn("Change", width="small"),
                                                "ticker": st.column_config.TextColumn("Ticker", width="small"),
                                                "shares": st.column_config.NumberColumn("Shares (new)", format="%.3f"),
                                                "was": st.column_config.NumberColumn("Shares (before)", format="%.3f")})
                if a.unchanged:
                    st.caption(f"Unchanged: {esc(', '.join(a.unchanged))}")
                if plan.is_statement:
                    _render_statement_account_extras(plan, a, key)
        if plan.is_statement:
            _render_funds_without_ticker(plan, state, key)
        b1, b2 = st.columns([1, 1])
        if b1.button("Confirm & import", type="primary", key=f"{key}_confirm", icon=material("check")):
            with st.spinner("Importing and fetching prices…"):
                result: ImportResult = commit_plan(plan, context=current_context("web:import"))
            bump_holdings_version()
            st.session_state["holdings_flash"] = result.message
            _close()
        if b2.button("Start over", key=f"{key}_restart2"):
            reset_import_flow(key)
            st.rerun()


# ── Retirement-plan statements (PDF) ─────────────────────────────────────────

def _statement_options(key: str) -> ImportOptions:
    """The person's choices from the preview widgets (read from session state, so the plan is rebuilt with them on every change)."""
    ss = st.session_state
    funds: dict[str, dict] = {}
    for k, v in list(ss.items()):
        if not isinstance(k, str):
            continue
        for tag, field in ((f"{key}_fp_", "proxy"), (f"{key}_ft_", "ticker"), (f"{key}_fm_", "map_to")):
            if k.startswith(tag):
                funds.setdefault(k[len(tag):], {})[field] = v or ""
    amap = {k[len(f"{key}_am_"):]: v for k, v in list(ss.items()) if isinstance(k, str) and k.startswith(f"{key}_am_") and isinstance(v, int)}
    rm = ss.get(f"{key}_remove_missing")
    return ImportOptions(remove_missing=bool(rm) if rm is not None else None, funds=funds, account_map=amap)


def _render_statement_header(plan: ImportPlan, key: str) -> None:
    m = plan.statement_meta
    bits = [m.get("plan_name"), m.get("provider"), (f"{m['period_start']} → {m['period_end']}" if m.get("period_start") and m.get("period_end") else m.get("period_end"))]
    st.markdown(f'<div style="font-size:0.85rem;color:#374151;margin:2px 0 6px"><b>Retirement-plan statement</b> · '
                + " · ".join(esc(b) for b in bits if b) + "</div>", unsafe_allow_html=True)
    ck = plan.check or {}
    if ck.get("ending_balance") is not None and ck.get("sum_of_rows") is not None:
        ok = bool(ck.get("ok"))
        st.markdown(f'<div style="font-size:0.8rem;color:{SUCCESS if ok else WARNING}">Funds add up to <b>{fmt_money(ck["sum_of_rows"])}</b> · statement '
                    f'ending balance <b>{fmt_money(ck["ending_balance"])}</b>'
                    + ("" if ok else f' · difference <b>{fmt_money(ck["difference"])}</b>') + "</div>", unsafe_allow_html=True)
    extras = []
    if plan.loan_balance is not None:
        extras.append(f"plan loan balance <b>{fmt_money(plan.loan_balance)}</b> (recorded on the account; not a holding)")
    if plan.vested_balance is not None:
        total = (plan.check or {}).get("ending_balance") or (plan.check or {}).get("sum_of_rows")
        extras.append(f"vested <b>{fmt_money(plan.vested_balance)}</b>" + (f" · unvested <b>{fmt_money(max(0.0, total - plan.vested_balance))}</b>" if total else ""))
    if extras:
        st.markdown('<div style="font-size:0.8rem;color:#374151">' + " · ".join(extras) + "</div>", unsafe_allow_html=True)
    for w in plan.warnings:
        st.warning(w, icon=material("warning"))
    st.checkbox("Also remove positions in these accounts that are not on this statement", value=False, key=f"{key}_remove_missing",
                help="Off by default: a quarterly statement does not have to list everything an account holds, so what it leaves out is kept.")


def _render_statement_account_extras(plan: ImportPlan, a, key: str) -> None:
    if a.matched_existing:
        st.caption(f"Matched to your existing account {esc(a.label)}.")
    if a.kept_missing:
        st.caption(f"Kept (not on this statement): {esc(', '.join(a.kept_missing))}")
    from portfolio_agent.services.account_service import list_accounts_for
    mine = [x for x in list_accounts_for(current_context("web:import")) if not x.get("is_paper")]
    if mine:
        ids = [None] + [x["account_id"] for x in mine]
        labels = {None: "Automatic (match by name, else a new account)", **{x["account_id"]: f"{x.get('display_name') or x['account_number']} · {broker_label(x['broker'])}" for x in mine}}
        st.selectbox("Import into", ids, key=f"{key}_am_{a.account_number}", format_func=lambda i: labels[i], index=0)


def _render_funds_without_ticker(plan: ImportPlan, state: dict, key: str) -> None:
    rows = [(a, r) for a in plan.accounts for r in a.funds_no_ticker]
    if not rows:
        return
    st.markdown("**Funds with no ticker**")
    st.caption("A fund your plan prices itself (a collective trust, a stable value or cash-reserve fund) has no market symbol. It is kept as a fund with no "
               "ticker: matched to the one you already hold, or created new. Its price comes from this statement and is dated by it. A proxy ticker "
               "(a market symbol that behaves like it) is optional and only used for analysis — it is never shown as your holding.")
    from portfolio_agent.services.account_service import list_cit_instruments_for
    owned = list_cit_instruments_for(current_context("web:import"))
    sugg = state.setdefault("suggestions", {})
    from portfolio_agent.tools.fund_name_lookup import looks_like_public_fund
    cand_rows = [r for _, r in rows if not r.get("resolved_by") and looks_like_public_fund(r.get("fund_name"), r.get("instrument_hint"))]
    if cand_rows and st.button("Look up possible tickers for funds that look like public funds", key=f"{key}_lookup", icon=material("search")):
        from portfolio_agent.tools.fund_name_lookup import suggest_tickers
        with st.spinner("Searching by fund name…"):
            sugg.update(suggest_tickers([dict(r, ticker_less=True) for r in cand_rows]))
        st.rerun()
    for a, r in rows:
        fk = r["fund_key"]
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([3.2, 1.3, 1.3, 1.6])
            c1.markdown(f"**{esc(r['fund_name'])}**<br><span style='font-size:0.75rem;color:#64748B'>{esc(a.label)} · {esc(r.get('instrument_hint') or '')}</span>",
                        unsafe_allow_html=True)
            c2.markdown(f"<div style='font-size:0.8rem'>Units<br><b>{'—' if r.get('shares') is None else _fmt_shares(r['shares'])}</b></div>", unsafe_allow_html=True)
            c3.markdown(f"<div style='font-size:0.8rem'>Price<br><b>{'—' if r.get('current_price') is None else fmt_money(r['current_price'])}</b></div>", unsafe_allow_html=True)
            c4.markdown(f"<div style='font-size:0.8rem'>Value<br><b>{'—' if r.get('current_value') is None else fmt_money(r['current_value'])}</b></div>", unsafe_allow_html=True)
            if r.get("resolved_by"):
                st.caption(f"Using your confirmed ticker {esc(r['ticker'])} — it will be treated and priced like any other fund.")
            elif r["cit_status"] == "matched":
                st.caption(f"Matched to a fund you already hold: {esc(r.get('cit_name') or r['ticker'])}")
            else:
                st.caption("New fund with no ticker" + (" (several of your funds look alike, so none was assumed)" if r.get("ambiguous") else "") + ".")
            d1, d2, d3 = st.columns(3)
            d1.text_input("Proxy ticker (optional)", key=f"{key}_fp_{fk}", placeholder="e.g. VOO").upper()
            opts = ["", "__new__"] + [c["ticker"] for c in owned]
            d2.selectbox("Treat as", opts, key=f"{key}_fm_{fk}", format_func=lambda o: {"": "Automatic", "__new__": "A new fund"}.get(o, f"Existing: {next((c['name'] or c['ticker'] for c in owned if c['ticker'] == o), o)}"))
            if sugg.get(fk):
                topts = [""] + [c["symbol"] for c in sugg[fk]]
                d3.selectbox("Suggested ticker (confirm to use)", topts, key=f"{key}_ft_{fk}",
                             format_func=lambda t: "None — keep as a fund with no ticker" if not t else
                             f"{t} · {next(c['name'] for c in sugg[fk] if c['symbol'] == t)} ({next(c['score'] for c in sugg[fk] if c['symbol'] == t):.0%} match)")


# ── Fact-sheet breakdown for a fund with no ticker ───────────────────────────

_BREAKDOWN_SECTORS = ["Technology", "Healthcare", "Financial Services", "Consumer Cyclical", "Communication Services", "Consumer Defensive",
                      "Basic Materials", "Energy", "Industrials", "Utilities", "Real Estate"]
_BREAKDOWN_CLASSES = [("stock", "Stocks"), ("bond", "Bonds"), ("cash", "Cash"), ("other", "Other")]


def render_manual_breakdown_form(key: str = "mb") -> None:
    """
    Type in what a plan fact sheet says a fund with no ticker is made of: asset-class percentages (must add up to 100), optional sector percentages
    (the share of the stock part; must add up to 100 if any is given), and the date of the fact sheet. It is PRIVATE to you and replaces a proxy
    ticker for that fund in look-through and Portfolio Health. Saved through fund_data_service.set_manual_breakdown (validated, audited).
    """
    from portfolio_agent.services import fund_data_service as fds
    from portfolio_agent.services.account_service import list_cit_instruments_for
    ctx = current_context("web:breakdown")
    funds = list_cit_instruments_for(ctx)
    if not funds:
        st.caption("Funds with no ticker that you hold will appear here.")
        return
    by = {f["ticker"]: f for f in funds}
    pick = st.selectbox("Fund", list(by), key=f"{key}_fund", format_func=lambda t: by[t]["name"] or t)
    try:
        cur = fds.get_manual_breakdown_for(ctx, pick)
    except Exception as exc:
        st.error(str(exc), icon=material("error"))
        return
    if cur:
        st.caption("Your current breakdown: " + ", ".join(f"{k} {v:g}%" for k, v in cur["asset_class"].items()) + (f" (as of {cur['as_of']})" if cur.get("as_of") else ""))
    cols = st.columns(4)
    ac = {k: cols[i].number_input(f"{label} (%)", 0.0, 100.0, float((cur or {}).get("asset_class", {}).get(k, 0.0)), 1.0, key=f"{key}_ac_{pick}_{k}")
          for i, (k, label) in enumerate(_BREAKDOWN_CLASSES)}
    total = sum(ac.values())
    (st.success if abs(total - 100.0) <= 0.01 else st.warning)(f"Asset classes add up to {total:g}%" + ("" if abs(total - 100.0) <= 0.01 else " — they must add up to 100%."))
    sec: dict = {}
    with st.expander("Sector split of the stock part (optional)"):
        scols = st.columns(3)
        for i, name in enumerate(_BREAKDOWN_SECTORS):
            sec[name] = scols[i % 3].number_input(f"{name} (%)", 0.0, 100.0, float(((cur or {}).get("sector") or {}).get(name, 0.0)), 1.0, key=f"{key}_sc_{pick}_{name}")
        stotal = sum(sec.values())
        if stotal:
            (st.success if abs(stotal - 100.0) <= 0.01 else st.warning)(f"Sectors add up to {stotal:g}%")
    asof = st.date_input("Fact sheet date", value=date.today(), max_value=date.today(), key=f"{key}_asof_{pick}")
    b1, b2 = st.columns(2)
    if b1.button("Save breakdown", type="primary", key=f"{key}_save", icon=material("check"), disabled=abs(total - 100.0) > 0.01):
        try:
            fds.set_manual_breakdown(ctx, pick, {k: v for k, v in ac.items() if v}, {k: v for k, v in sec.items() if v} or None, as_of=asof.isoformat())
            st.session_state["holdings_flash"] = f"Saved your breakdown for {by[pick]['name'] or pick}."
        except (ValueError, PermissionError) as exc:
            st.session_state["holdings_flash"] = f"Could not save: {exc}"
        bump_holdings_version()
        st.rerun()
    if cur and b2.button("Remove my breakdown", key=f"{key}_clear", icon=material("delete")):
        fds.clear_manual_breakdown(ctx, pick)
        bump_holdings_version()
        st.session_state["holdings_flash"] = "Breakdown removed."
        st.rerun()


# ── Manual position entry (shared) ───────────────────────────────────────────

_NEW_ACCOUNT = "__new__"


def account_option_label(acct: dict) -> str:
    name = acct["account_name"] or acct["account_number"] or "Unnamed account"
    suffix = f" ({acct['masked']})" if acct.get("masked") and acct["masked"] != name else ""
    return f"{broker_label(acct['broker'])} · {name}{suffix}"


def render_add_position_form(accounts: list[dict], key: str = "add", on_close: Callable[[], None] | None = None) -> None:
    """Add exactly one position to an existing account (chosen by account_id) or a new manual account."""
    by_id = {a["account_id"]: a for a in accounts}
    options = [a["account_id"] for a in sorted(accounts, key=account_option_label)] + [_NEW_ACCOUNT]
    chosen = st.selectbox("Account", options, index=0 if accounts else len(options) - 1, key=f"{key}_acct_choice",
                          format_func=lambda k: ("＋ Create new account…" if k == _NEW_ACCOUNT
                                                 else account_option_label(by_id[k]) if k in by_id else str(k)),
                          help="Every account is its own bucket — adding here never affects other accounts.")
    if chosen == _NEW_ACCOUNT:
        nc1, nc2 = st.columns([3, 2])
        new_name = nc1.text_input("New account name", placeholder="e.g. Robinhood brokerage", key=f"{key}_new_acct_name").strip()
        new_type = nc2.selectbox("Account type", ACCOUNT_TYPES, key=f"{key}_new_acct_type")
        target = {"broker": "manual", "account_number": new_name, "account_name": new_name, "account_type": new_type}
    else:
        acct = by_id[chosen]
        first = acct["holdings"][0] if acct["holdings"] else {}
        target = {"broker": acct["broker"], "account_number": acct["account_number"],
                  "account_name": acct["account_name"], "account_type": first.get("account_type")}
        if acct["broker"] != "manual":
            st.caption("This account is fed by a broker file. A position added here stays until the next import for this account replaces its complete holdings.")
    pc1, pc2, pc3 = st.columns(3)
    p_ticker = pc1.text_input("Ticker", placeholder="AAPL", key=f"{key}_ticker").upper().strip()
    p_shares = pc2.number_input("Shares", min_value=0.0, step=0.001, format="%.3f", key=f"{key}_shares")
    p_cost = pc3.number_input("Avg cost / share ($)", min_value=0.0, step=0.01, key=f"{key}_cost")
    b1, b2 = st.columns([1, 1])
    if b1.button("Add position", type="primary", key=f"{key}_submit", icon=material("add")):
        if not p_ticker:
            st.warning("Enter a ticker symbol."); return
        if chosen == _NEW_ACCOUNT and not target["account_name"]:
            st.warning("Give the new account a name."); return
        holding = {"ticker": p_ticker, "description": "", "shares": float(p_shares) if p_shares else None,
                   "avg_cost": float(p_cost) if p_cost else None,
                   "cost_basis_total": round(p_shares * p_cost, 2) if p_shares and p_cost else None,
                   "current_price": None, "current_value": None, "sector": "",
                   **{k: target[k] for k in ("account_name", "account_number", "account_type")}}
        enriched = _enrich_prices([holding])[0]
        ctx = current_context("web:add_position")
        try:
            if chosen == _NEW_ACCOUNT:
                account_pk = create_account(ctx, broker="manual", display_name=new_name, account_type=new_type)["account_id"]
            else:
                account_pk = acct["account_pk"]
            add_position(ctx, account_pk, enriched, as_of_date=date.today().isoformat(), reason="added manually")
        except DuplicateAccount:
            st.error(f"An account named {target['account_name']} already exists — choose it from the list.",
                     icon=material("error")); return
        except DuplicatePosition:
            st.error(f"{p_ticker} is already in {target['account_name'] or 'this account'}. Select it in the holdings table to edit it.",
                     icon=material("error")); return
        bump_holdings_version()
        st.session_state["holdings_flash"] = f"Added {p_ticker} to {target['account_name'] or 'account'}."
        if on_close:
            on_close()
        st.rerun()
    if on_close and b2.button("Cancel", key=f"{key}_cancel"):
        on_close(); st.rerun()


def render_add_cit_form(accounts: list[dict], key: str = "add_cit") -> None:
    """
    Add a fund that has no ticker — typically a 401(k) collective investment trust — to an existing account.
    It is keyed by a synthetic "CIT:..." identifier, never priced from the market and never predicted; the
    price is entered here by hand. An optional proxy ticker (e.g. VOO for an S&P 500 CIT) is used for
    analytics only and is never shown as a holding.
    """
    if not accounts:
        st.info("Add or import an account first, then add its ticker-less funds here.", icon=material("account_balance"))
        return
    by_id = {a["account_id"]: a for a in accounts}
    chosen = st.selectbox("Account", sorted(by_id, key=lambda k: account_option_label(by_id[k])), key=f"{key}_acct",
                          format_func=lambda k: account_option_label(by_id[k]))
    c1, c2 = st.columns(2)
    plan = c1.text_input("Plan name", placeholder="e.g. Acme Corp 401(k)", key=f"{key}_plan").strip()
    fund = c2.text_input("Fund name", placeholder="e.g. S&P 500 Index Fund (CIT)", key=f"{key}_fund").strip()
    c3, c4, c5, c6 = st.columns(4)
    klass = c3.selectbox("Asset class", sorted(ASSET_CLASSES), index=sorted(ASSET_CLASSES).index("UNKNOWN"), key=f"{key}_class")
    proxy = c4.text_input("Proxy ticker (optional)", placeholder="VOO", key=f"{key}_proxy",
                          help="Analytics only — a market symbol that behaves like this fund. Never shown as your holding.").upper().strip()
    shares = c5.number_input("Units", min_value=0.0, step=0.001, format="%.3f", key=f"{key}_units")
    price = c6.number_input("Unit price ($)", min_value=0.0, step=0.01, key=f"{key}_price",
                            help="Entered by hand — update it from your plan statement when it changes.")
    if st.button("Add fund", type="primary", key=f"{key}_submit", icon=material("add")):
        if not fund:
            st.warning("Enter the fund name."); return
        ctx = current_context("web:add_cit")
        try:
            inst = create_synthetic_instrument(ctx, plan_name=plan, fund_name=fund, asset_class=klass,
                                               proxy_ticker=proxy or None, reason="added from Accounts page")
            add_position(ctx, by_id[chosen]["account_pk"],
                         {"ticker": inst["ticker"], "description": inst["name"], "shares": float(shares) or None,
                          "current_price": float(price) or None,
                          "current_value": round(shares * price, 2) if shares and price else None},
                         as_of_date=date.today().isoformat(), reason="added manually (no ticker)")
        except DuplicatePosition:
            st.error("That fund is already in this account.", icon=material("error")); return
        except ValueError as exc:
            st.error(str(exc), icon=material("error")); return
        bump_holdings_version()
        st.session_state["holdings_flash"] = f"Added {fund} to {by_id[chosen]['account_name'] or 'account'}."
        st.rerun()


@st.dialog("Remove account?")
def confirm_remove(account_pk: int, label: str, n_positions: int) -> None:
    """Confirmation before PERMANENTLY deleting an account with its positions and recorded cash (archive is the reversible option)."""
    st.warning(f"You're about to permanently remove **{n_positions} position{'s' if n_positions != 1 else ''}** in **{esc(label)}** "
               "from your portfolio, together with its recorded cash balance.\n\n"
               "This can't be undone — to restore them you'll need to import the holdings file again. "
               "If you only want it out of the way, use Archive instead.", icon=material("warning"))
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="rm_cancel", width="stretch"):
        st.rerun()
    if c2.button("Yes, remove permanently", key="rm_confirm", type="primary", icon=material("delete"), width="stretch"):
        res = delete_account_permanently(current_context("web:accounts"), account_pk, reason="user removed from Accounts page")
        bump_holdings_version()
        n = res["positions"]
        st.session_state["holdings_flash"] = f"Removed {n} position{'s' if n != 1 else ''} from {label}."
        st.rerun()
