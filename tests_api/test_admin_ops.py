"""Schedule overview / runs, DB date span and the Validation QA tabs: admin-only, read-only, closed filter sets, owner from the session."""
from __future__ import annotations

import json

import pytest

from tests_api.conftest import _client
from tests_api.seed import init_shared_schema, login_as

ADMIN = "/api/v1/admin"


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    init_shared_schema()
    from portfolio_agent.services.views import admin_ops_view as v
    monkeypatch.setattr(v, "CHECKPOINT_PATH", tmp_path / "cp.json")
    adm, mem = _client(app), _client(app)
    login_as(app, adm, "owner-admin", role="admin")
    login_as(app, mem, "owner-bob")
    return adm, mem, tmp_path


def _seed_run():
    from portfolio_agent.tools.db import db_conn
    with db_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS pipeline_phase_progress (run_id TEXT, phase TEXT, status TEXT, total INTEGER DEFAULT 0,
                     completed INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, current_ticker TEXT, note TEXT)""")
        c.execute("INSERT INTO pipeline_runs (run_id, job_type, started_at, finished_at, status, total_tickers) VALUES "
                  "('20261201_063000_morning','morning','2026-12-01T06:30:00','2026-12-01T06:41:10','completed',12)")
        c.execute("INSERT INTO pipeline_phase_progress (run_id, phase, status, total, completed, failed, current_ticker, note) VALUES "
                  "('20261201_063000_morning','news','done',12,11,1,'','')")
        c.commit()


def test_all_new_routes_are_admin_only(env):
    adm, mem, _ = env
    paths = ["/schedule/overview", "/schedule/runs", "/database/dates", "/validation-qa/meta", "/validation-qa/trends",
             "/validation-qa/calibration", "/validation-qa/postmortems", "/validation-qa/versions", "/validation-qa/roles",
             "/validation-qa/instrument-types"]
    for p in paths:
        assert mem.get(ADMIN + p).status_code == 403, p
        assert adm.get(ADMIN + p).status_code == 200, (p, adm.get(ADMIN + p).text)


def test_schedule_runs_overview_and_checkpoint(env):
    adm, _, tmp = env
    assert adm.get(ADMIN + "/schedule/runs").json() == []
    _seed_run()
    runs = adm.get(ADMIN + "/schedule/runs").json()
    assert runs[0]["run_id"] == "20261201_063000_morning" and runs[0]["phases"][0] == {
        "phase": "news", "status": "done", "total": 12, "completed": 11, "failed": 1, "ticker": "", "note": ""}
    ov = adm.get(ADMIN + "/schedule/overview").json()
    assert ov["checkpoint"] is None and ov["last_runs"][0]["job_type"] == "morning" and ov["last_runs"][0]["status"] == "completed"
    (tmp / "cp.json").write_text(json.dumps({"saved_at": "x", "run_date": "2026-12-01", "news": {"pending": ["AAPL", "MSFT"], "error": "boom"}}))
    cp = adm.get(ADMIN + "/schedule/overview").json()["checkpoint"]
    assert cp["phases"] == [{"phase": "news", "pending": ["AAPL", "MSFT"], "pending_count": 2, "error": "boom"}]
    assert adm.get(ADMIN + "/schedule/runs?limit=0").status_code == 422
    assert adm.get(ADMIN + "/schedule/runs?limit=101").status_code == 422


def test_database_dates(env):
    adm, _, _ = env
    r = adm.get(ADMIN + "/database/dates").json()
    assert r["exists"] is True and r["count"] >= 0 and len(r["earliest"]) == 10


def test_qa_filters_are_closed_sets(env):
    adm, _, _ = env
    for bad in ("/validation-qa/trends?segment=Hax", "/validation-qa/trends?roles=challenger", "/validation-qa/calibration?tier=x",
                "/validation-qa/versions?lookback_days=0", "/validation-qa/versions?lookback_days=99999", "/validation-qa/roles?segment=My%20Tickers"):
        assert adm.get(ADMIN + bad).status_code == 422, bad
    # an owner id in the query is not a parameter: unknown params are ignored, never used
    assert adm.get(ADMIN + "/validation-qa/trends?owner=owner-bob").status_code == 200


def test_qa_empty_shapes(env):
    adm, _, _ = env
    assert adm.get(ADMIN + "/validation-qa/meta").json()["model_tiers"][0] == "All models"
    assert adm.get(ADMIN + "/validation-qa/trends").json() == {"points": [], "rolling": [], "volume": []}
    cal = adm.get(ADMIN + "/validation-qa/calibration").json()
    assert cal["n"] == 0 and cal["reliability"] == [] and cal["brier"] is None
    assert adm.get(ADMIN + "/validation-qa/postmortems").json() == {"active_patterns": [], "reports": []}
    assert adm.get(ADMIN + "/validation-qa/versions").json() == []
    assert adm.get(ADMIN + "/validation-qa/roles").json() == {"by_role": [], "head_to_head": []}
    assert adm.get(ADMIN + "/validation-qa/instrument-types").json() == {"by_type": [], "baselines": []}


def test_qa_with_evaluated_rows(env):
    from portfolio_agent.tools.db import db_conn
    adm, _, _ = env
    with db_conn() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(predictions)")}
        need = {"ticker", "as_of_date", "horizon_days", "evaluation_status", "actual_direction", "predicted_direction", "outcome", "brier_score",
                "log_loss", "actual_return", "p_strong_down", "p_moderate_down", "p_flat", "p_moderate_up", "p_strong_up", "model_name"}
        assert need <= cols
        for i in range(3):
            c.execute("INSERT INTO predictions (ticker, as_of_date, horizon_days, evaluation_status, actual_direction, predicted_direction, outcome, "
                      "brier_score, log_loss, actual_return, p_strong_down, p_moderate_down, p_flat, p_moderate_up, p_strong_up, model_name, "
                      "owner_scope, prediction_role, created_at, prediction, recommendation) VALUES (?, date('now', ?), 5, 'evaluated', 'UP', 'UP', 'strong_correct', 0.2, 0.5, 0.03, "
                      "5, 10, 20, 40, 25, 'Claude-Sonnet', 'shared', 'champion', datetime('now'), 'BULLISH', 'BUY')", (f"T{i}", f"-{i + 1} days"))
        c.commit()
    t = adm.get(ADMIN + "/validation-qa/trends")
    assert t.status_code == 200
    body = t.json()
    assert len(body["points"]) == 3 and body["points"][0]["horizon_days"] == 5 and body["volume"]
    cal = adm.get(ADMIN + "/validation-qa/calibration").json()
    assert cal["n"] == 3 and cal["brier_values"] and cal["reliability"]
    assert adm.get(ADMIN + "/validation-qa/versions").json()[0]["n"] == 3
    assert adm.get(ADMIN + "/validation-qa/calibration?tier=Lower%20reasoning").json()["n"] == 0   # Claude is a higher-reasoning model


# ── chat ticker context (own data only, no write) ────────────────────────────
def test_chat_ticker_context_is_owner_scoped_and_read_only(app):
    from portfolio_agent.tools.db import db_conn
    init_shared_schema()
    seed = __import__("tests_api.seed", fromlist=["seed_position"])
    seed.seed_position("owner-alice", "NVDA", 10, number="A11111111")
    a, b, anon = _client(app), _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    ra = a.get("/api/v1/chat/ticker-context/nvda")
    rb = b.get("/api/v1/chat/ticker-context/NVDA")
    assert ra.status_code == 200 and rb.status_code == 200
    assert ra.json()["position"] is not None and ra.json()["position"]["shares"] == 10
    assert rb.json()["position"] is None                       # bob holds nothing: alice's position never leaks
    assert ra.json()["permission"] is None or ra.json()["permission"]["decision"]
    assert a.get("/api/v1/chat/ticker-context/bad%20t!").status_code in (400, 404, 422)
    assert anon.get("/api/v1/chat/ticker-context/NVDA").status_code == 401
    with db_conn() as c:
        tables = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        if "policy_decisions" in tables:
            assert c.execute("select count(*) from policy_decisions").fetchone()[0] == 0   # a GET records nothing
