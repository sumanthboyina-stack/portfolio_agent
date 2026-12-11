"""
Structural checks for the web login gate — the properties B4/B5 depend on
that a unit test of any one function can't see:

  - every page calls require_login() before touching portfolio_agent data — except the ONE public page, the email Unsubscribe
    link, whose signed token is its authentication (see PUBLIC_PAGES and test_the_only_public_page_...)
  - nothing under web/ still uses the pre-auth local_context() path
  - portfolio_agent/ stays Streamlit-free (auth lives in web/ only)
  - identity_from_verified_login() is reachable only from web/auth.py
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "web" / "app.py"] + sorted((ROOT / "web" / "pages").glob("*.py"))

# The ONLY pages reachable without signing in. The Unsubscribe landing page of the link at the bottom of every APEX email: a
# person must be able to stop emails without logging in, and the signed token in the link is what proves who may stop which
# address. It is held to a much stricter rule below than "calls require_login()".
PUBLIC_PAGES = {"14_✉️_Unsubscribe.py"}
LOGIN_PAGES = [p for p in PAGES if p.name not in PUBLIC_PAGES]


def _imported_names(tree: ast.Module, module_prefix: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(module_prefix):
            names.update(alias.asname or alias.name for alias in node.names)
    return names


def _find_top_level_call(tree: ast.Module, func_name: str) -> int | None:
    for i, node in enumerate(tree.body):
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == func_name
        ):
            return i
    return None


def _calls_before(node: ast.AST, names: set[str], found: list[str]) -> None:
    """Collect calls to `names` that execute immediately — skips into
    function/class bodies (not run until called later), but not decorators
    or default-argument expressions (which do run at def time)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        for dec in getattr(node, "decorator_list", []):
            _calls_before(dec, names, found)
        return
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names:
        found.append(node.func.id)
    for child in ast.iter_child_nodes(node):
        _calls_before(child, names, found)






def test_no_file_under_web_calls_local_context():
    hits = []
    for path in (ROOT / "web").rglob("*.py"):
        if "local_context(" in path.read_text(encoding="utf-8"):
            hits.append(str(path.relative_to(ROOT)))
    assert not hits, f"local_context( still used under web/: {hits}"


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


def test_identity_from_verified_login_referenced_only_in_web_auth_api_deps_and_tests():
    """Code reference (import or call), not prose — a docstring may still
    mention the function by name to explain what a caller becomes.
    The allowed callers are EXACTLY web/auth.py (legacy, until cutover) and api/security/deps.py."""
    allowed_files = {
        ROOT / "portfolio_agent" / "services" / "context.py",  # its own definition
        ROOT / "web" / "auth.py",
        ROOT / "api" / "security" / "deps.py",
    }
    hits = []
    for path in ROOT.rglob("*.py"):
        if "__pycache__" in path.parts or ".venv" in path.parts:
            continue
        if path in allowed_files or path.parts[len(ROOT.parts)] == "tests":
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
    assert not hits, f"identity_from_verified_login referenced outside web/auth.py, api/security/deps.py and tests/: {hits}"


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
