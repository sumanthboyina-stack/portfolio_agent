from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings

TEST_HOST = "testserver"


def make_settings(**kw) -> Settings:
    base = dict(env="test", allowed_hosts=[TEST_HOST], allowed_origins=[f"http://{TEST_HOST}"])
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def app():
    return create_app(make_settings())


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
