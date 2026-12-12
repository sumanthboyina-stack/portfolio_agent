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


def test_the_api_never_uses_the_single_operator_fallbacks():
    """local_context() resolves to the one legacy owner. It exists for the CLI / batch pipeline only. A request handler that reached it would act
    on that owner's data for EVERY member, so nothing under api/ may reference it (the owner comes from the session, via api/security/deps.py)."""
    import ast
    hits = []
    for f in (ROOT / "api").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Name) and n.id in {"local_context", "LOCAL_OWNER"}) or \
               (isinstance(n, ast.ImportFrom) and any(a.name in {"local_context", "LOCAL_OWNER"} for a in n.names)) or \
               (isinstance(n, ast.Attribute) and n.attr in {"local_context", "LOCAL_OWNER"}):
                hits.append(str(f.relative_to(ROOT)))
                break
    assert not hits, hits
