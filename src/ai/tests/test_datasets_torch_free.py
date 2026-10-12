"""D-01: ``wsi_ai.privacy`` and the ``wsi_ai.datasets`` modules import without heavy dependencies.

The FastAPI process imports ``wsi_ai.slide_identity`` (which imports ``wsi_ai.privacy``) and later
``wsi_ai.datasets.tcga_nsclc``; neither may pull in PyTorch, an HTTP client or OpenSlide.  Every
module is checked in its own fresh interpreter so one module cannot hide another's imports.
"""

from __future__ import annotations

import os
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import wsi_ai.datasets

AI_ROOT = Path(__file__).resolve().parents[1]

HEAVY = ("torch", "timm", "qdrant_client", "transformers", "weasyprint")
HEAVY_FOR_API = (*HEAVY, "httpx", "openslide")

#: Modules that must stay stdlib-only (plus ``wsi_ai`` itself); later Phase 6 plans add more of them.
STDLIB_ONLY = {
    "privacy",
    "datasets",
    "datasets.errors",
    "datasets.tcga_nsclc",
    "datasets.institutions",
    "datasets.cohort_io",
    "datasets.tiff_header",
    "datasets.selection",
    "datasets.replacement",
}

DATASET_MODULES = sorted(m.name for m in pkgutil.iter_modules(wsi_ai.datasets.__path__))
MODULES = ["wsi_ai.privacy", *(f"wsi_ai.datasets.{name}" for name in DATASET_MODULES)]


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    return env


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120, check=False)


def test_expected_modules_are_collected() -> None:
    for required in ("errors", "tcga_nsclc"):
        assert required in DATASET_MODULES
    assert "wsi_ai.privacy" in MODULES


@pytest.mark.parametrize("module", MODULES)
def test_datasets_modules_import_no_heavy_deps(module: str) -> None:
    code = (
        f"import sys; import {module}; "
        f"bad = [m for m in {HEAVY!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr[-2000:]


def test_privacy_and_tcga_texts_import_no_http_or_openslide() -> None:
    code = (
        "import sys; import wsi_ai.privacy, wsi_ai.datasets.tcga_nsclc; "
        f"bad = [m for m in {HEAVY_FOR_API!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr[-2000:]


@pytest.mark.parametrize("module", [m for m in MODULES if m.removeprefix("wsi_ai.") in STDLIB_ONLY])
def test_stdlib_only_modules_import_only_stdlib(module: str) -> None:
    code = (
        "import sys; before = set(sys.modules); "
        f"import {module}; "
        "new = {m.split('.')[0] for m in set(sys.modules) - before}; "
        "extra = sorted(n for n in new if n not in sys.stdlib_module_names and n != 'wsi_ai'); "
        "assert not extra, f'non-stdlib imports: {extra}'"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr[-2000:]
