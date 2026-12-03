"""
Phase 0 guard: nothing under web/ talks to SQLite. Pages and components call portfolio_agent
services / views (which take a RequestContext or an owner); the API and the worker will import the
same functions, so SQL in a page would be logic the API can't reuse and an authz check it can't see.
"""
from __future__ import annotations

import ast
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
_DB_METHODS = {"execute", "executemany", "executescript", "cursor", "fetchone", "fetchall"}
_DB_NAMES = {"db_conn", "open_connection"}


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [f"{path.name}:{node.lineno} import {a.name}" for a in node.names if a.name.split(".")[0] == "sqlite3"]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "sqlite3":
                out.append(f"{path.name}:{node.lineno} from sqlite3 import")
            out += [f"{path.name}:{node.lineno} imports {a.name}" for a in node.names if a.name in _DB_NAMES]
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in _DB_METHODS:
                out.append(f"{path.name}:{node.lineno} .{f.attr}()")
            if isinstance(f, ast.Name) and f.id in _DB_NAMES:
                out.append(f"{path.name}:{node.lineno} {f.id}()")
    return out


def test_web_has_no_direct_database_access():
    bad = [v for p in sorted(WEB.rglob("*.py")) for v in _violations(p)]
    assert not bad, "direct DB access in web/ -- move it into portfolio_agent/services (views):\n" + "\n".join(bad)


def test_core_library_never_imports_web_or_streamlit():
    root = WEB.parent / "portfolio_agent"
    bad = []
    for p in root.rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for n in ast.walk(tree):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            bad += [f"{p.relative_to(root.parent)}:{n.lineno} {m}" for m in mods if m.split(".")[0] in {"web", "streamlit", "fastapi"}]
    assert not bad, "portfolio_agent must not import web/streamlit/fastapi:\n" + "\n".join(bad)
