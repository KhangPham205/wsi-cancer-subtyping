"""API-safe import guard: the eight modules stay light (D-01)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]

#: 11-21 appends `index_files`; 11-18 appended `payload`.
API_SAFE_MODULES = [
    "wsi_ai.text.normalize",
    "wsi_ai.knowledge.errors",
    "wsi_ai.knowledge.settings",
    "wsi_ai.knowledge.canonical",
    "wsi_ai.knowledge.ids",
    "wsi_ai.knowledge.registry",
    "wsi_ai.knowledge.glossary",
    "wsi_ai.knowledge.payload",
    "wsi_ai.knowledge.index_files",
]

FORBIDDEN = ("torch", "numpy", "httpx", "qdrant_client", "networkx", "bs4", "lxml", "pypdf")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


@pytest.mark.parametrize("module", API_SAFE_MODULES)
def test_api_safe_modules_light(module: str) -> None:
    code = (
        f"import sys; import {module}; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_api_safe_module_list_length():
    assert len(API_SAFE_MODULES) == 9
