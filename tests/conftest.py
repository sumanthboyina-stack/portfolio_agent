"""Session-wide test fixtures."""
from __future__ import annotations

import tempfile
from pathlib import Path

import os

import pytest

# Tests assume the original owner id whatever the developer's shell exports.
os.environ["APEX_LOCAL_OWNER"] = "sumanth_b"
# Which optional model providers join the failover chains depends on keys in a developer's .env; tests must not. (load_dotenv never overrides a
# variable that is already set, even to "".)
os.environ["NVIDIA_NIM_API_KEY"] = ""

# SAFETY NET: the default database for the WHOLE test session is a throwaway file, set before any test runs. Individual tests
# still point DB_PATH at their own tmp file; but if one ever undoes that (monkeypatch.undo(), a fixture mistake), it falls back
# to THIS file — never to the real data/portfolio.db. (This guard exists because exactly that once wrote test rows into it.)
import portfolio_agent.tools.db as _apex_db_module

_apex_db_module.DB_PATH = Path(tempfile.mkdtemp(prefix="apex-tests-")) / "session.db"


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "testserver", ""}


def _is_local(host) -> bool:
    return str(host) in _LOCAL_HOSTS or str(host).endswith(".local") and str(host).startswith("testserver")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    """
    BACKSTOP: no test may reach the internet. The per-service guards below stop the known call sites; this one catches everything else
    (sockets, DNS, and curl_cffi, the transport yfinance uses and Python sockets never see). Every attempt is RECORDED and the test fails
    at teardown, so code that swallows the exception (most fetchers do: "no data, move on") cannot hide a leak. Loopback is allowed.
    A test that needs HTTP patches the client (fake session / `litellm.completion` / the fetch function), as the existing ones do.
    """
    import socket
    attempts: list[str] = []

    def _origin() -> str:
        import traceback
        frames = [f"{fr.filename.split('portfolio-agent/')[-1]}:{fr.lineno}" for fr in traceback.extract_stack()
                  if "/portfolio_agent/" in fr.filename or "/api/" in fr.filename or "/worker/" in fr.filename]
        return f" (from {' <- '.join(reversed(frames[-4:]))})" if frames else ""
    real_connect, real_connect_ex, real_gai = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def _check(address):
        if isinstance(address, tuple) and not _is_local(address[0]):
            attempts.append(f"socket {address[0]}:{address[1] if len(address) > 1 else ''}{_origin()}")
            raise OSError(f"live network blocked in tests: {address[0]}")

    def connect(self, address):
        _check(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        _check(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *a, **k):
        if host is not None and not _is_local(host):
            attempts.append(f"dns {host}{_origin()}")
            raise socket.gaierror(f"live network blocked in tests: {host}")
        return real_gai(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    try:
        from curl_cffi.requests import Session as _CurlSession

        def _curl_blocked(self, method, url, *a, **k):
            attempts.append(f"curl_cffi {method} {url}{_origin()}")
            raise RuntimeError(f"live network blocked in tests: {url}")
        monkeypatch.setattr(_CurlSession, "request", _curl_blocked)
    except ImportError:
        pass
    yield
    assert not attempts, "test reached the real network (mock it): " + "; ".join(sorted(set(attempts))[:5])


@pytest.fixture(autouse=True)
def _no_live_market_data(monkeypatch, tmp_path):
    """
    Yahoo (yfinance) and the news RSS feeds are the network calls most code paths can reach without meaning to (a price refresh, a news
    tool, a benchmark). Unless a test patches them itself (a later monkeypatch wins over this one), they return NOTHING, like an outage:
    an empty frame / an empty feed. The _no_real_network backstop above catches anything else.
    """
    import feedparser
    import pandas as pd
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(yf.Ticker, "history", lambda self, *a, **k: pd.DataFrame())
    from types import SimpleNamespace
    monkeypatch.setattr(yf.Ticker, "info", property(lambda self: {}))
    monkeypatch.setattr(yf.Ticker, "fast_info", property(lambda self: SimpleNamespace(last_price=0.0)))
    monkeypatch.setattr(yf.Ticker, "news", property(lambda self: []))
    monkeypatch.setattr(yf, "Search", lambda *a, **k: SimpleNamespace(quotes=[], news=[]))
    monkeypatch.setattr(feedparser, "parse", lambda *a, **k: feedparser.FeedParserDict(entries=[], feed={}, bozo=1))
    try:
        import ddgs
        monkeypatch.setattr(ddgs.DDGS, "text", lambda self, *a, **k: [])      # the chat web_search tool: no results, like an outage
    except ImportError:
        pass
    # FRED is only called when FRED_API_KEY is set (a developer's .env); a test must not depend on that either way. Without a key every
    # FRED helper returns {"error": "FRED_API_KEY not configured"}, the same as an outage.
    from portfolio_agent.macro import fred_client
    monkeypatch.setattr(fred_client, "_API_KEY", "")
    fred_client._cache.clear()
    # The SEC ticker->name / ticker->CIK loaders cache into the REAL data/ folder and go online once that file is stale (that is why
    # data/sec_name_cache.json kept showing up as modified). Point them at fresh, empty, throw-away caches: no network, no writes to data/.
    from portfolio_agent.tools import company_names, edgar_check
    for mod, attr, fname in ((company_names, "_NAME_CACHE_PATH", "sec_name_cache.json"), (edgar_check, "_CIK_CACHE_PATH", "sec_cik_cache.json")):
        f = tmp_path / fname
        f.write_text("{}")
        monkeypatch.setattr(mod, attr, f)
        monkeypatch.setattr(mod, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(company_names, "_mem_cache", None)
    monkeypatch.setattr(company_names, "_mem_cache_loaded_at", 0.0)


@pytest.fixture(autouse=True)
def _reset_shared_price_cache():
    """
    tools.price_acquisition keeps a process-local cache so overlapping
    instrument requests within a real run share one fetch. That's exactly
    the behavior under test in some files and exactly what must NOT leak
    between tests in others (a ticker cached warm by one test's mocked
    yfinance data must never answer a different test's assertions) — reset
    it before every test.
    """
    from portfolio_agent.tools import portfolio_assessment, price_acquisition, technical_features
    price_acquisition._default_cache.invalidate_all()
    technical_features._default_history_cache.invalidate_all()
    portfolio_assessment._get_default_cache().invalidate_all()
    from portfolio_agent.tools import portfolio_health
    portfolio_health.clear_health_cache()
    yield
    price_acquisition._default_cache.invalidate_all()
    technical_features._default_history_cache.invalidate_all()
    portfolio_assessment._get_default_cache().invalidate_all()


@pytest.fixture(autouse=True)
def _no_live_instrument_lookups(monkeypatch):
    """
    Adding a position or committing an import classifies new instruments through yfinance. No test may reach
    the network: every lookup comes back empty (a failed lookup — classification is skipped, nothing raises).
    Tests of the classifier itself monkeypatch fetch_info with their own canned data.
    """
    from portfolio_agent.services import instrument_classifier
    monkeypatch.setattr(instrument_classifier, "fetch_info", lambda ticker: None)
    instrument_classifier._reset_failed_lookups()       # the failed-lookup memo is per process: don't leak between tests
    yield
    instrument_classifier._reset_failed_lookups()


@pytest.fixture(autouse=True)
def _no_live_fund_lookups(monkeypatch):
    """
    Fund data (holdings, sector mix, expense ratio) is fetched through yfinance by the default provider. No test may
    reach the network: unless a test passes its own provider, every fetch comes back empty with a reason code
    (a failed lookup — nothing raises, nothing is stored).
    """
    from portfolio_agent.tools import fund_data_providers as fdp
    monkeypatch.setattr(fdp.YFinanceFundProvider, "fetch",
                        lambda self, ticker: fdp.FundData(ticker=ticker.upper(), source="yfinance",
                                                          reason_codes=[fdp.RC_FUND_FETCH_FAILED]))


@pytest.fixture(autouse=True)
def _no_live_identifier_or_sec_calls(monkeypatch):
    """
    CUSIP/ISIN mapping (OpenFIGI) and SEC N-PORT fetches are network calls. No test may reach either: a client built without an injected
    session fails like a transient outage (nothing is cached, nothing raises). Tests of those modules pass a fake session.
    """
    from portfolio_agent.tools import identifier_mapping as idm
    from portfolio_agent.tools import sec_nport
    real_map, real_get = idm.OpenFigiClient.map, sec_nport.SecClient.get

    def _map(self, jobs):
        if self._session is None:
            raise idm.MappingError("live OpenFIGI calls are blocked in tests")
        return real_map(self, jobs)

    def _get(self, url, params=None):
        if self._session is None:
            raise sec_nport.SecError("live SEC calls are blocked in tests")
        return real_get(self, url, params)
    from portfolio_agent.tools import issuer_holdings
    real_dl = issuer_holdings.IssuerCSVProvider._download

    def _dl(self, url):
        if self._session is None:
            raise issuer_holdings.IssuerFileError("live issuer downloads are blocked in tests")
        return real_dl(self, url)
    monkeypatch.setattr(issuer_holdings.IssuerCSVProvider, "_download", _dl)
    monkeypatch.setattr(idm.OpenFigiClient, "map", _map)
    monkeypatch.setattr(sec_nport.SecClient, "get", _get)


@pytest.fixture(autouse=True)
def _no_live_llm_extraction(monkeypatch):
    """
    The holdings / statement extractors call a language model through litellm. No test may reach one: unless a test patches `litellm.completion`
    (or the extractor's `_call_llm`) with a canned answer, every model "fails" like an outage, so the extractor returns an empty answer and
    nothing raises. The real `_call_llm` failover loop still runs, so tests of it keep working.
    """
    import litellm

    def _blocked(*args, **kwargs):
        raise RuntimeError("live LLM calls are blocked in tests")
    monkeypatch.setattr(litellm, "completion", _blocked)


@pytest.fixture(autouse=True)
def _no_live_atr_history(monkeypatch):
    """
    A trade plan's ATR falls back to an OHLC fetch when no stored technical snapshot is recent enough. No test may reach the
    network: unless a test passes its own `fetch_history`, that fetch finds nothing (the plan is 'no_plan: missing_atr').
    """
    from portfolio_agent.tools import plan_sim_db, trade_plan_db
    monkeypatch.setattr(trade_plan_db, "_default_fetch_history", lambda ticker, as_of: None)
    monkeypatch.setattr(plan_sim_db, "_default_fetch_bars", lambda ticker: None)       # no bars -> 'insufficient_history'
    plan_sim_db._bars_cache.clear()


@pytest.fixture(autouse=True)
def _clear_apex_model_marks():
    """Out-of-credit / rate-limit marks are process-wide state; no test may inherit another's."""
    from portfolio_agent.tools import apex_dual_run as _adr
    _adr._OUT_OF_CREDIT.clear(); _adr._DEAD_UNTIL.clear()
    yield
    _adr._OUT_OF_CREDIT.clear(); _adr._DEAD_UNTIL.clear()
