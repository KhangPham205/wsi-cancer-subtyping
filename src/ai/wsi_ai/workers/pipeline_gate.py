"""R-47 pipeline-version gate: no trained-provenance persistence for stale pipelines (D-28).

One implementation used by the API (before any cache lookup), the worker
runners (before ``run_generation``) and Phase 15's report path.

:func:`require_current_pipeline` raises :class:`InferencePipelineStaleError`
(→ HTTP 409 ``inference_pipeline_stale``) when ``result["model_provenance"]``
is trained and either the stored ``pipeline_version`` differs from the
running :data:`INFERENCE_PIPELINE_VERSION` (a missing value counts as stale)
or the running version is below :data:`MIN_PERSISTABLE_PIPELINE_VERSION`
(the 09-02 partial gate in code: if this plan merges before 09-02, no
trained-provenance output can persist at all).

Exempt, always watermarked: synthetic-provenance results (admitted only with
``allow_synthetic_models``; 13 D-08 watermarks them) and test mode.
:func:`pipeline_test_mode` is the one derivation — true only with
``allow_fake_llm`` and (``llm_provider == "fake"`` or
``retriever == "fixture"``); both cases force synthetic watermarked output.

Router-terminal template answers contain no model-derived content, so the
API answers and persists them even for a stale inference: the gate runs
after routing, on the LLM path only (R-47 clarification 2026-09-29).

Standard library plus the torch-free ``inference.results`` version constant
and ``checkpoint`` provenance constants; importing this module must not
import torch.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED
from wsi_ai.workers.errors import InferencePipelineStaleError

__all__ = [
    "MIN_PERSISTABLE_PIPELINE_VERSION",
    "STALE_MESSAGE",
    "pipeline_test_mode",
    "require_current_pipeline",
]

#: The floor below which no trained-provenance output persists (09-02 gate).
MIN_PERSISTABLE_PIPELINE_VERSION = "1.1.0"

#: Fixed user-facing refusal text (no paths, no ids beyond the code).
STALE_MESSAGE = (
    "This analysis was produced by an older inference pipeline; re-run the analysis."
)


def _version_tuple(version: Any) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(version).split("."):
        try:
            parts.append(int(chunk))
        except ValueError:
            return ()
    return tuple(parts)


def pipeline_test_mode(
    *, llm_provider: str, retriever: str, allow_fake_llm: bool
) -> bool:
    """The one R-47 test-mode derivation (D-28).

    True only with ``allow_fake_llm`` and a fake provider or fixture
    retriever; both cases force synthetic watermarked output (13 D-08).
    """
    if not allow_fake_llm:
        return False
    return llm_provider == "fake" or retriever == "fixture"


def require_current_pipeline(result: Mapping[str, Any], *, test_mode: bool) -> None:
    """Refuse a stale trained-provenance result (D-28, R-47).

    Exempts synthetic provenance and test mode. Raises
    :class:`InferencePipelineStaleError` otherwise when the stored
    ``pipeline_version`` differs from the running version (missing counts
    stale) or the running version is below the persistable floor.
    """
    provenance = result.get("model_provenance") if isinstance(result, Mapping) else None
    if provenance != PROVENANCE_TRAINED:
        if provenance == PROVENANCE_SYNTHETIC:
            return
        # Unknown provenance is not this gate's decision (the result gate in
        # the pipeline refuses it as model_unavailable); do not persist-block
        # what the pipeline itself will refuse.
        return
    if test_mode:
        return
    stored = result.get("pipeline_version")
    if stored != INFERENCE_PIPELINE_VERSION:
        raise InferencePipelineStaleError(STALE_MESSAGE)
    running = _version_tuple(INFERENCE_PIPELINE_VERSION)
    floor = _version_tuple(MIN_PERSISTABLE_PIPELINE_VERSION)
    if not running or not floor or running < floor:
        raise InferencePipelineStaleError(STALE_MESSAGE)
