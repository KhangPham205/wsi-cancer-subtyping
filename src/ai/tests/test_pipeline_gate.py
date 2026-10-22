"""R-47 pipeline gate: helper, floor, shared-fixture cases (14-02 Task 2, D-28)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
from wsi_ai.workers.errors import InferencePipelineStaleError
from wsi_ai.workers.pipeline_gate import (
    MIN_PERSISTABLE_PIPELINE_VERSION,
    STALE_MESSAGE,
    pipeline_test_mode,
    require_current_pipeline,
)

FIXTURE = Path(__file__).parent / "fixtures" / "inference_pipeline_versions.json"


def _cases() -> dict[str, dict]:
    data = json.loads(FIXTURE.read_bytes())
    assert data["schema"] == "inference-pipeline-cases/1.0"
    return {case["case_id"]: case for case in data["cases"]}


def test_pipeline_test_mode_helper():
    assert pipeline_test_mode(llm_provider="fake", retriever="graphrag", allow_fake_llm=True) is True
    assert pipeline_test_mode(llm_provider="ollama", retriever="fixture", allow_fake_llm=True) is True
    assert pipeline_test_mode(llm_provider="fake", retriever="fixture", allow_fake_llm=False) is False
    assert pipeline_test_mode(llm_provider="ollama", retriever="graphrag", allow_fake_llm=True) is False
    assert pipeline_test_mode(llm_provider="ollama", retriever="graphrag", allow_fake_llm=False) is False


def test_minimum_version_is_current():
    """The 09-02 partial gate is satisfied: the floor equals the running version (1.1.0)."""
    assert MIN_PERSISTABLE_PIPELINE_VERSION == "1.1.0"
    assert INFERENCE_PIPELINE_VERSION == "1.1.0"
    assert STALE_MESSAGE.strip()


def test_shared_fixture_stale_1_0_0_refused():
    """The 1.0.0 real-provenance case refuses (no test mode)."""
    case = _cases()["real_stale_1_0_0"]
    assert case["expected_phase14"] == "409 inference_pipeline_stale"
    with pytest.raises(InferencePipelineStaleError):
        require_current_pipeline(case["result"], test_mode=False)


def test_shared_fixture_current_1_1_0_persists():
    """The current 1.1.0 real-provenance case is accepted and persisted."""
    case = _cases()["real_current_1_1_0"]
    assert case["expected_phase14"] == "persist"
    require_current_pipeline(case["result"], test_mode=False)


def test_shared_fixture_synthetic_exempt_and_watermarked():
    """The synthetic case is exempt from the gate (watermarking is the pipeline's job)."""
    case = _cases()["synthetic_1_0_0"]
    assert case["expected_phase14"] == "persist_watermarked"
    require_current_pipeline(case["result"], test_mode=False)
    require_current_pipeline(case["result"], test_mode=True)


def test_missing_pipeline_version_counts_stale():
    result = dict(_cases()["real_current_1_1_0"]["result"])
    del result["pipeline_version"]
    with pytest.raises(InferencePipelineStaleError):
        require_current_pipeline(result, test_mode=False)


def test_test_mode_exempts_stale_trained():
    result = _cases()["real_stale_1_0_0"]["result"]
    require_current_pipeline(result, test_mode=True)


def test_unknown_provenance_is_not_this_gate():
    result = dict(_cases()["real_current_1_1_0"]["result"])
    result["model_provenance"] = "not_a_provenance"
    require_current_pipeline(result, test_mode=False)


def test_module_import_is_torch_free():
    proc = subprocess.run(
        [sys.executable, "-c",
         "import sys, wsi_ai.workers.pipeline_gate; "
         "bad=[m for m in sys.modules if m.split('.')[0] in "
         "('torch','torchvision','timm','qdrant_client')]; "
         "assert not bad, bad"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
