"""
Investor profile UI — the short, optional "how do you want your money invested" section of the Profile page, and the
admin-only "Investor settings" editor. Layout only: every number, label and rule comes from
portfolio_agent.services.investor_service (writes, audited), tools.portfolio_policy (the effective policy) and
tools.investor_settings_db (the global settings). Nothing here decides an allocation or a profile.

Kept deliberately simple for the user: everyone starts as Moderate with a $3,000 emergency reserve, with zero input.
The quiz, a direct pick, a custom allocation, the limits source and goals are all optional.
"""
from __future__ import annotations

import html
import json
from datetime import date

import streamlit as st

from portfolio_agent.domain import ALLOCATION_ASSET_CLASSES, GOAL_TYPES, INSTRUMENT_TYPES, RISK_PROFILES
from portfolio_agent.services import investor_service as svc
from portfolio_agent.tools import investor_settings_db as sdb
from portfolio_agent.tools.portfolio_policy import get_effective_policy
from portfolio_agent.tools.risk_quiz import is_above_cap
from web.styles import PRIMARY, WARNING, WARNING_LIGHT, badge_html, card, material, section_tile

_CLASS_LABELS = {
    "US_EQUITY": "US stocks", "INTL_EQUITY": "International stocks", "FIXED_INCOME": "Bonds",
    "REAL_ESTATE": "Real estate", "COMMODITY": "Commodities", "CASH": "Cash",
}
_BAR_COLORS = {"US_EQUITY": "#2563EB", "INTL_EQUITY": "#7C3AED", "FIXED_INCOME": "#059669",
               "REAL_ESTATE": "#D97706", "COMMODITY": "#B45309", "CASH": "#6B7280"}


def money(v: float) -> str:
    return f"${v:,.0f}" if float(v).is_integer() else f"${v:,.2f}"


def allocation_bars_html(allocation: dict) -> str:
    """Pure: one horizontal bar per asset class, filled to its target, with the allowed band beside it."""
    rows = []
    for cls in ALLOCATION_ASSET_CLASSES:
        band = (allocation or {}).get(cls)
        if not band or (band["target"] == 0 and band["max"] == 0):
            continue
        rows.append(
            f'<div style="display:flex;align-items:center;gap:10px;margin:5px 0;font-size:0.82rem">'
            f'<div style="width:150px;color:#374151">{html.escape(_CLASS_LABELS.get(cls, cls))}</div>'
            f'<div style="flex:1;background:#F3F4F6;border-radius:6px;height:10px">'
            f'<div style="width:{band["target"]:.0f}%;background:{_BAR_COLORS.get(cls, PRIMARY)};height:10px;border-radius:6px"></div></div>'
            f'<div style="width:130px;text-align:right;color:#111827"><b>{band["target"]:.0f}%</b> '
            f'<span style="color:#9CA3AF">({band["min"]:.0f}–{band["max"]:.0f}%)</span></div></div>')
    return "".join(rows)


def _flash(msg: str) -> None:
    st.session_state["profile_flash"] = msg
    st.rerun()


def _source_note(state: dict) -> str:
    return {"DEFAULT": "default", "QUIZ": "from your quiz", "PICKED": "your choice"}.get(state["source"], "")


# ═════════════════════════════════════════════════════════════════════════════
# The user's section
# ═════════════════════════════════════════════════════════════════════════════

def render_investor_profile(ctx, user_profile) -> None:
    """Profile card, reserve, quiz, pick, custom allocation, limits source and goals — all optional."""
    state = svc.get_investor_state(ctx)
    policy = get_effective_policy(ctx)
    profiles = sdb.get_risk_profile_settings()
    current = profiles[state["profile"]]

    # ── Your profile ──
    flag = ""
    if state["above_cap"] and state["above_cap_acknowledged"]:
        flag = " " + badge_html("above your quiz result", WARNING, WARNING_LIGHT)
    alloc_note = "your own allocation" if policy.allocation_source == "CUSTOM" else "profile default"
    card(
        f'<div style="font-size:0.7rem;font-weight:700;text-transform:uppercase;letter-spacing:0.08em;color:#6B7280">Your profile</div>'
        f'<div style="margin:6px 0 2px;font-size:1.15rem;font-weight:800;color:#111827">'
        f'{html.escape(current["display_name"])} <span style="font-weight:500;color:#9CA3AF;font-size:0.9rem">'
        f'({html.escape(_source_note(state))})</span>{flag}</div>'
        f'<div style="font-size:0.85rem;color:#4B5563;margin-bottom:10px">{html.escape(current["description"])}</div>'
        f'<div style="font-size:0.7rem;font-weight:700;text-transform:uppercase;letter-spacing:0.08em;color:#6B7280;margin-bottom:2px">'
        f'Target allocation · {alloc_note}</div>{allocation_bars_html(policy.target_allocation)}',
    )

    # ── Emergency reserve ──
    own = state["emergency_reserve_source"] == "USER"
    default_amount = sdb.get_portfolio_settings()["default_emergency_reserve_amount"]
    r1, r2, r3 = st.columns([2.2, 1, 1.4], vertical_alignment="bottom")
    amount = r1.number_input(
        f"Emergency cash reserve — {money(state['emergency_reserve_amount'])} "
        f"({'your amount' if own else 'default'})", min_value=0.0, step=100.0,
        value=float(state["emergency_reserve_amount"]), key="reserve_amount",
        help="Cash you want to keep available for emergencies, in dollars. Only cash in taxable and cash accounts counts "
             "toward it — money inside a 401(k) or IRA isn't available without penalties or taxes.")
    if r2.button("Save", key="reserve_save", icon=material("save")):
        try:
            svc.set_emergency_reserve(ctx, amount, reason="set on Profile page")
        except ValueError as exc:
            st.error(str(exc), icon=material("error"))
        else:
            _flash(f"Emergency reserve set to {money(amount)}.")
    if own and r3.button(f"Reset to default ({money(default_amount)})", key="reserve_reset"):
        svc.set_emergency_reserve(ctx, None, reason="reset on Profile page")
        _flash(f"Emergency reserve is back to the default ({money(default_amount)}).")

    # ── Quiz ──
    quiz = sdb.get_quiz_settings()
    _t_quiz = section_tile("Take the 3-question quiz", badge_text="optional", expanded=False, key="inv_quiz", native=True)
    if _t_quiz:
        with _t_quiz:
            st.caption("Skip any question — it counts as the middle answer. The first question sets a ceiling on what "
                       "your situation can handle; the others show your comfort with risk. You get the more careful of the two.")
            answers = {}
            for q in quiz["questions"]:
                opts = [o["key"] for o in q["options"]]
                labels = {o["key"]: o["label"] for o in q["options"]}
                answers[q["id"]] = st.radio(q["text"], opts, index=None, key=f"quiz_{q['id']}",
                                            format_func=lambda k, labels=labels: labels[k])
            if st.button("Score my answers", key="quiz_submit", type="primary"):
                result = svc.take_quiz(ctx, answers)
                capped = result.preference_profile != result.profile
                _flash(f"Your answers point to {profiles[result.profile]['display_name']}"
                       + (" — your time horizon is the limiting factor." if capped else "."))

    # ── Pick a profile ──
    _t_pick = section_tile("Pick a profile", badge_text="skip the quiz", expanded=False, key="inv_pick", native=True)
    if _t_pick:
        with _t_pick:
            pick = st.radio("Profile", list(RISK_PROFILES), index=list(RISK_PROFILES).index(state["profile"]),
                            key="pick_profile", horizontal=True,
                            format_func=lambda p: profiles[p]["display_name"], label_visibility="collapsed")
            st.caption(profiles[pick]["description"])
            above = is_above_cap(pick, state["cap_profile"])
            ack = False
            if above:
                st.warning(f"{profiles[pick]['display_name']} is riskier than the "
                           f"{profiles[state['cap_profile']]['display_name']} your time horizon suggested.",
                           icon=material("warning"))
                ack = st.checkbox("I understand — use it anyway", key="pick_ack")
            if st.button("Use this profile", key="pick_submit", disabled=(above and not ack)):
                try:
                    svc.pick_profile(ctx, pick, acknowledge_above_cap=ack, reason="picked on Profile page")
                except svc.AcknowledgmentRequired as exc:
                    st.error(str(exc), icon=material("error"))
                else:
                    _flash(f"Profile set to {profiles[pick]['display_name']}.")

    # ── Custom allocation ──
    _t_alloc = section_tile("Custom target allocation", badge_text="optional", expanded=False, key="inv_alloc", native=True)
    if _t_alloc:
        with _t_alloc:
            st.caption("Replace the profile's targets with your own. Targets must add up to 100%, and each band must "
                       "contain its target.")
            base = policy.target_allocation
            new_alloc, total = {}, 0.0
            hdr = st.columns([2, 1, 1, 1])
            for h, c in zip(("Asset class", "Target %", "Min %", "Max %"), hdr):
                c.markdown(f"**{h}**")
            for cls in ALLOCATION_ASSET_CLASSES:
                b = base.get(cls, {"target": 0.0, "min": 0.0, "max": 0.0})
                c0, c1, c2, c3 = st.columns([2, 1, 1, 1], vertical_alignment="center")
                c0.write(_CLASS_LABELS.get(cls, cls))
                t = c1.number_input(f"{cls} target", 0.0, 100.0, float(b["target"]), 1.0, key=f"ca_t_{cls}", label_visibility="collapsed")
                lo = c2.number_input(f"{cls} min", 0.0, 100.0, float(b["min"]), 1.0, key=f"ca_lo_{cls}", label_visibility="collapsed")
                hi = c3.number_input(f"{cls} max", 0.0, 100.0, float(b["max"]), 1.0, key=f"ca_hi_{cls}", label_visibility="collapsed")
                total += t
                if t or hi:
                    new_alloc[cls] = {"target": t, "min": lo, "max": hi}
            st.caption(f"Targets add up to {total:g}%.")
            a1, a2, _ = st.columns([1.2, 1.4, 3])
            if a1.button("Save my allocation", key="ca_save", type="primary"):
                try:
                    svc.set_custom_allocation(ctx, new_alloc, reason="set on Profile page")
                except ValueError as exc:
                    st.error(str(exc), icon=material("error"))
                else:
                    _flash("Custom allocation saved.")
            if state["custom_allocation"] and a2.button("Use profile default", key="ca_clear"):
                svc.clear_custom_allocation(ctx, reason="reset on Profile page")
                _flash("Back to the profile's target allocation.")

    # ── Limits source ──
    _t_lim = section_tile("Concentration limits", badge_text=f"using {user_profile.limits_source}", expanded=False,
                          key="inv_limits", native=True)
    if _t_lim:
        with _t_lim:
            ps = profiles[state["profile"]]
            rows = [("Max sector", ps["max_sector_pct"], user_profile.max_sector_pct),
                    ("Max issuer", ps["max_issuer_pct"], user_profile.max_issuer_pct),
                    ("Max position", ps["max_position_pct"], user_profile.max_post_trade_position_pct * 100),
                    ("Max share of new cash per candidate", ps["max_candidate_pct_of_cash"],
                     user_profile.max_per_candidate_pct_of_cash * 100)]
            st.dataframe([{"Limit": n, f"{ps['display_name']} profile": f"{p:g}%", "Your own numbers": f"{c:g}%"}
                          for n, p, c in rows], hide_index=True, width="stretch")
            choice = st.radio("Use", ["profile", "custom"], index=0 if user_profile.limits_source == "profile" else 1,
                              horizontal=True, key="limits_source_choice",
                              format_func=lambda v: "My profile's limits" if v == "profile" else "My own numbers")
            if st.button("Save", key="limits_source_save"):
                svc.set_limits_source(ctx, choice, reason="set on Profile page")
                _flash("Limits source updated.")

    # ── Goals ──
    goals = svc.list_goals(ctx)
    _t_goals = section_tile("Goals", badge_text=f"{len(goals)} saved" if goals else "optional", expanded=False,
                            key="inv_goals", native=True)
    if _t_goals:
        with _t_goals:
            st.caption("Optional notes about what the money is for. Nothing depends on them yet.")
            for g in goals:
                g1, g2, g3 = st.columns([5, 1, 1], vertical_alignment="center")
                g1.markdown(f"**{html.escape(g['name'])}** · {g['goal_type'].title()}"
                            + (f" · {money(g['target_amount'])}" if g["target_amount"] else "")
                            + (f" · by {g['target_date']}" if g["target_date"] else "")
                            + (" · done" if g["status"] == "DONE" else ""))
                if g["status"] == "ACTIVE" and g2.button("Done", key=f"goal_done_{g['goal_id']}"):
                    svc.update_goal(ctx, g["goal_id"], status="DONE")
                    st.rerun()
                if g3.button("Remove", key=f"goal_rm_{g['goal_id']}"):
                    svc.remove_goal(ctx, g["goal_id"])
                    st.rerun()
            with st.form("goal_add", clear_on_submit=True):
                f1, f2, f3, f4 = st.columns([1.3, 2.2, 1.3, 1.4])
                gtype = f1.selectbox("Type", sorted(GOAL_TYPES), format_func=str.title)
                gname = f2.text_input("Name", placeholder="e.g. House down payment")
                gamt = f3.number_input("Target ($, optional)", min_value=0.0, step=1000.0, value=0.0)
                gdate = f4.date_input("By (optional)", value=None, format="YYYY-MM-DD")
                if st.form_submit_button("Add goal"):
                    try:
                        svc.add_goal(ctx, goal_type=gtype, name=gname, target_amount=gamt or None,
                                     target_date=gdate.isoformat() if gdate else None)
                    except ValueError as exc:
                        st.error(str(exc), icon=material("error"))
                    else:
                        st.rerun()

    st.caption("APEX is an educational tool, not investment advice. Profiles, targets and reserves are starting points "
               "you can change — they do not take into account your full financial situation.")


# ═════════════════════════════════════════════════════════════════════════════
# Admin: Investor settings
# ═════════════════════════════════════════════════════════════════════════════

def render_investor_admin(ctx) -> None:
    """Admin-only editor for risk_quiz_settings, risk_profile_settings and portfolio_settings, with reset to defaults.
    Every write goes through investor_service, which re-checks admin server-side."""
    _tile = section_tile("Investor settings", badge_text="admin", badge_color=PRIMARY, expanded=False, key="admin_investor")
    if not _tile:
        return
    with _tile:
        t_res, t_prof, t_quiz, t_fund, t_health, t_hz, t_edges, t_cad, t_plan, t_src, t_chat = st.tabs(
            ["Default emergency reserve", "Profiles", "Quiz", "Fund data & snapshots", "Health thresholds", "Horizons by type", "Return buckets", "Schedule cadence", "Trade Plan", "Fund sources", "Chat"])

        with t_res:
            ps = sdb.get_portfolio_settings()
            with st.form("admin_portfolio_settings"):
                amt = st.number_input("Default emergency reserve ($)", min_value=0.0, step=100.0,
                                      value=float(ps["default_emergency_reserve_amount"]),
                                      help="Used for every user who hasn't set their own amount.")
                st.caption(f"Version {ps['version']} · updated {ps['updated_at'][:16].replace('T', ' ')}"
                           + (f" by {ps['updated_by']}" if ps.get("updated_by") else ""))
                c1, c2 = st.columns(2)
                save = c1.form_submit_button("Save", type="primary")
                reset = c2.form_submit_button("Reset to default")
            if save or reset:
                # "Reset" here puts back the default RESERVE only; the fund-data settings have their own reset
                _admin_call(lambda: svc.update_portfolio_settings(
                    ctx, expected_version=ps["version"],
                    default_emergency_reserve_amount=sdb.DEFAULT_EMERGENCY_RESERVE_AMOUNT if reset else amt),
                            "Default emergency reserve " + ("reset." if reset else "saved."))

        with t_prof:
            all_profiles = sdb.get_risk_profile_settings()
            name = st.selectbox("Profile", list(RISK_PROFILES), key="admin_profile_pick",
                                format_func=lambda p: all_profiles[p]["display_name"])
            cur = all_profiles[name]
            with st.form(f"admin_profile_{name}"):
                d1, d2 = st.columns([1, 3])
                dn = d1.text_input("Display name", cur["display_name"])
                desc = d2.text_area("Description", cur["description"], height=70)
                n1, n2, n3, n4, n5 = st.columns(5)
                pos = n1.number_input("Max position %", 0.0, 100.0, float(cur["max_position_pct"]), 1.0)
                iss = n2.number_input("Max issuer %", 0.0, 100.0, float(cur["max_issuer_pct"]), 1.0)
                sec = n3.number_input("Max sector %", 0.0, 100.0, float(cur["max_sector_pct"]), 1.0)
                cand = n4.number_input("Max candidate % of cash", 0.0, 100.0, float(cur["max_candidate_pct_of_cash"]), 1.0)
                lev = n5.number_input("Max leveraged/inverse %", 0.0, 100.0, float(cur["max_leveraged_inverse_pct"]), 1.0)
                st.markdown("**Target allocation (%)**")
                alloc = {}
                total = 0.0
                for cls in ALLOCATION_ASSET_CLASSES:
                    b = cur["allocation"].get(cls, {"target": 0.0, "min": 0.0, "max": 0.0})
                    c0, c1, c2, c3 = st.columns([2, 1, 1, 1], vertical_alignment="center")
                    c0.write(_CLASS_LABELS.get(cls, cls))
                    t = c1.number_input("target", 0.0, 100.0, float(b["target"]), 1.0, key=f"ap_t_{name}_{cls}", label_visibility="collapsed")
                    lo = c2.number_input("min", 0.0, 100.0, float(b["min"]), 1.0, key=f"ap_lo_{name}_{cls}", label_visibility="collapsed")
                    hi = c3.number_input("max", 0.0, 100.0, float(b["max"]), 1.0, key=f"ap_hi_{name}_{cls}", label_visibility="collapsed")
                    total += t
                    if t or hi:
                        alloc[cls] = {"target": t, "min": lo, "max": hi}
                st.caption(f"Targets add up to {total:g}% (must be 100).")
                allowed = st.multiselect("Allowed instrument types", sorted(INSTRUMENT_TYPES),
                                         default=[t for t in cur["allowed_instrument_types"] if t in INSTRUMENT_TYPES])
                st.caption(f"Version {cur['version']} · updated {cur['updated_at'][:16].replace('T', ' ')}"
                           + (f" by {cur['updated_by']}" if cur.get("updated_by") else ""))
                b1, b2, b3 = st.columns([1, 1.4, 1.6])
                save = b1.form_submit_button("Save", type="primary")
                reset_one = b2.form_submit_button(f"Reset {all_profiles[name]['display_name']}")
                reset_all = b3.form_submit_button("Reset all three profiles")
            if save:
                _admin_call(lambda: svc.update_risk_profile_settings(
                    ctx, name, expected_version=cur["version"], display_name=dn, description=desc, allocation=alloc,
                    max_position_pct=pos, max_issuer_pct=iss, max_sector_pct=sec, max_candidate_pct_of_cash=cand,
                    max_leveraged_inverse_pct=lev, allowed_instrument_types=allowed), f"{dn} saved.")
            elif reset_one or reset_all:
                _admin_call(lambda: svc.reset_risk_profile_settings(ctx, None if reset_all else name),
                            "All three profiles reset." if reset_all else f"{all_profiles[name]['display_name']} reset.")

        with t_quiz:
            q = sdb.get_quiz_settings()
            with st.form("admin_quiz"):
                st.caption("Question text, options, point values, the cap rule and the preference thresholds are stored "
                           "as JSON. They are validated together before saving.")
                qj = st.text_area("Questions", json.dumps(q["questions"], indent=2), height=260)
                cj = st.text_area("Cap rule", json.dumps(q["cap_rules"], indent=2), height=120)
                tj = st.text_area("Preference thresholds", json.dumps(q["preference_thresholds"], indent=2), height=160)
                st.caption(f"Quiz version {q['quiz_version']} · settings version {q['version']}")
                c1, c2 = st.columns(2)
                save = c1.form_submit_button("Save quiz", type="primary")
                reset = c2.form_submit_button("Reset quiz to default")
            if save or reset:
                def _go():
                    if reset:
                        return svc.reset_quiz_settings(ctx)
                    try:
                        return svc.update_quiz_settings(ctx, expected_version=q["version"], questions=json.loads(qj),
                                                        cap_rules=json.loads(cj), preference_thresholds=json.loads(tj))
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"not valid JSON: {exc}")
                _admin_call(_go, "Quiz reset." if reset else "Quiz saved.")

        with t_fund:
            ps = sdb.get_portfolio_settings()
            with st.form("admin_fund_settings"):
                f1, f2 = st.columns(2)
                etf_ttl = f1.number_input("ETF data refresh (hours)", 0.5, 8760.0, float(ps["etf_data_ttl_hours"]), 1.0,
                                          help="How long an ETF's holdings / mix / expense ratio is reused before it is fetched again.")
                mf_ttl = f2.number_input("Mutual-fund data refresh (hours)", 0.5, 8760.0, float(ps["mutual_fund_data_ttl_hours"]), 1.0,
                                         help="Mutual funds publish holdings monthly or quarterly, so this is longer.")
                g1, g2, g3 = st.columns(3)
                cov = g1.number_input("Look-through minimum coverage (%)", 0.0, 100.0, float(ps["lookthrough_min_coverage_pct"]), 5.0,
                                      help="Below this share of your money explained, concentration checks use the funds "
                                           "themselves and say that fund contents are only partly known.")
                depth = g2.number_input("Look-through max depth", 1, 6, int(ps["lookthrough_max_depth"]), 1,
                                        help="How many fund-in-fund levels to open (a target-date fund holding index funds is 2).")
                exp = g3.number_input("High expense ratio (% a year)", 0.0, 10.0, float(ps["high_expense_ratio_pct"]), 0.05,
                                      help="Funds above this are flagged on the Portfolio Health page.")
                st.markdown("**SEC N-PORT (full fund holdings)** — the SEC contact string is the server's `EDGAR_USER_AGENT` environment variable, never stored here.")
                n1, n2, n3 = st.columns(3)
                ids_days = n1.number_input("SEC fund-ID table refresh (days)", 1.0, 365.0, float(ps["sec_fund_ids_refresh_days"]), 1.0,
                                           help="How long SEC's ticker -> fund-series table is reused before it is downloaded again.")
                nport_rps = n2.number_input("SEC requests per second", 1.0, 10.0, float(ps["nport_requests_per_second"]), 1.0,
                                            help="SEC allows at most 10 a second; this can only lower the rate.")
                nport_to = n3.number_input("SEC request timeout (seconds)", 5.0, 120.0, float(ps["nport_http_timeout_seconds"]), 5.0)
                st.markdown("**CUSIP / ISIN → ticker (OpenFIGI)** — only public security identifiers are sent. An API key is optional and is the "
                            "server's `OPENFIGI_API_KEY` environment variable, never stored here.")
                m0, m1, m2, m3 = st.columns(4)
                figi_on = m0.checkbox("Use OpenFIGI", value=bool(ps["openfigi_enabled"]),
                                      help="Off: only mappings already stored are used; nothing is sent anywhere.")
                figi_batch = m1.number_input("Identifiers per request", 1, 100, int(ps["openfigi_batch_size"]), 1,
                                             help="OpenFIGI allows 10 without a key and 100 with one; the lower limit is applied automatically.")
                map_days = m2.number_input("Re-check a mapping after (days)", 1.0, 3650.0, float(ps["mapping_refresh_days"]), 1.0,
                                           help="Applies to found and not-found results alike.")
                figi_max = m3.number_input("New identifiers per fund refresh", 1, 5000, int(ps["openfigi_max_ids_per_refresh"]), 10,
                                           help="Largest holdings are looked up first; the rest stay keyed by CUSIP until a later refresh.")
                lot_pick = st.selectbox("Default tax-lot method for sales", list(sdb.STANDING_LOT_METHODS),
                                        index=list(sdb.STANDING_LOT_METHODS).index(ps.get("default_lot_method") or "FIFO"),
                                        help="Used when a sale and its account name no method. The method is stored on each sale when it is "
                                             "recorded, so changing this never changes past sales.")
                stmt_days = st.number_input("Statement prices stay current for (days)", 1.0, 730.0, float(ps["statement_price_max_age_days"]), 5.0,
                                            help="A fund your plan prices itself (collective trust, stable value, plan cash reserve) takes its price from the "
                                                 "quarterly statement. This many days after the statement date it is flagged 'needs next statement'. "
                                                 "100 is one quarter plus slack.")
                snap = st.checkbox("Save a daily Portfolio Health snapshot", value=bool(ps["health_snapshot_enabled"]))
                st.caption(f"Version {ps['version']} · updated {ps['updated_at'][:16].replace('T', ' ')}"
                           + (f" by {ps['updated_by']}" if ps.get("updated_by") else ""))
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset all portfolio settings (incl. reserve)")
            if save or reset:
                _admin_call(lambda: svc.reset_portfolio_settings(ctx) if reset else svc.update_portfolio_settings(
                    ctx, expected_version=ps["version"], etf_data_ttl_hours=etf_ttl, mutual_fund_data_ttl_hours=mf_ttl,
                    lookthrough_min_coverage_pct=cov, lookthrough_max_depth=int(depth), high_expense_ratio_pct=exp,
                    health_snapshot_enabled=snap, statement_price_max_age_days=stmt_days, default_lot_method=lot_pick, sec_fund_ids_refresh_days=ids_days, nport_requests_per_second=nport_rps,
                    nport_http_timeout_seconds=nport_to, openfigi_enabled=1.0 if figi_on else 0.0,
                    openfigi_batch_size=int(figi_batch), mapping_refresh_days=map_days,
                    openfigi_max_ids_per_refresh=int(figi_max)), "Portfolio settings " + ("reset." if reset else "saved."))

        with t_health:
            ps = sdb.get_portfolio_settings()
            st.caption("The numbers behind GOOD / WATCH / ACTION on the Portfolio Health page. Each person's own limits and "
                       "targets come from their profile; these are the shared rules for comparing against them.")
            spec = sdb.HEALTH_SETTINGS_SPEC
            with st.form("admin_health_thresholds"):
                h1, h2, h3 = st.columns(3)
                mult = h1.number_input("ACTION when outside a band by (× band width)", spec["health_action_band_multiple"][1],
                                       spec["health_action_band_multiple"][2], float(ps["health_action_band_multiple"]), 0.5,
                                       help="A mix is WATCH outside its band and ACTION beyond this many band-widths from the target.")
                frac = h2.number_input("WATCH from (fraction of a limit)", 0.0, 1.0, float(ps["health_watch_limit_fraction"]), 0.05,
                                       help="A concentration or leveraged share at or above this fraction of its limit is WATCH.")
                tol = h3.number_input("Unknown share that blocks GOOD (%)", 0.0, 100.0, float(ps["health_unknown_share_tolerance_pct"]), 1.0,
                                      help="If more than this much of a mix could not be classified, the check cannot be GOOD.")
                e1, e2, e3, e4 = st.columns(4)
                n_w = e1.number_input("Effective holdings: WATCH below", 1.0, 1000.0, float(ps["health_min_effective_n_watch"]), 1.0)
                n_a = e2.number_input("Effective holdings: ACTION below", 1.0, 1000.0, float(ps["health_min_effective_n_action"]), 1.0)
                c_w = e3.number_input("Avg correlation: WATCH above", 0.0, 1.0, float(ps["health_max_avg_correlation_watch"]), 0.05)
                c_a = e4.number_input("Avg correlation: ACTION above", 0.0, 1.0, float(ps["health_max_avg_correlation_action"]), 0.05)
                d1, d2 = st.columns(2)
                unp = d1.number_input("Unpriced value: ACTION above (%)", 0.0, 100.0, float(ps["health_unpriced_action_pct"]), 5.0)
                stale = d2.number_input("Fund data stale after (× refresh interval)", 1.0, 100.0, float(ps["health_stale_fund_data_multiple"]), 0.5)
                excl_unv = st.checkbox("Leave unvested employer money out of the health checks", value=bool(ps["health_exclude_unvested"]),
                                       help="A 401(k) employer match you have not vested in yet is not yours. On: it is left out of every total and shown "
                                            "separately. Only where a statement states the vested amount; nothing is assumed.")
                st.caption(f"Version {ps['version']} · updated {ps['updated_at'][:16].replace('T', ' ')}"
                           + (f" by {ps['updated_by']}" if ps.get("updated_by") else ""))
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset all portfolio settings (incl. reserve)")
            if save or reset:
                _admin_call(lambda: svc.reset_portfolio_settings(ctx) if reset else svc.update_portfolio_settings(
                    ctx, expected_version=ps["version"], health_exclude_unvested=1.0 if excl_unv else 0.0, health_action_band_multiple=mult, health_watch_limit_fraction=frac,
                    health_unknown_share_tolerance_pct=tol, health_min_effective_n_watch=n_w, health_min_effective_n_action=n_a,
                    health_max_avg_correlation_watch=c_w, health_max_avg_correlation_action=c_a, health_unpriced_action_pct=unp,
                    health_stale_fund_data_multiple=stale), "Health thresholds " + ("reset." if reset else "saved."))

        with t_hz:
            from portfolio_agent.tools import engine_settings_db as esdb
            es = esdb.get_engine_settings()
            cur = es["instrument_type_horizons"]
            st.caption("Which forecast horizons (days) each kind of security gets. A type with none is never forecast. "
                       "A horizon only runs if it is also on the daily schedule.")
            with st.form("admin_type_horizons"):
                picked: dict[str, list[int]] = {}
                for itype in sorted(cur):
                    picked[itype] = st.multiselect(itype.replace("_", " ").title(), [5, 21, 63, 250],
                                                   default=[h for h in cur[itype] if h in (5, 21, 63, 250)], key=f"hz_{itype}")
                st.caption(f"Engine settings version {es['version']}")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset to defaults")
            if save or reset:
                _admin_call(lambda: svc.reset_instrument_type_horizons(ctx) if reset else
                            svc.update_instrument_type_horizons(ctx, picked, expected_version=es["version"]),
                            "Horizons " + ("reset." if reset else "saved."))

        with t_edges:
            from portfolio_agent.tools import engine_settings_db as esdb
            es = esdb.get_engine_settings()
            cur = es["horizon_bucket_edges"]
            st.caption("Where FLAT, moderate and strong begin for each forecast horizon (percent move over the whole horizon). "
                       "These ranges are shown to the model in its prompt and used to score its calls. A change applies to NEW "
                       "predictions only: predictions already made keep, and are scored with, the edges they were made under.")
            with st.form("admin_bucket_edges"):
                picked_edges: dict[int, dict] = {}
                for h in (5, 21, 63, 250):
                    e = cur[h]
                    c1, c2, c3 = st.columns(3)
                    f = c1.number_input(f"{h}d  FLAT within ±%", 0.01, 100.0, float(e.flat * 100), 0.25, key=f"be_f_{h}")
                    g = c2.number_input(f"{h}d  wrong-significant beyond %", 0.01, 100.0, float(e.significant * 100), 0.25, key=f"be_g_{h}")
                    s_ = c3.number_input(f"{h}d  strong beyond ±%", 0.01, 100.0, float(e.strong * 100), 0.25, key=f"be_s_{h}")
                    picked_edges[h] = {"flat": round(f / 100, 6), "significant": round(g / 100, 6), "strong": round(s_ / 100, 6)}
                st.caption(f"Bucket edges version {es['bucket_edges_version']} (engine settings version {es['version']}). "
                           "Need FLAT < wrong-significant < strong.")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset to defaults")
            if save or reset:
                _admin_call(lambda: svc.reset_horizon_bucket_edges(ctx) if reset else
                            svc.update_horizon_bucket_edges(ctx, picked_edges, expected_version=es["version"]),
                            "Return buckets " + ("reset." if reset else "saved."))

        with t_cad:
            from portfolio_agent.tools import engine_settings_db as esdb
            es = esdb.get_engine_settings()
            cur = es["horizon_cadence"]
            st.caption("How often the scheduled morning batch generates each forecast horizon. Event-driven runs (material news, "
                       "intraday) are separate, and a horizon is only generated for the instrument types that have it enabled. "
                       "Takes effect on the next batch run.")
            with st.form("admin_cadence"):
                picked_c: dict[int, str] = {}
                for h in sorted(cur):
                    picked_c[h] = st.selectbox(f"{h}d horizon", list(esdb.CADENCE_RULES), index=list(esdb.CADENCE_RULES).index(cur[h]),
                                               format_func=lambda r: esdb.CADENCE_LABELS[r], key=f"cad_{h}")
                st.caption(f"Engine settings version {es['version']}")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset to defaults")
            if save or reset:
                _admin_call(lambda: svc.reset_horizon_cadence(ctx) if reset else
                            svc.update_horizon_cadence(ctx, picked_c, expected_version=es["version"]),
                            "Schedule cadence " + ("reset." if reset else "saved."))

        with t_plan:
            from portfolio_agent.tools import engine_settings_db as esdb
            es = esdb.get_engine_settings()
            tps = esdb.get_trade_plan_settings(es)
            hzs = (5, 21, 63)
            st.caption("The rules behind every trade plan: by default the stop sits an ATR multiple below the entry, the target is a "
                       "multiple of that risk above it, and the time stop is the forecast horizon. The model sets none of these numbers. "
                       "Prices round to the cent (stop down, target up). A change applies to NEW plans; plans already written are never "
                       "rewritten. Owners can set their own stop and target on a plan; those stay private to them.")
            with st.form("admin_trade_plan"):
                cols = st.columns(len(hzs))
                stop_m, tgt_m, max_stop = {}, {}, {}
                for c, h in zip(cols, hzs):
                    stop_m[h] = c.number_input(f"{h}d stop (× ATR14)", 0.1, 20.0, float(tps["plan_stop_atr_mult"][h]), 0.25, key=f"tp_stop_{h}")
                    tgt_m[h] = c.number_input(f"{h}d target (× risk)", 0.1, 20.0, float(tps["plan_target_r_multiple"][h]), 0.25, key=f"tp_tgt_{h}")
                    max_stop[h] = c.number_input(f"{h}d widest stop %", 0.5, 100.0, float(tps["plan_max_stop_pct"][h] * 100), 0.5, key=f"tp_max_{h}",
                                                 help="If the ATR stop is wider than this share of the entry price, the stock is 'too volatile' and gets no plan.")
                tight_f, lookback = {}, {}
                for c, h in zip(st.columns(len(hzs)), hzs):
                    tight_f[h] = c.number_input(f"{h}d too-tight floor (× a day's ATR)", 0.0, 3.0, float(tps["plan_min_stop_atr_frac"][h]), 0.05, key=f"tp_tf_{h}",
                                                help="A stop closer to the entry than this share of one day's typical move is refused as 'too tight'.")
                    lookback[h] = int(c.number_input(f"{h}d range lookback (days)", 2, 60, int(tps["plan_range_lookback_days"][h]), 1, key=f"tp_lb_{h}",
                                                     help="Completed daily bars used by the range-low / range-midpoint stop rules."))
                f1, f2 = st.columns(2)
                min_stop_pct = f1.number_input("Too-tight floor (% of entry)", 0.01, 1.0, float(tps["plan_min_stop_pct"] * 100), 0.01, key="tp_msp",
                                               help="Spread / tick-noise floor: a stop closer than this share of the entry price is 'too tight'.")
                rules = ("atr", "range_low", "range_mid")
                def_stop = f2.selectbox("Default stop rule for shared plans", rules, index=rules.index(tps["plan_default_stop_rule"]), key="tp_dsr")
                min_rr = st.number_input("Minimum reward : risk", 0.1, 20.0, float(tps["plan_min_reward_risk"]), 0.1, key="tp_min_rr",
                                         help="A plan whose target is closer than this multiple of its risk is dropped.")
                st.markdown("**Most you may lose if the stop hits, as % of total portfolio value**")
                lc = st.columns(3)
                loss = {p: lc[i].number_input(p.title(), 0.05, 10.0, float(tps["plan_max_loss_pct_by_risk_profile"][p] * 100), 0.05, key=f"tp_loss_{p}")
                        for i, p in enumerate(("conservative", "moderate", "aggressive"))}
                st.caption(f"Engine settings version {es['version']}")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("Save", type="primary")
                reset = b2.form_submit_button("Reset to defaults")
            if save or reset:
                _admin_call(lambda: svc.reset_trade_plan_settings(ctx) if reset else svc.update_trade_plan_settings(
                    ctx, {"plan_stop_atr_mult": stop_m, "plan_target_r_multiple": tgt_m, "plan_min_reward_risk": min_rr,
                          "plan_max_stop_pct": {h: round(v / 100, 6) for h, v in max_stop.items()},
                          "plan_min_stop_atr_frac": tight_f, "plan_range_lookback_days": lookback,
                          "plan_min_stop_pct": round(min_stop_pct / 100, 6), "plan_default_stop_rule": def_stop,
                          "plan_max_loss_pct_by_risk_profile": {p: round(v / 100, 6) for p, v in loss.items()}},
                    expected_version=es["version"]), "Trade plan rules " + ("reset." if reset else "saved."))

            st.markdown("**History replay (simulation)**")
            sm = esdb.get_sim_settings(es)
            st.caption("Each plan is replayed against the stock's own past daily bars: thousands of resampled futures, plus the same rule "
                       "applied on every past day. It is not a forecast. 'Sim disagrees' flags a confident call (conviction at or above "
                       "the first number) whose target is reached first less often than the second. Shadow only flags; cap also "
                       "lowers conviction and composite score to 5.")
            with st.form("admin_sim_settings"):
                a1, a2, a3 = st.columns(3)
                paths = a1.number_input("Simulated paths", 100, 100000, int(sm["sim_paths"]), 1000, key="sim_paths")
                look = a2.number_input("History pool (trading days, min 250)", 250, 2500, int(sm["sim_lookback_days"]), 50, key="sim_look")
                blk = a3.number_input("Block length (days)", 1, 30, int(sm["sim_block_len"]), 1, key="sim_blk",
                                      help="Consecutive days drawn together, which keeps volatile and calm spells together.")
                b1_, b2_, b3_ = st.columns(3)
                fmc = b1_.number_input("Flag at conviction ≥", 0.0, 10.0, float(sm["sim_flag_min_conviction"]), 0.5, key="sim_fmc")
                fpt = b2_.number_input("…and P(target first) below %", 1.0, 100.0, float(sm["sim_flag_max_p_target"] * 100), 1.0, key="sim_fpt")
                mode = b3_.selectbox("Guardrail mode", list(esdb.SIM_GUARDRAIL_MODES),
                                     index=list(esdb.SIM_GUARDRAIL_MODES).index(sm["sim_guardrail_mode"]), key="sim_mode")
                c1_, c2_ = st.columns(2)
                save_s = c1_.form_submit_button("Save", type="primary")
                reset_s = c2_.form_submit_button("Reset to defaults")
            if save_s or reset_s:
                _admin_call(lambda: svc.reset_sim_settings(ctx) if reset_s else svc.update_sim_settings(
                    ctx, {"sim_paths": int(paths), "sim_lookback_days": int(look), "sim_block_len": int(blk),
                          "sim_flag_min_conviction": fmc, "sim_flag_max_p_target": round(fpt / 100, 6), "sim_guardrail_mode": mode},
                    expected_version=es["version"]), "Simulation settings " + ("reset." if reset_s else "saved."))

        with t_chat:
            from portfolio_agent.tools import engine_settings_db as esdb
            es_chat = esdb.get_engine_settings()
            cur_tier = esdb.get_chat_synthesis_tier(es_chat)
            st.caption("Chat picks its tools with the free fast models. When a turn used your own portfolio data or one of the engines, one "
                       "final answer call on the stronger 'analyst' models writes the reply from those results (no tools, and it is skipped "
                       "if those models are out of credit). 'flash' turns that extra call off. Predict mode is separate and unaffected.")
            with st.form("admin_chat_tier"):
                tier_pick = st.radio("Who writes answers that used your data or an engine", list(esdb.CHAT_SYNTHESIS_TIERS),
                                     index=list(esdb.CHAT_SYNTHESIS_TIERS).index(cur_tier), horizontal=True, key="chat_tier_pick")
                st.caption(f"Engine settings version {es_chat['version']}")
                c1, c2 = st.columns(2)
                save_t = c1.form_submit_button("Save", type="primary")
                reset_t = c2.form_submit_button("Reset to default")
            if save_t or reset_t:
                _admin_call(lambda: svc.reset_chat_synthesis_tier(ctx) if reset_t else
                            svc.update_chat_synthesis_tier(ctx, tier_pick, expected_version=es_chat["version"]),
                            "Chat setting " + ("reset." if reset_t else "saved."))

        with t_src:
            from portfolio_agent.tools import fund_data_db as fdb
            fdb._ensure_once()
            ps = sdb.get_portfolio_settings()
            known = list(sdb.KNOWN_FUND_PROVIDERS)
            cur_order = sdb.parse_fund_provider_order(ps.get("fund_provider_order_json"))
            st.caption("Where fund holdings come from, in the order they are asked. A source is asked only if it could still add something "
                       "missing, and data older than its limit is passed over for the next source. Per-piece rules are in the README.")
            with st.form("admin_fund_sources"):
                labels = {"issuer_csv": "Issuer holdings file (iShares / SPDR)", "nport": "SEC N-PORT filing", "yfinance": "yfinance (top 10)"}
                cols = st.columns(len(known))
                order_pick = []
                for i, c in enumerate(cols):
                    default = cur_order[i] if i < len(cur_order) else "(none)"
                    order_pick.append(c.selectbox(f"Ask #{i + 1}", known + ["(none)"], index=(known + ["(none)"]).index(default),
                                                  format_func=lambda k: labels.get(k, k), key=f"src_order_{i}"))
                a1, a2, a3, a4 = st.columns(4)
                age_i = a1.number_input("Issuer file max age (days)", 1.0, 3650.0, float(ps["issuer_csv_max_age_days"]), 1.0)
                age_n = a2.number_input("N-PORT max age (days)", 1.0, 3650.0, float(ps["nport_max_age_days"]), 1.0)
                age_y = a3.number_input("yfinance max age (days)", 1.0, 3650.0, float(ps["yfinance_max_age_days"]), 1.0)
                comp = a4.number_input("Holdings count as complete at (%)", 0.0, 100.0, float(ps["fund_holdings_complete_pct"]), 5.0,
                                       help="Fresh holdings explaining at least this much of the fund stop the chain asking for holdings elsewhere.")
                save = st.form_submit_button("Save", type="primary")
            if save:
                chosen = [o for o in order_pick if o != "(none)"]
                _admin_call(lambda: svc.update_portfolio_settings(
                    ctx, expected_version=ps["version"], fund_provider_order=chosen, issuer_csv_max_age_days=age_i,
                    nport_max_age_days=age_n, yfinance_max_age_days=age_y, fund_holdings_complete_pct=comp), "Fund sources saved.")

            st.markdown("**Issuer holdings files** — seeded disabled; the URL must be https on the issuer's own site. Check a URL in a browser before enabling it.")
            for src in fdb.list_issuer_sources():
                with st.form(f"issuer_src_{src['ticker']}"):
                    u1, u2, u3 = st.columns([1, 5, 1])
                    u1.markdown(f"**{src['ticker']}**<br><small>{src['issuer']}</small>", unsafe_allow_html=True)
                    url = u2.text_input("URL", value=src["url"], key=f"is_url_{src['ticker']}", label_visibility="collapsed")
                    on = u3.checkbox("Enabled", value=bool(src["enabled"]), key=f"is_on_{src['ticker']}")
                    if src.get("notes"):
                        st.caption(src["notes"])
                    if st.form_submit_button("Save source"):
                        _admin_call(lambda: svc.upsert_fund_issuer_source(ctx, src["ticker"], src["issuer"], url, on, notes=src.get("notes"),
                                                                          expected_version=src["version"]), f"{src['ticker']} source saved.")

            st.markdown("**Stored fund data**")
            rows = fdb.list_fund_staleness()
            if rows:
                today = date.today()
                lim = {"issuer_csv": ps["issuer_csv_max_age_days"], "nport": ps["nport_max_age_days"], "yfinance": ps["yfinance_max_age_days"]}
                table = []
                for r in rows:
                    try:
                        age = (today - date.fromisoformat((r["as_of"] or "")[:10])).days
                    except ValueError:
                        age = None
                    src_h = r["source_detail"].get("holdings") or r["source"]
                    table.append({"Fund": r["ticker"], "Holdings from": src_h, "As of": r["as_of"], "Age (days)": age,
                                  "Limit (days)": lim.get(src_h), "Stale": bool(age is not None and lim.get(src_h) and age > lim[src_h]),
                                  "Explained %": round(100 * (r["holdings_coverage"] or 0), 1),
                                  "Mapped %": None if r["mapped_coverage"] is None else round(100 * r["mapped_coverage"], 1),
                                  "Fetched": (r["fetched_at"] or "")[:16].replace("T", " ")})
                st.dataframe(table, hide_index=True, use_container_width=True)
            else:
                st.caption("No fund data stored yet.")
            if st.button("Refresh all fund data now", help="Re-fetches every held fund through the chain, ignoring the freshness window."):
                try:
                    out = svc.refresh_fund_data_now(ctx)
                    _flash(f"Refreshed {out['funds']} funds: {out['counts']}")
                except (ValueError, RuntimeError, svc.NotAdmin) as exc:
                    st.error(str(exc), icon=material("error"))


def _admin_call(fn, ok_message: str) -> None:
    try:
        fn()
    except (ValueError, RuntimeError, svc.NotAdmin, sdb.SettingsVersionConflict) as exc:
        st.error(str(exc), icon=material("error"))
    else:
        _flash(ok_message)
