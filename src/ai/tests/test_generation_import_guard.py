"""Generation import guard: every ``wsi_ai.generation`` module stays torch-free (D-02).

Structural honesty note: these are import-structure tests over the committed
source tree.  They assert nothing about runtime speed, model quality, or any
performance claim — synthetic or otherwise.  They must never be cited as
performance evidence.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[1]
GENERATION_ROOT = AI_ROOT / "wsi_ai" / "generation"

#: D-02: importing any ``wsi_ai.generation`` module must never pull these in.
FORBIDDEN = (
    "torch",
    "torchvision",
    "timm",
    "qdrant_client",
    "weasyprint",
    "transformers",
    "sentence_transformers",
    "safetensors.torch",
    "wsi_ai.retrieval",
)

#: R-50: no module under ``wsi_ai.generation`` may touch evidence file I/O.
FORBIDDEN_EVIDENCE_NAMES = frozenset({"write_evidence_json", "read_evidence_json"})
FORBIDDEN_EVIDENCE_LITERAL = "evidence.json"


def _generation_modules() -> list[str]:
    """Dotted names of every module under ``wsi_ai/generation`` (excluding tests/data)."""
    modules: list[str] = []
    for path in sorted(GENERATION_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(AI_ROOT).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        modules.append(".".join(parts))
    return modules


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def test_generation_modules_light() -> None:
    modules = _generation_modules()
    assert modules, "no wsi_ai.generation modules discovered"
    assert "wsi_ai.generation" in modules
    imports = "; ".join(f"import {m}" for m in modules)
    code = (
        f"{imports}; import sys; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_generation_allowlisted_leaves_may_be_present() -> None:
    """The D-02 allowlist (``wsi_ai.evidence_io``, ``wsi_ai.text.normalize``) is permitted."""
    code = (
        "import wsi_ai.generation, wsi_ai.generation.safety_texts; "
        "import sys; "
        "present = [m for m in ('wsi_ai.evidence_io', 'wsi_ai.text.normalize') if m in sys.modules]; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def _evidence_file_io_refs(path: Path) -> list[str]:
    """``write_evidence_json``/``read_evidence_json`` refs or the ``evidence.json`` literal."""
    tree = ast.parse(path.read_bytes(), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_EVIDENCE_NAMES:
            found.append(f"attribute {node.attr}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_EVIDENCE_NAMES:
            found.append(f"name {node.id}")
        elif isinstance(node, ast.Constant) and node.value == FORBIDDEN_EVIDENCE_LITERAL:
            found.append(f"literal {FORBIDDEN_EVIDENCE_LITERAL!r}")
    return found


def test_generation_does_no_evidence_file_io() -> None:
    """R-50: Phase 13 builds and hashes packs but never reads or writes ``evidence.json``."""
    offenders: dict[str, list[str]] = {}
    for path in sorted(GENERATION_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        refs = _evidence_file_io_refs(path)
        if refs:
            offenders[path.relative_to(AI_ROOT).as_posix()] = refs
    assert not offenders, offenders
