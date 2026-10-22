"""Import guards for ``wsi_ai.evaluation`` (Phase 17, D-06; 17-05).

Two rules, both discovered dynamically so every module Phase 17 adds later is covered without editing this file:

* importing any evaluation module except ``nli_mdeberta`` pulls in none of torch, transformers, qdrant_client,
  weasyprint, timm or sentence_transformers (clean subprocess, ``WSI_*`` stripped);
* no evaluation module except ``parity.py`` imports ``wsi_ai.generation.safety`` or ``wsi_ai.generation.replay``,
  because a filter must not evaluate itself.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = AI_ROOT / "wsi_ai" / "evaluation"

HEAVY = ("torch", "transformers", "qdrant_client", "weasyprint", "timm", "sentence_transformers")
HEAVY_ALLOWED_MODULES = frozenset({"nli_mdeberta"})
SELF_EVALUATION_ALLOWED = frozenset({"parity"})
FILTER_MODULES = ("wsi_ai.generation.safety", "wsi_ai.generation.replay")


def _evaluation_modules() -> list[Path]:
    return sorted(p for p in EVAL_DIR.glob("*.py") if p.name != "__init__.py")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def _is_filter_module(name: str) -> bool:
    return any(name == target or name.startswith(target + ".") for target in FILTER_MODULES)


def _imported_filter_modules(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(a.name for a in node.names if _is_filter_module(a.name))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if _is_filter_module(node.module):
                found.append(node.module)
            elif node.module == "wsi_ai.generation":
                found.extend(
                    f"wsi_ai.generation.{a.name}" for a in node.names if _is_filter_module(f"wsi_ai.generation.{a.name}")
                )
    return found


def test_evaluation_modules_discovered() -> None:
    names = {p.stem for p in _evaluation_modules()}
    assert {"records", "run_manifest", "metrics", "stats"} <= names


def test_evaluation_modules_import_no_heavy_packages() -> None:
    modules = [f"wsi_ai.evaluation.{p.stem}" for p in _evaluation_modules() if p.stem not in HEAVY_ALLOWED_MODULES]
    assert modules, "no evaluation modules discovered"
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name)\n"
        f"bad = sorted(m for m in {HEAVY!r} if m in sys.modules)\n"
        "print('HEAVY:' + ','.join(bad))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=300, cwd=str(AI_ROOT)
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().splitlines()[-1] == "HEAVY:", result.stdout[-500:]


def test_evaluators_do_not_import_generation_safety() -> None:
    offenders: dict[str, list[str]] = {}
    for path in _evaluation_modules():
        if path.stem in SELF_EVALUATION_ALLOWED:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bad = _imported_filter_modules(tree)
        if bad:
            offenders[path.name] = sorted(set(bad))
    assert offenders == {}, f"evaluation modules import the filter they evaluate: {offenders}"


def test_self_evaluation_rule_detects_the_forbidden_forms() -> None:
    for source in (
        "import wsi_ai.generation.safety",
        "import wsi_ai.generation.safety.engine as e",
        "from wsi_ai.generation.safety import rules",
        "from wsi_ai.generation.safety.rules import X",
        "from wsi_ai.generation import replay",
        "from wsi_ai.generation.replay import replay_audit",
        "def f():\n    from wsi_ai.generation import safety",
    ):
        assert _imported_filter_modules(ast.parse(source)), source
    for source in (
        "import wsi_ai.generation.providers",
        "from wsi_ai.generation import pipeline",
        "from wsi_ai.generation.safety_texts import load",
        "import wsi_ai.evaluation.records",
    ):
        assert not _imported_filter_modules(ast.parse(source)), source
