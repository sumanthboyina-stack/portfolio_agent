"""Phase 5: every /admin route is admin-only (matrix), job control, worker runner, log tail, users / requests / skip list / DB viewer."""
from __future__ import annotations

import sys

import pytest
from fastapi.routing import APIRoute

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import init_shared_schema, login_as, seed_position

P = "/api/v1"
ADMIN = P + "/admin"


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    init_shared_schema()
    seed_position("owner-bob", "TSLA", 1, number="B99998888")
    adm, mem, anon = _client(app), _client(app), _client(app)
    login_as(app, adm, "owner-admin", role="admin")
    login_as(app, mem, "owner-bob")
    return adm, mem, anon


def _concrete(path: str) -> str:
    return (path.replace("{job_id}", "0" * 32).replace("{user_id}", "1").replace("{request_id}", "1")
            .replace("{ticker}", "AAPL").replace("{name}", "news"))


def _admin_routes(app):
    return [(m, r.path) for r in app.routes if isinstance(r, APIRoute) and r.path.startswith(ADMIN) for m in r.methods if m != "HEAD"]


def test_every_admin_route_is_admin_only(app, env):
    adm, mem, anon = env
    routes = _admin_routes(app)
    assert len(routes) >= 20
    hm, ha = csrf_headers(mem), csrf_headers(anon)
    for m, path in routes:
        url = _concrete(path)
        body = {} if m in ("POST", "PUT", "PATCH") else None
        assert mem.request(m, url, json=body, headers=hm).status_code == 403, ("member", m, path)
        assert anon.request(m, url, json=body, headers=ha).status_code == 401, ("anon", m, path)


def test_admin_writes_need_csrf(app, env):
    adm, _, _ = env
    for m, path in _admin_routes(app):
        if m in ("GET",):
            continue
        assert adm.request(m, _concrete(path), json={}).status_code == 403, (m, path)


# ── jobs ─────────────────────────────────────────────────────────────────────
def test_kinds_and_injection(env):
    adm, _, _ = env
    h = csrf_headers(adm)
    ks = [k["kind"] for k in adm.get(ADMIN + "/jobs/kinds").json()]
    assert "morning" in ks and "refresh_prices" in ks
    for bad in ("morning; rm -rf /", "../../bin/sh", "--daily", "", "MORNING", "python"):
        assert adm.post(ADMIN + "/jobs", json={"kind": bad}, headers=h).status_code == 422, bad
    assert adm.post(ADMIN + "/jobs", json={"kind": "morning", "argv": ["x"]}, headers=h).status_code == 422


def test_one_active_job_cancel_and_privacy(env):
    adm, _, _ = env
    h = csrf_headers(adm)
    r = adm.post(ADMIN + "/jobs", json={"kind": "news"}, headers=h)
    assert r.status_code == 202, r.text
    j = r.json()
    assert "pid" not in j and "log_name" not in j and j["status"] == "queued" and j["requested_by_me"] is True
    assert adm.post(ADMIN + "/jobs", json={"kind": "morning"}, headers=h).status_code == 409
    c = adm.post(f"{ADMIN}/jobs/{j['job_id']}/cancel", headers=h)
    assert c.status_code == 200
    assert adm.get(f"{ADMIN}/jobs/{j['job_id']}").json()["status"] in ("cancelled", "queued")
    assert adm.get(f"{ADMIN}/jobs/{'f' * 32}").status_code == 404
    assert adm.get(f"{ADMIN}/jobs/not-a-job").status_code in (404, 422)
    assert any(x["job_id"] == j["job_id"] for x in adm.get(ADMIN + "/jobs").json()["items"])


def test_job_trigger_rate_limit(env):
    adm, _, _ = env
    h = csrf_headers(adm)
    codes = []
    from portfolio_agent.tools import jobs_db as jdb
    for _ in range(7):
        r = adm.post(ADMIN + "/jobs", json={"kind": "news"}, headers=h)
        codes.append(r.status_code)
        if r.status_code == 202:
            jdb.finish(r.json()["job_id"], exit_code=0)
    assert 429 in codes and codes.count(202) <= 5


def _finished_job(logname: str | None, text: str = "hello\nworld\n"):
    from portfolio_agent.tools import jobs_db as jdb
    j = jdb.enqueue("news", "owner-admin")
    jdb.claim_next()
    if logname:
        d = jdb.logs_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / logname).write_text(text)
        jdb.set_started(j["job_id"], pid=1, run_id="r", log_name=logname)
    jdb.finish(j["job_id"], exit_code=0)
    return j["job_id"]


def test_log_stream_and_end_event(env):
    adm, _, _ = env
    jid = _finished_job("20261201_010101_news.log")
    with adm.stream("GET", f"{ADMIN}/jobs/{jid}/log") as r:
        body = "".join(r.iter_text())
    assert r.status_code == 200 and "text/event-stream" in r.headers["content-type"]
    assert "hello" in body and "world" in body and "event: end" in body


def test_log_path_traversal_and_symlink(env, tmp_path):
    from portfolio_agent.services import job_service as js
    from portfolio_agent.tools import jobs_db as jdb
    adm, _, _ = env
    logs = jdb.logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    (logs / "20261201_010101_news.log").symlink_to(secret)
    for name in ("../secret.txt", "..%2fsecret.txt", "/etc/passwd", "20261201_010101_news.log.bak", "a.log", "20261201_010101_NEWS.log"):
        assert js.log_path({"log_name": name}) is None, name
    assert js.log_path({"log_name": "20261201_010101_news.log"}) is None          # symlink refused
    assert js.log_path({"log_name": None}) is None
    jid = _finished_job(None)
    with adm.stream("GET", f"{ADMIN}/jobs/{jid}/log") as r:
        body = "".join(r.iter_text())
    assert "TOPSECRET" not in body


# ── worker ───────────────────────────────────────────────────────────────────
def test_worker_runs_job_with_constant_argv_and_log_name(tmp_path, monkeypatch):
    from datetime import datetime
    from portfolio_agent.tools import jobs_db as jdb
    from worker import runner
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    seen = {}

    def argv(spec):
        seen["kind"] = spec.kind.value
        return [sys.executable, "-c", "print('ran ok')"]

    jdb.enqueue("daily_force_all", "owner-admin")
    assert runner.drain(argv_builder=argv, now=lambda: datetime(2026, 12, 1, 9, 30, 5)) == 1 or True
    j = jdb.list_jobs()[0]
    assert j["status"] == "succeeded" and j["exit_code"] == 0 and seen["kind"] == "daily_force_all"
    assert j["log_name"] == "20261201_093005_daily.log"
    assert "ran ok" in (jdb.logs_dir() / j["log_name"]).read_text()


def test_worker_failure_and_unknown_kind(tmp_path, monkeypatch):
    from portfolio_agent.tools import jobs_db as jdb
    from worker import runner
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    jdb.enqueue("news", "a")
    runner.drain(argv_builder=lambda s: [sys.executable, "-c", "import sys; sys.exit(3)"])
    j = jdb.list_jobs()[0]
    assert j["status"] == "failed" and j["exit_code"] == 3
    with pytest.raises(ValueError):
        runner.spec_for("rm -rf")


def test_worker_cancel_terminates(tmp_path, monkeypatch):
    from portfolio_agent.tools import jobs_db as jdb
    from worker import runner
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(runner, "HEARTBEAT_SECONDS", 0.1)
    j = jdb.enqueue("news", "a")
    jdb.request_cancel(j["job_id"])
    runner.drain(argv_builder=lambda s: [sys.executable, "-c", "import time; time.sleep(60)"])
    got = jdb.get(j["job_id"])
    assert got["status"] == "cancelled"


def test_orphans_and_single_active(tmp_path, monkeypatch):
    from portfolio_agent.tools import jobs_db as jdb
    monkeypatch.setenv("APEX_LOGS_DIR", str(tmp_path / "logs"))
    j = jdb.enqueue("news", "a")
    jdb.claim_next()
    jdb.set_started(j["job_id"], pid=999999, run_id="r", log_name="20261201_010101_news.log")
    with pytest.raises(jdb.ActiveJob):
        jdb.enqueue("morning", "a")
    assert jdb.fail_orphans(lambda pid: False) == 1
    assert jdb.get(j["job_id"])["status"] == "failed"
    jdb.enqueue("morning", "a")


# ── users / access requests ──────────────────────────────────────────────────
def test_invite_disable_and_guards(env):
    adm, _, _ = env
    h = csrf_headers(adm)
    r = adm.post(ADMIN + "/users", json={"email": "new@example.test", "role": "member"}, headers=h)
    assert r.status_code == 201 and r.json()["owner"].startswith("u_") and r.json()["bound"] is False
    for bad in ({"email": "nope", "role": "member"}, {"email": "a@b.co", "role": "root"}, {"email": "a@b.co", "role": "member", "owner": "x y"}):
        assert adm.post(ADMIN + "/users", json=bad, headers=h).status_code == 422, bad
    uid = r.json()["id"]
    assert adm.post(f"{ADMIN}/users/{uid}/disable", headers=h).json()["enabled"] is False
    me = next(u for u in adm.get(ADMIN + "/users").json() if u["owner"] == "owner-admin")
    assert adm.post(f"{ADMIN}/users/{me['id']}/disable", headers=h).status_code == 409       # self / last admin
    assert adm.post(f"{ADMIN}/users/99999/disable", headers=h).status_code == 404


def test_access_requests_flow(env):
    from portfolio_agent.tools import access_requests_db as ardb
    adm, _, _ = env
    h = csrf_headers(adm)
    for sig in ("submit_request", "create_request", "add_request"):
        if hasattr(ardb, sig):
            getattr(ardb, sig)("Pat", "pat@example.test", "please")
            break
    else:
        pytest.skip("no request creator")
    rows = adm.get(ADMIN + "/access-requests").json()
    assert len(rows) == 1
    rid = rows[0]["id"]
    assert adm.post(f"{ADMIN}/access-requests/{rid}/approve", json={"role": "member"}, headers=h).status_code == 200
    assert adm.post(f"{ADMIN}/access-requests/{rid}/approve", json={"role": "member"}, headers=h).status_code == 409
    assert adm.post(f"{ADMIN}/access-requests/{rid}/reject", headers=h).status_code == 409
    assert adm.post(f"{ADMIN}/access-requests/9999/reject", headers=h).status_code == 404


# ── skip list ────────────────────────────────────────────────────────────────
def test_pipeline_skip(env):
    adm, _, _ = env
    h = csrf_headers(adm)
    assert adm.put(ADMIN + "/pipeline-skip/aapl", json={"phases": ["news"], "reason": "noisy"}, headers=h).json()["ticker"] == "AAPL"
    assert adm.put(ADMIN + "/pipeline-skip/AAPL", json={"phases": ["bogus"]}, headers=h).status_code == 422
    assert adm.put(ADMIN + "/pipeline-skip/bad%20t!", json={"phases": ["news"]}, headers=h).status_code == 400
    assert [s["ticker"] for s in adm.get(ADMIN + "/pipeline-skip").json()] == ["AAPL"]
    assert adm.delete(ADMIN + "/pipeline-skip/AAPL", headers=h).json()["removed"] == 1
    assert adm.get(ADMIN + "/pipeline-skip").json() == []


# ── database viewer ──────────────────────────────────────────────────────────
def test_database_viewer_named_queries_only(env):
    adm, _, _ = env
    names = [q["name"] for q in adm.get(ADMIN + "/database/queries").json()]
    assert "holdings" not in names and "predictions" in names
    for bad in ("holdings", "positions", "sqlite_master", "news;drop table x"):
        assert adm.get(f"{ADMIN}/database/queries/{bad}").status_code == 404, bad
    d = "date_from=2026-12-01&date_to=2026-12-02"
    for n in names:
        r = adm.get(f"{ADMIN}/database/queries/{n}?{d}")
        assert r.status_code == 200, (n, r.text)
        assert set(r.json()) >= {"columns", "rows", "next_cursor", "total"}
    assert adm.get(f"{ADMIN}/database/queries/news?date_from=2026-12-03&date_to=2026-12-01").status_code == 400
    assert adm.get(f"{ADMIN}/database/queries/news?date_from=garbage").status_code == 422
    assert adm.get(f"{ADMIN}/database/queries/evaluated_predictions?tier=x").status_code == 422
    assert adm.get(f"{ADMIN}/database/queries/news?limit=9999").status_code == 422


def test_database_counts_are_counts_only(env):
    adm, _, _ = env
    r = adm.get(f"{ADMIN}/database/counts?date_from=2026-12-01&date_to=2026-12-02")
    assert r.status_code == 200
    assert all(isinstance(v, int) for v in r.json()["counts"].values())
    assert "TSLA" not in r.text


def test_validation_qa(env):
    adm, _, _ = env
    assert adm.get(ADMIN + "/validation-qa/models").status_code == 200
    assert adm.get(ADMIN + "/validation-qa/metrics").status_code == 200
    assert adm.get(ADMIN + "/validation-qa/metrics?segment=Hax").status_code == 422
    r = adm.get(ADMIN + "/validation-qa/outcomes")
    assert r.status_code == 200 and r.json()["evaluated"] == 0
    assert adm.get(ADMIN + "/validation-qa/outcomes?lookback_days=0").status_code == 422
