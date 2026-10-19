"""Opt-in live retrieval checks on the real index (R-33; D-44 in 12-11).

Marked ``ollama``: deselected by default, run with ``-m ollama``.  Every test
skips with a stated reason when the pinned bge-m3 digest is not installed,
when no non-synthetic active index exists, or when the gold manifest has no
``frozen_at`` (no system outputs before the freeze).  12-11 fills the
real-index runs; this file is the shell that proves the selection refuses to
pass vacuously on this Ollama-less host.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.ollama

LIVE_HOST_ENV = "WSI_LIVE_OLLAMA_HOST"
DEFAULT_LIVE_HOST = "http://127.0.0.1:11434"


def _live_host() -> str:
    return os.environ.get(LIVE_HOST_ENV, DEFAULT_LIVE_HOST)


def _skip_reason() -> str | None:
    """The first unmet live precondition, or ``None`` when the rig is live."""
    import httpx

    try:
        response = httpx.get(f"{_live_host()}/api/tags", timeout=5.0)
    except Exception as exc:  # noqa: BLE001 — any transport failure is a skip
        return f"no live Ollama at {_live_host()}: {type(exc).__name__}"
    if response.status_code != 200:
        return f"live Ollama tags check failed with HTTP {response.status_code}"
    names = set()
    try:
        for entry in response.json().get("models", []):
            names.add(entry.get("model", ""))
            names.add(entry.get("name", ""))
    except ValueError:
        return "live Ollama tags response is not JSON"
    if "bge-m3:567m" not in names:
        return "pinned bge-m3:567m is not installed on the live Ollama"
    return None


def test_real_index_opens_with_pinned_embedder() -> None:
    """The real index opens behind the pinned query embedder (12-11 fills this)."""
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)
    pytest.skip("no non-synthetic active index is asserted here yet (12-11)")


def test_real_dev_runs_provenance_clean() -> None:
    """Dev follow-ups run provenance-clean on the real index (12-11 fills this)."""
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)
    manifest = Path("knowledge/eval/gold_v1/manifest.json")
    pytest.skip("gold manifest has no frozen_at yet (12-11)" if not manifest.is_file() else "dev runs land in 12-11")


def test_real_vi_dev_question_links_and_packs() -> None:
    """A VI dev question links and packs on the real index (12-11 fills this)."""
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)
    pytest.skip("VI live packing lands in 12-11")
