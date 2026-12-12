"""
Structural checks for the login gate — properties a unit test of any one function can't see:

  - portfolio_agent/ never imports Streamlit (the Streamlit UI is gone; keep it that way)
  - identity_from_verified_login() is the ONLY way an Identity is minted, and it is referenced only from api/security/deps.py
    (plus its own definition and tests), so a request's owner can only ever come from the server-side session.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_no_file_under_portfolio_agent_imports_streamlit():
    hits = []
    for path in (ROOT / "portfolio_agent").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(a.name.split(".")[0] == "streamlit" for a in node.names):
                hits.append(str(path.relative_to(ROOT)))
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "streamlit":
                hits.append(str(path.relative_to(ROOT)))
    assert not hits, f"streamlit imported under portfolio_agent/: {hits}"


def test_identity_from_verified_login_referenced_only_in_api_deps_and_tests():
    """Code reference (import or call), not prose — a docstring may still mention the function by name.
    The allowed callers are EXACTLY api/security/deps.py (and the module that defines it)."""
    allowed_files = {
        ROOT / "portfolio_agent" / "services" / "context.py",  # its own definition
        ROOT / "api" / "security" / "deps.py",
    }
    hits = []
    for path in ROOT.rglob("*.py"):
        if "__pycache__" in path.parts or ".venv" in path.parts or "node_modules" in path.parts:
            continue
        if path in allowed_files or path.parts[len(ROOT.parts)] in ("tests", "tests_api"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            is_import = (
                isinstance(node, ast.ImportFrom)
                and any((a.asname or a.name) == "identity_from_verified_login" for a in node.names)
            )
            is_reference = isinstance(node, ast.Name) and node.id == "identity_from_verified_login"
            if is_import or is_reference:
                hits.append(str(path.relative_to(ROOT)))
                break
    assert not hits, f"identity_from_verified_login referenced outside api/security/deps.py and tests: {hits}"


def test_api_deps_really_is_a_caller_and_only_get_ctx_factory_mints_identities():
    """The allow-list above must not rot into a permission nobody uses: deps.py must reference the function, and nothing else in api/."""
    api = ROOT / "api"
    if not api.exists():
        pytest.skip("api/ not present")
    referencing = []
    for path in api.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(isinstance(n, ast.Name) and n.id == "identity_from_verified_login" or
               isinstance(n, ast.ImportFrom) and any(a.name == "identity_from_verified_login" for a in n.names)
               for n in ast.walk(tree)):
            referencing.append(str(path.relative_to(ROOT)))
    assert referencing == ["api/security/deps.py"], referencing
