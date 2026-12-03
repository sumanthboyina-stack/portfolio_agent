"""Phase 11: the runtime images (api, worker) ship without web/ and without Streamlit, so nothing they import may reach either."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


def test_api_worker_and_core_never_import_web_or_streamlit():
    bad = []
    for pkg in ("api", "worker", "portfolio_agent", "scripts"):
        for f in (ROOT / pkg).rglob("*.py"):
            bad += [(str(f.relative_to(ROOT)), m) for m in _imports(f) if m in {"streamlit", "web"}]
    assert not bad, bad


def test_core_never_imports_the_web_framework():
    bad = [(str(f.relative_to(ROOT)), m) for f in (ROOT / "portfolio_agent").rglob("*.py") for m in _imports(f) if m in {"fastapi", "starlette"}]
    assert not bad, bad
