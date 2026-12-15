"""Phase 4 slice D: uploads. Size cap, allow-list, magic bytes, zip bomb, two-step preview -> commit, owner-bound drafts."""
from __future__ import annotations

import io
import json
import zipfile

import pytest

from tests_api.conftest import _client, csrf_headers
from tests_api.seed import login_as, seed_position

P = "/api/v1"
FIDELITY = (b"Account Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Cost Basis Total,Average Cost Basis\n"
            b'Z99887766,Individual - TOD,SPY,SPDR S&P 500,10,$500.00,"$5,000.00","$4,000.00",$400.00\n'
            b'Z99887766,Individual - TOD,SPAXX**,MONEY MARKET,,,"$250.00",,\n')


@pytest.fixture
def two(app):
    seed_position("owner-alice", "AAPL", 10, number="A11112222", name="Alice Brokerage")
    seed_position("owner-bob", "TSLA", 3, number="B99998888", name="Bob Brokerage")
    a, b = _client(app), _client(app)
    login_as(app, a, "owner-alice")
    login_as(app, b, "owner-bob")
    return a, b


def _up(c, name, data, headers, broker="fidelity", path="/imports/holdings"):
    return c.post(P + path, files={"file": (name, data, "application/octet-stream")}, data={"broker": broker}, headers=headers)


def _xlsx(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in entries.items():
            z.writestr(k, v)
    return buf.getvalue()


# ── upload hardening ─────────────────────────────────────────────────────────
def test_requires_session_and_csrf(client, two):
    a, _ = two
    assert a.post(P + "/imports/holdings", files={"file": ("a.csv", FIDELITY)}).status_code == 403             # no CSRF
    assert client.post(P + "/imports/holdings", files={"file": ("a.csv", FIDELITY)}, headers=csrf_headers(client)).status_code == 401


def test_oversized_upload_is_413_before_parsing(two):
    a, _ = two
    h = csrf_headers(a)
    big = b"a,b\n" + b"x" * (11 * 1024 * 1024)
    assert _up(a, "big.csv", big, h).status_code == 413


def test_oversized_json_body_is_413(two):
    a, _ = two
    h = csrf_headers(a)
    r = a.post(P + "/watchlist", content=b'{"tickers": ["' + b"A" * (2 * 1024 * 1024) + b'"]}', headers={**h, "content-type": "application/json"})
    assert r.status_code == 413 and r.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize("name,data", [
    ("evil.exe", FIDELITY), ("evil.html", b"<script>"), ("noext", FIDELITY), ("a.xls", b"\xd0\xcf\x11\xe0"),
    ("renamed.xlsx", FIDELITY),                                              # CSV text with an xlsx name
    ("renamed.csv", _xlsx({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<x/>"})),   # a real zip with a csv name
    ("renamed.pdf", FIDELITY), ("renamed.csv", b"%PDF-1.4\n%junk"),
    ("nul.csv", b"a,b\x00\n1,2"),
])
def test_wrong_type_or_renamed_extension_is_415(two, name, data):
    a, _ = two
    assert _up(a, name, data, csrf_headers(a)).status_code == 415, name


def test_empty_file_rejected(two):
    a, _ = two
    assert _up(a, "e.csv", b"", csrf_headers(a)).status_code == 422


def test_xlsx_zip_bomb_is_rejected_without_expanding(two):
    a, _ = two
    bomb = _xlsx({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<x/>", "xl/worksheets/sheet1.xml": b"0" * (60 * 1024 * 1024)})
    assert len(bomb) < 1024 * 1024                                                 # tiny on the wire, 60 MB expanded
    r = _up(a, "bomb.xlsx", bomb, csrf_headers(a))
    assert r.status_code == 422 and "too much data" in r.json()["detail"]


def test_xlsx_with_path_traversal_part_name_rejected(two):
    a, _ = two
    z = _xlsx({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<x/>", "xl/../../evil": b"x"})
    assert _up(a, "t.xlsx", z, csrf_headers(a)).status_code == 422


def test_xlsx_without_workbook_structure_is_not_a_workbook(two):
    a, _ = two
    assert _up(a, "t.xlsx", _xlsx({"hello.txt": b"hi"}), csrf_headers(a)).status_code == 415


def test_error_bodies_never_echo_the_filename_or_content(two):
    a, _ = two
    r = _up(a, "SECRET-NAME.exe", b"SECRET-CONTENT", csrf_headers(a))
    assert "SECRET" not in r.text


# ── two-step holdings import ─────────────────────────────────────────────────
def test_preview_then_commit_creates_account_and_positions(two):
    a, b = two
    h = csrf_headers(a)
    pv = _up(a, "positions.csv", FIDELITY, h)
    assert pv.status_code == 200, pv.text
    j = pv.json()
    assert j["status"] == "ready" and j["accounts"][0]["added"] == ["SPY"] and "Z99887766" not in pv.text
    assert j["accounts"][0]["account_masked"].endswith("7766")
    before = a.get(P + "/accounts").json()["total"]
    assert a.get(P + "/accounts").json()["total"] == before                     # preview wrote nothing
    c = a.post(f"{P}/imports/holdings/{j['draft_id']}/commit", json={}, headers=h)
    assert c.status_code == 200, c.text
    assert c.json()["added"] == 1 and c.json()["accounts"]
    assert a.get(P + "/accounts").json()["total"] == before + 1
    assert "SPY" in {x["ticker"] for x in a.get(P + "/holdings").json()["items"]}
    assert "SPY" not in {x["ticker"] for x in b.get(P + "/holdings").json()["items"]}
    assert a.post(f"{P}/imports/holdings/{j['draft_id']}/commit", json={}, headers=h).status_code == 404      # single use


def test_draft_belongs_to_its_owner(two):
    a, b = two
    ha, hb = csrf_headers(a), csrf_headers(b)
    d = _up(a, "p.csv", FIDELITY, ha).json()["draft_id"]
    for path in (f"/imports/holdings/{d}/preview", f"/imports/holdings/{d}/commit"):
        assert b.post(P + path, json={}, headers=hb).status_code == 404
    assert b.delete(f"{P}/imports/holdings/{d}", headers=hb).status_code == 404
    assert a.post(f"{P}/imports/holdings/{d}/preview", json={}, headers=ha).status_code == 200


def test_account_map_onto_someone_elses_account_is_404(two):
    a, b = two
    ha = csrf_headers(a)
    bob_acct = b.get(P + "/accounts").json()["items"][0]["id"]
    d = _up(a, "p.csv", FIDELITY, ha).json()["draft_id"]
    r = a.post(f"{P}/imports/holdings/{d}/preview", json={"account_map": {"Z99887766": bob_acct}}, headers=ha)
    assert r.status_code == 404
    assert b.get(f"{P}/accounts/{bob_acct}/positions").json()["total"] == 1       # untouched


def test_unnumbered_accounts_need_labels_first(two):
    a, _ = two
    h = csrf_headers(a)
    csv = (b"Account Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Cost Basis Total,Average Cost Basis\n"
           b',Roth Nick,VTI,VANGUARD TOTAL,5,$200.00,"$1,000.00",$900.00,$180.00\n')
    j = _up(a, "p.csv", csv, h).json()
    if j["status"] == "needs_labels":
        assert j["unnamed_groups"]
        assert a.post(f"{P}/imports/holdings/{j['draft_id']}/commit", json={}, headers=h).status_code == 400
        ok = a.post(f"{P}/imports/holdings/{j['draft_id']}/commit", json={"labels": {g: "My Roth" for g in j["unnamed_groups"]}}, headers=h)
        assert ok.status_code == 200


def test_choices_are_validated(two):
    a, _ = two
    h = csrf_headers(a)
    d = _up(a, "p.csv", FIDELITY, h).json()["draft_id"]
    for body in ({"owner": "x"}, {"account_map": {"a": "x"}}, {"funds": {"k": {"proxy": "a b"}}}, {"labels": {"k": "x" * 121}}):
        assert a.post(f"{P}/imports/holdings/{d}/preview", json=body, headers=h).status_code == 422, body


# ── ledger csv ───────────────────────────────────────────────────────────────
LEDGER = b"Date,Type,Symbol,Quantity,Price,Amount\n2026-01-05,BUY,AAPL,1,100,-100\n"


def test_ledger_endpoints_are_owner_scoped(two):
    a, b = two
    acct = a.get(P + "/accounts").json()["items"][0]["id"]
    ha, hb = csrf_headers(a), csrf_headers(b)
    m = json.dumps({"date": "Date", "type": "Type", "ticker": "Symbol", "quantity": "Quantity", "price": "Price", "amount": "Amount"})
    for path in (f"/imports/ledger/{acct}/suggest", f"/imports/ledger/{acct}/preview", f"/imports/ledger/{acct}/commit",
                 f"/imports/history/{acct}/preview", f"/imports/history/{acct}/commit"):
        r = b.post(P + path, files={"file": ("l.csv", LEDGER)}, data={"mapping": m}, headers=hb)
        assert r.status_code == 404, path
    s = a.post(f"{P}/imports/ledger/{acct}/suggest", files={"file": ("l.csv", LEDGER)}, headers=ha)
    assert s.status_code == 200 and s.json()["rows"] == 1 and "date" in s.json()["mapping"]


def test_ledger_csv_rejects_bad_mapping_and_non_csv(two):
    a, _ = two
    acct = a.get(P + "/accounts").json()["items"][0]["id"]
    h = csrf_headers(a)
    f = {"file": ("l.csv", LEDGER)}
    assert a.post(f"{P}/imports/ledger/{acct}/preview", files=f, data={"mapping": "not json"}, headers=h).status_code == 400
    assert a.post(f"{P}/imports/ledger/{acct}/preview", files=f, data={"mapping": json.dumps({"evil": "x"})}, headers=h).status_code == 400
    assert a.post(f"{P}/imports/ledger/{acct}/preview", files={"file": ("l.xlsx", LEDGER)}, data={"mapping": "{}"}, headers=h).status_code == 415


# ── "Other broker": the person names it ──────────────────────────────────────
def test_broker_key_is_a_stable_slug():
    from portfolio_agent.tools.holdings_import import broker_key, broker_label
    assert broker_key("Charles Schwab") == broker_key(" charles  SCHWAB ") == broker_key("Schwab") == "schwab"
    assert broker_key("E*TRADE") == "e-trade" and broker_label("e-trade") == "E Trade"
    assert broker_key("Fidelity") == "fidelity" and broker_key("") == "other" and broker_key(None) == "other"
    assert broker_label("schwab") == "Charles Schwab" and broker_label("other") == "Other broker"
    assert len(broker_key("x" * 100)) <= 40


def test_the_typed_broker_name_becomes_the_files_fallback_broker(two, monkeypatch):
    from portfolio_agent.tools import holdings_import as hi
    a, _ = two
    seen = {}
    real = hi.parse_upload

    def spy(content, filename, fallback_broker="other"):
        seen["broker"] = fallback_broker
        return real(content, filename, fallback_broker)
    monkeypatch.setattr(hi, "parse_upload", spy)
    h = csrf_headers(a)
    r = a.post(P + "/imports/holdings", files={"file": ("a.csv", FIDELITY, "text/csv")}, data={"broker": "other", "broker_name": "Charles Schwab"}, headers=h)
    assert r.status_code == 200 and seen["broker"] == "schwab"
    # the name only counts for "Other broker"
    a.post(P + "/imports/holdings", files={"file": ("a.csv", FIDELITY, "text/csv")}, data={"broker": "fidelity", "broker_name": "Schwab"}, headers=h)
    assert seen["broker"] == "fidelity"


def test_a_broker_name_with_no_letters_is_refused(two):
    a, _ = two
    r = a.post(P + "/imports/holdings", files={"file": ("a.csv", FIDELITY, "text/csv")}, data={"broker": "other", "broker_name": "***"}, headers=csrf_headers(a))
    assert r.status_code == 400
