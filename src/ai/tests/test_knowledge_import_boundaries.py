"""Fetch import boundary: `wsi_ai.knowledge.fetch` is reachable only from the CLIs (D-18, D-43).

Acquisition is an explicit operator action (KB-02): app code (backend, workers,
index builds) must never import the fetchers.  An AST scan enforces that only
``wsi_ai/knowledge/sources.py``, ``wsi_ai/knowledge/cli.py`` and (from 11-15)
``wsi_ai/knowledge/testing/synthetic.py`` — the latter for ``pin_file`` only —
import ``wsi_ai.knowledge.fetch``.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WSI_ROOT = REPO / "src" / "ai" / "wsi_ai"
APP_ROOT = REPO / "src" / "backend" / "app"

#: The only modules allowed to import ``wsi_ai.knowledge.fetch`` (a ceiling, and
#: ``sources.py`` must always be among the actual importers so the scan is not
#: vacuous).
ALLOWED_IMPORTERS = frozenset(
    {
        "src/ai/wsi_ai/knowledge/sources.py",
        "src/ai/wsi_ai/knowledge/cli.py",
        "src/ai/wsi_ai/knowledge/testing/synthetic.py",
    }
)


def _fetch_imports(path: Path) -> list[str]:
    """The ``wsi_ai.knowledge.fetch`` imports in *path* (empty when none)."""
    tree = ast.parse(path.read_bytes(), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "wsi_ai.knowledge.fetch" or alias.name.startswith(
                    "wsi_ai.knowledge.fetch."
                ):
                    found.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module == "wsi_ai.knowledge.fetch":
                found.append(f"from {node.module} import ...")
            elif node.module == "wsi_ai.knowledge" and any(
                alias.name == "fetch" for alias in node.names
            ):
                found.append("from wsi_ai.knowledge import fetch")
    return found


def _importers() -> dict[str, list[str]]:
    offenders: dict[str, list[str]] = {}
    for root in (WSI_ROOT, APP_ROOT):
        for path in sorted(root.rglob("*.py")):
            names = _fetch_imports(path)
            if names:
                offenders[path.relative_to(REPO).as_posix()] = names
    return offenders


def test_fetch_only_reachable_from_cli() -> None:
    offenders = _importers()
    assert "src/ai/wsi_ai/knowledge/sources.py" in offenders
    assert set(offenders) <= ALLOWED_IMPORTERS, offenders


def test_synthetic_may_use_only_pin_file() -> None:
    import pytest

    target = WSI_ROOT / "knowledge" / "testing" / "synthetic.py"
    if not target.is_file():
        pytest.skip("the synthetic corpus lands in 11-15")
    tree = ast.parse(target.read_bytes(), filename=str(target))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "wsi_ai.knowledge.fetch":
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "wsi_ai.knowledge.fetch":
                    names.add("*module*")
    assert names <= {"pin_file"}, names
