"""Layering guard: the core library (portfolio_agent/) is framework-free. The API (FastAPI) and the worker import it, never the reverse."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_core_library_never_imports_web_streamlit_or_fastapi():
    root = ROOT / "portfolio_agent"
    bad = []
    for p in root.rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for n in ast.walk(tree):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            bad += [f"{p.relative_to(ROOT)}:{n.lineno} {m}" for m in mods if m.split(".")[0] in {"web", "streamlit", "fastapi", "api"}]
    assert not bad, "portfolio_agent must not import web/streamlit/fastapi/api:\n" + "\n".join(bad)
