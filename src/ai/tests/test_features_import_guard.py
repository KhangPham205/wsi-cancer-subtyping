"""ENC-04: the torch-free Phase 8 modules import with torch, timm and the weight loaders absent.

The FastAPI process imports several of these modules (encoder specs, the feature store, the weights helpers, the
job store, the cohort batch helpers, ``runtime.paths``/``runtime.memory``) and must never pull in PyTorch. Each module
is imported in its own clean interpreter in which an import hook makes ``torch``, ``torchvision``, ``timm``,
``safetensors`` and ``huggingface_hub`` genuinely unimportable, and ``sys.modules`` is checked afterwards, so a
module cannot hide a heavy import behind ``try``/``except ImportError``.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]

HEAVY = ("torch", "torchvision", "timm", "safetensors", "huggingface_hub")

TORCH_FREE_MODULES = (
    "wsi_ai.features.encoder_specs",
    "wsi_ai.features.feature_store",
    "wsi_ai.features.weights",
    "wsi_ai.features.multi_encoder_benchmark",
    "wsi_ai.workers.analysis_worker",
    "wsi_ai.workers.job_store",
    "wsi_ai.datasets.cohort_batch",
    "wsi_ai.runtime.paths",
    "wsi_ai.runtime.memory",
)

_BLOCKER = f"""
import importlib
import importlib.abc
import sys

BLOCKED = {HEAVY!r}


class _BlockHeavy(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError("blocked heavy import: " + name)
        return None


sys.meta_path.insert(0, _BlockHeavy())
"""


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    return env


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120, check=False
    )


def _module_exists(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


@pytest.mark.parametrize("module", TORCH_FREE_MODULES)
def test_torch_free_modules_import_without_torch_or_timm(module: str) -> None:
    # a renamed or deleted module must fail the guard, never silently skip it (WR-08)
    assert _module_exists(module), f"{module} is listed as torch-free but does not exist: update TORCH_FREE_MODULES"
    code = (
        _BLOCKER
        + f"importlib.import_module({module!r})\n"
        + "leaked = sorted(m for m in BLOCKED if m in sys.modules)\n"
        + "assert not leaked, f'heavy modules loaded: {leaked}'\n"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr[-2000:]


def test_import_guard_really_blocks_heavy_modules() -> None:
    """Negative control: with the hook installed a direct heavy import fails, so the guard has teeth."""
    for heavy in HEAVY:
        result = _run(_BLOCKER + f"importlib.import_module({heavy!r})\n")
        assert result.returncode != 0 and "blocked heavy import" in result.stderr, heavy
