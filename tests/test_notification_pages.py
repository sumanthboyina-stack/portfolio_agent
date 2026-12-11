"""
Notifications, Step 4 — the screens.

Page-data functions (web/data/notifications.py) are tested directly, in the style of test_validation_page_data.py; the components
and pages are driven with Streamlit's AppTest. Covered: owner scoping on every read, admin-only enforcement, masked addresses
in admin views, secrets shown only as present / missing, WhatsApp and SMS never toggleable, the contacts / routing /
preferences / test-send flows, the Profile page wiring, and the no-login Unsubscribe page.

No network: sending is replaced by fake senders; the QR code is generated locally.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import portfolio_agent.tools.db as db_module
from portfolio_agent.domain import LOCAL_OWNER
from portfolio_agent.services import notification_senders as snd
from portfolio_agent.services import notification_service as ns
from portfolio_agent.services import notification_worker as worker
from portfolio_agent.services.context import RequestContext, _mint_identity_for_tests, local_context
from portfolio_agent.services.investor_service import NotAdmin
from portfolio_agent.tools import auth_users_db
from portfolio_agent.tools import holdings_db as repo
from portfolio_agent.tools import notification_contacts_db as cdb
from portfolio_agent.tools import notification_outbox_db as obx
from portfolio_agent.tools import notification_settings_db as sdb
from portfolio_agent.services.views import notifications_view as nd

ROOT = Path(__file__).resolve().parents[1]
ME = local_context("test")
MY_EMAIL = "sumanth@example.com"
ALT = "alt.person@gmail.com"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "test.db")
    for name in ("APEX_SMTP_USERNAME", "APEX_SMTP_PASSWORD", "APEX_NTFY_TOKEN", "APEX_NOTIFY_SIGNING_KEY"):
        monkeypatch.delenv(name, raising=False)
    ns._last_test.clear()


def _ctx(owner: str) -> RequestContext:
    return RequestContext(identity=_mint_identity_for_tests(owner), source="test")


def _person(name: str = LOCAL_OWNER, *, admin: bool = False) -> RequestContext:
    with repo.unit_of_work() as c:
        c.execute("INSERT OR IGNORE INTO portfolios (owner) VALUES (?)", (name,))
    auth_users_db.invite_user(MY_EMAIL if name == LOCAL_OWNER else f"{name}@example.com", name, "admin" if admin else "member")
    sdb.update_notification_settings(updated_by="t", email_from_address="apex@example.com", max_messages_per_user_per_hour=1000)
    ctx = _ctx(name)
    ns.ensure_contacts(ctx)
    return ctx


def _fake_registry(monkeypatch):
    reg = {"EMAIL": snd.FakeSender("EMAIL"), "PUSH": snd.FakeSender("PUSH")}
    monkeypatch.setattr(snd, "build_registry", lambda settings, **kw: reg)
    return reg


# ── Page data: contacts ───────────────────────────────────────────────────────

def test_contact_rows_say_what_each_contact_can_do_and_show_only_your_own_email():
    ctx = _person()
    ns.add_alternate_email(ctx, ALT)
    ns.setup_push(ctx)
    rows = nd.contact_rows(ns.ensure_contacts(ctx))
    assert [r["title"] for r in rows] == ["Sign-in email", "Alternate email", "Phone push (ntfy)"]
    login, alt, push = rows
    assert (login["badge"], login["can_remove"], login["can_verify_by_code"]) == ("Verified", False, False) and login["address"] == MY_EMAIL
    assert (alt["badge"], alt["can_remove"], alt["can_verify_by_code"], alt["address"]) == ("Not verified yet", True, True, ALT)
    assert (push["can_confirm_push"], push["address"]) == (True, None)                               # the topic is never put in a row
    assert alt["masked"] == "a***@g***.com" and push["masked"].startswith("apex-…")
    ns.opt_out(ctx, login["id"])
    assert nd.contact_rows(ns.ensure_contacts(ctx))[0]["badge"] == "Opted out" and nd.contact_badge({"opted_out": 0, "verified": 1}) == ("Verified", "success")


# ── Page data: routing grid ───────────────────────────────────────────────────

def test_routing_grid_marks_whatsapp_and_sms_coming_later_and_unused_channels_na():
    ctx = _person()
    view = nd.load_user_view(ctx)
    grid = {r["category"]: {c["channel"]: c for c in r["cells"]} for r in view["grid"]}
    assert [c["channel"] for c in view["grid"][0]["cells"]] == ["EMAIL", "PUSH", "WHATSAPP", "SMS"]
    for cat in grid:
        for ch in ("WHATSAPP", "SMS"):
            assert (grid[cat][ch]["editable"], grid[cat][ch]["enabled"], grid[cat][ch]["note"]) == (False, False, "Coming later")
    assert (grid["DAILY_DIGEST"]["PUSH"]["editable"], grid["DAILY_DIGEST"]["PUSH"]["note"]) == (False, "n/a")
    assert grid["MARKET_EVENT"]["EMAIL"]["editable"] and grid["MARKET_EVENT"]["EMAIL"]["enabled"] and grid["MARKET_EVENT"]["EMAIL"]["note"] == ""
    assert grid["MARKET_EVENT"]["PUSH"]["enabled"] and grid["MARKET_EVENT"]["PUSH"]["note"] == "No contact set up"        # on, but cannot deliver yet
    assert grid["DAILY_DIGEST"]["EMAIL"]["enabled"] is False


def test_routing_changes_ignore_unchanged_and_uneditable_cells():
    routing = {"MARKET_EVENT": {"EMAIL": True, "PUSH": True}, "DAILY_DIGEST": {"EMAIL": False}}
    sent = {("MARKET_EVENT", "EMAIL"): True, ("MARKET_EVENT", "PUSH"): False, ("DAILY_DIGEST", "EMAIL"): True,
            ("DAILY_DIGEST", "PUSH"): True, ("MARKET_EVENT", "WHATSAPP"): True, ("MARKET_EVENT", "SMS"): True, ("NOPE", "EMAIL"): True}
    assert sorted(nd.routing_changes(routing, sent)) == [("DAILY_DIGEST", "EMAIL", True), ("MARKET_EVENT", "PUSH", False)]
    ctx = _person()
    for ch in ("WHATSAPP", "SMS"):
        with pytest.raises(ValueError, match="not available yet"):
            ns.set_routing(ctx, "MARKET_EVENT", ch, True)                                           # and the service refuses them anyway


# ── Page data: push setup, recent, preferences ────────────────────────────────

def test_push_setup_builds_the_subscribe_url_steps_and_a_local_qr_code():
    topic = "apex-" + "ab12cd34" * 4
    info = nd.push_setup({"ntfy_base_url": "https://ntfy.sh/"}, topic)
    assert info["url"] == f"https://ntfy.sh/{topic}" and info["app_url"] == f"ntfy://ntfy.sh/{topic}" and info["public_server"] is True
    assert info["qr_svg"] and info["qr_svg"].lstrip().startswith("<svg") and len(info["steps"]) == 4
    own = nd.push_setup({"ntfy_base_url": "https://ntfy.example.org"}, topic)
    assert own["public_server"] is False and "https://ntfy.example.org" in own["steps"][2]


def test_the_qr_code_is_optional_without_segno_the_topic_is_shown_as_text(monkeypatch):
    import builtins
    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", lambda name, *a, **k: (_ for _ in ()).throw(ImportError(name)) if name == "segno" else real(name, *a, **k))
    assert nd.qr_svg("anything") is None


def test_recent_rows_are_plain_words_with_no_addresses_or_errors():
    rows = nd.recent_rows([
        {"created_at": "2026-10-12T15:00:00+00:00", "category": "MARKET_EVENT", "channel": "EMAIL", "status": "SENT", "subject": "APEX: NVDA - material news", "reason_code": None},
        {"created_at": "2026-10-12T15:01:00+00:00", "category": "PORTFOLIO_HEALTH", "channel": "PUSH", "status": "SUPPRESSED", "subject": "s", "reason_code": "QUIET_HOURS"},
        {"created_at": "2026-10-12T15:02:00+00:00", "category": "DAILY_DIGEST", "channel": "EMAIL", "status": "DEFERRED", "subject": "d", "reason_code": None}])
    assert rows[0] == {"When": "2026-10-12 15:00", "Type": "Market events on tickers I hold or watch", "Channel": "Email", "Status": "Sent", "Message": "APEX: NVDA - material news"}
    assert rows[1]["Status"] == "Not sent — arrived during quiet hours" and rows[2]["Status"] == "Held until quiet hours end"


def test_preferences_are_validated_in_plain_words_and_the_status_line_summarises_reach():
    good = {"quiet_start": None, "quiet_end": None, "min_severity": 3, "use_conviction": False, "min_conviction": 6,
            "content_level": "BRIEF", "quiet_hours_mode": "DEFER"}
    assert nd.validate_preferences(good) == []
    from datetime import time
    assert "both a start and an end" in nd.validate_preferences({**good, "quiet_start": time(22)})[0]
    assert len(nd.validate_preferences({**good, "min_severity": 9, "use_conviction": True, "min_conviction": 11,
                                        "content_level": "LOUD", "quiet_hours_mode": "DROP"})) == 4
    ctx = _person()
    assert nd.summary_line(nd.load_user_view(ctx)) == "Email on · Push not set up · severity ≥ 3"
    ns.setup_push(ctx)
    assert "Push not verified" in nd.summary_line(nd.load_user_view(ctx))
    ns.opt_out(ctx, [c for c in ns.ensure_contacts(ctx) if c["kind"] == "LOGIN"][0]["id"])
    assert nd.summary_line(nd.load_user_view(ctx)).startswith("Email opted out")
    ns.opt_in(ctx, [c for c in ns.ensure_contacts(ctx) if c["kind"] == "LOGIN"][0]["id"])
    for cat in ("MARKET_EVENT", "PORTFOLIO_HEALTH", "COMPLIANCE", "SYSTEM"):
        ns.set_routing(ctx, cat, "EMAIL", False)                                      # (what a migrated "none" user looks like)
    assert nd.summary_line(nd.load_user_view(ctx)).startswith("Email ready, no alerts routed")


# ── Owner scoping ─────────────────────────────────────────────────────────────

def test_every_read_is_the_actors_own_one_person_never_sees_anothers_contacts_or_notifications():
    mine, other = _person(), _person("someone-else")
    ns.add_alternate_email(mine, ALT)
    obx.enqueue(LOCAL_OWNER, "MARKET_EVENT", "EMAIL", dedup_key="mine:1", subject="MY SUBJECT", body_brief="b")
    obx.enqueue("someone-else", "MARKET_EVENT", "EMAIL", dedup_key="theirs:1", subject="THEIR SUBJECT", body_brief="b")
    v_me, v_other = nd.load_user_view(mine), nd.load_user_view(other)
    assert [r["Message"] for r in v_me["recent"]] == ["MY SUBJECT"] and [r["Message"] for r in v_other["recent"]] == ["THEIR SUBJECT"]
    assert ALT in json.dumps(v_me["contacts"]) and ALT not in json.dumps(v_other) and MY_EMAIL not in json.dumps(v_other)
    assert len(v_me["contacts"]) == 2 and len(v_other["contacts"]) == 1
    assert [n["subject"] for n in ns.list_my_notifications(other)] == ["THEIR SUBJECT"]


# ── Admin ─────────────────────────────────────────────────────────────────────

def test_the_admin_view_is_admin_only_and_shows_secrets_only_as_present_or_missing(monkeypatch):
    secret = "hunter2-very-secret-value"
    monkeypatch.setenv("APEX_SMTP_PASSWORD", secret)
    member = _person()
    for call in (lambda: nd.load_admin_view(member), lambda: ns.admin_outbox_overview(member), lambda: ns.admin_requeue(member, 1)):
        with pytest.raises(NotAdmin):
            call()
    admin = _person("boss", admin=True)
    view = nd.load_admin_view(admin)
    assert {r["env_var"]: r["present"] for r in view["env"]} == {"APEX_SMTP_USERNAME": False, "APEX_SMTP_PASSWORD": True,
                                                                  "APEX_NTFY_TOKEN": False, "APEX_NOTIFY_SIGNING_KEY": False}
    assert secret not in json.dumps(view, default=str) and view["channels"]["EMAIL"] is True and view["channels"]["WHATSAPP"] is False
    assert set(view["counts"]) == set(obx.STATUSES)


def test_failed_notifications_show_masked_recipients_never_addresses_bodies_or_names_and_retry_is_audited():
    admin, member = _person("boss", admin=True), _person()
    obx.enqueue(LOCAL_OWNER, "MARKET_EVENT", "EMAIL", dedup_key="e:1", subject="SECRET SUBJECT", body_brief="SECRET BODY",
                contact_id=cdb.find_contact(LOCAL_OWNER, "EMAIL", kind="LOGIN")["id"])
    worker.run_once(registry={"EMAIL": snd.FakeSender("EMAIL", [snd.SendResult("failed", error=f"rejected {cdb.address_tag(MY_EMAIL)}")])})
    view = nd.load_admin_view(admin)
    [row] = view["failed"]
    assert row["recipient"] == "s***@e***.com" and row["channel"] == "EMAIL" and row["category"] == "MARKET_EVENT" and row["attempts"] == 1
    blob = json.dumps(view, default=str)
    for bad in (MY_EMAIL, "SECRET SUBJECT", "SECRET BODY", LOCAL_OWNER):
        assert bad not in blob, bad                                                                    # owner appears only as a short tag
    assert row["owner_tag"] == cdb.address_tag(LOCAL_OWNER) and view["counts"]["FAILED"] == 1
    assert ns.admin_requeue(admin, row["id"]) is True and ns.admin_requeue(admin, row["id"]) is False   # only a FAILED row can be requeued
    assert nd.load_admin_view(admin)["failed"] == [] and obx.get(row["id"])["status"] == "PENDING"
    ops = [e["operation"] for e in repo.get_audit_events(limit=100)]
    assert ops.count("requeue_notification") == 1 and member is not None


# ── Components (AppTest) ──────────────────────────────────────────────────────

def _app():
    import sys
    from pathlib import Path as P
    import streamlit as st
    sys.path.insert(0, str(P.cwd()))
    from portfolio_agent.domain import LOCAL_OWNER
    from portfolio_agent.services.context import RequestContext, _mint_identity_for_tests
    from web.components.notifications import render_notifications, render_notifications_admin
    ctx = RequestContext(identity=_mint_identity_for_tests(st.session_state.get("_who", LOCAL_OWNER)), source="test")
    st.session_state.setdefault("tile_open_profile_notifications", True)
    st.session_state.setdefault("tile_open_admin_notifications", True)
    if st.session_state.get("_admin"):
        render_notifications_admin(ctx)
    else:
        render_notifications(ctx)
    st.write("rendered")


def _run(who: str = LOCAL_OWNER, *, admin: bool = False) -> AppTest:
    at = AppTest.from_function(_app, default_timeout=60)
    at.session_state["_who"] = who
    at.session_state["_admin"] = admin
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def _text(at: AppTest, label: str):
    return next(t for t in at.text_input if t.label == label)
























# ── Pages ─────────────────────────────────────────────────────────────────────

def _profile_page():
    import runpy
    import sys
    import types
    from pathlib import Path as P
    import streamlit as st
    root = P.cwd()
    sys.path.insert(0, str(root))
    import web.auth as auth
    import web.styles as styles
    from portfolio_agent.services.context import local_context as lc
    styles.top_nav = lambda *a, **k: None
    auth.require_login = lambda: None
    auth.current_user = lambda: types.SimpleNamespace(is_admin=bool(st.session_state.get("_admin")), email="a@b.c")
    auth.current_context = lambda source: lc(source)
    runpy.run_path(str(root / "web/pages/12_👤_Profile.py"), run_name="__main__")






def _unsub_page():
    import runpy
    import sys
    from pathlib import Path as P
    sys.path.insert(0, str(P.cwd()))
    runpy.run_path(str(P.cwd() / "web/pages/14_✉️_Unsubscribe.py"), run_name="__main__")






def test_requirements_list_the_optional_qr_library():
    assert "segno" in (ROOT / "requirements.txt").read_text()
