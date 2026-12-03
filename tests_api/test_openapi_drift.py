"""Phase 10: the committed web-react/src/api/openapi.json (source of schema.d.ts) must equal what the API serves now.
Fix a failure with `cd web-react && npm run gen:api` and commit the result."""
from __future__ import annotations

import json
from pathlib import Path

from api.main import create_app
from api.settings import Settings

COMMITTED = Path(__file__).resolve().parents[1] / "web-react" / "src" / "api" / "openapi.json"


def test_committed_openapi_matches_the_api():
    live = create_app(Settings(env="dev", allowed_hosts=["localhost"], allowed_origins=["http://localhost:5173"])).openapi()
    assert json.loads(COMMITTED.read_text()) == json.loads(json.dumps(live)), "API schema drifted: run `npm run gen:api` in web-react/"
