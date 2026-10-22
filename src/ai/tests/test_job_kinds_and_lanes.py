"""Job-kind registry, lanes, priorities and scope (14-01 D-04).

D-04 truth: exactly 5 registered kinds with lanes gpu/gpu/gpu/gpu/cpu and
priorities 0/0/10/20/10; unknown names raise ``UnknownJobKindError`` (code
``unknown_job_kind``); ``lane_of`` of an unknown type returns ``gpu``; scope
``global`` holds iff ``slide_id`` equals the global sentinel.
"""

from __future__ import annotations

import pytest
from wsi_ai.workers import analysis_worker
from wsi_ai.workers.errors import KNOWN_ERROR_CODES, PUBLIC_MESSAGES, UnknownJobKindError
from wsi_ai.workers.job_kinds import (
    GLOBAL_SLIDE_ID,
    JOB_FEATURE_EXTRACTION,
    JOB_INFERENCE,
    JOB_KINDS,
    JOB_TYPES,
    LANES,
    YIELD_MIN_PRIORITY,
    JobKind,
    get_job_kind,
    kinds_for_lane,
    lane_of,
    validate_scope,
)


def test_exactly_five_kinds_with_lanes_and_priorities():
    assert list(JOB_KINDS) == [
        "feature_extraction",
        "inference",
        "insight_report",
        "insight_followup",
        "report_pdf",
    ]
    assert [JOB_KINDS[name].lane for name in JOB_KINDS] == ["gpu", "gpu", "gpu", "gpu", "cpu"]
    assert [JOB_KINDS[name].priority for name in JOB_KINDS] == [0, 0, 10, 20, 10]


def test_kind_details_and_runners():
    assert LANES == ("gpu", "cpu")
    assert YIELD_MIN_PRIORITY == 10
    assert GLOBAL_SLIDE_ID == "global"
    assert JOB_KINDS["feature_extraction"].scope == "slide"
    assert JOB_KINDS["feature_extraction"].holds_gpu_lease is True
    assert JOB_KINDS["feature_extraction"].unloads_ollama is True
    assert JOB_KINDS["feature_extraction"].torch_free is False
    assert JOB_KINDS["inference"].torch_free is False
    for name in ("insight_report", "insight_followup"):
        kind = JOB_KINDS[name]
        assert kind.holds_gpu_lease is True and kind.unloads_ollama is False
        assert kind.torch_free is True and kind.scope == "slide"
    report = JOB_KINDS["report_pdf"]
    assert report.holds_gpu_lease is False and report.torch_free is True
    assert JOB_KINDS["feature_extraction"].runner == (
        "wsi_ai.workers.analysis_worker:run_feature_extraction_job"
    )
    assert JOB_KINDS["inference"].runner == "wsi_ai.workers.analysis_worker:run_inference_job"
    assert JOB_KINDS["insight_report"].runner == (
        "wsi_ai.workers.assistant_jobs:run_insight_report_job"
    )
    assert JOB_KINDS["insight_followup"].runner == (
        "wsi_ai.workers.assistant_jobs:run_insight_followup_job"
    )
    assert JOB_KINDS["report_pdf"].runner == "wsi_ai.reporting.job:run_report_pdf_job"


def test_unknown_kind_raises_with_code():
    with pytest.raises(UnknownJobKindError) as exc_info:
        get_job_kind("no_such_kind")
    assert exc_info.value.error_code == "unknown_job_kind"
    assert isinstance(exc_info.value, ValueError)
    assert "unknown_job_kind" in KNOWN_ERROR_CODES
    assert PUBLIC_MESSAGES["unknown_job_kind"]


def test_kinds_for_lane_and_lane_of():
    assert set(kinds_for_lane("gpu")) == {
        "feature_extraction",
        "inference",
        "insight_report",
        "insight_followup",
    }
    assert kinds_for_lane("cpu") == ("report_pdf",)
    assert lane_of("feature_extraction") == "gpu"
    assert lane_of("report_pdf") == "cpu"
    assert lane_of("definitely_not_a_kind") == "gpu"  # conservative default


def test_validate_scope_sentinel_biconditional():
    slide_kind = JOB_KINDS["inference"]
    validate_scope(slide_kind, "slide_abc123")
    with pytest.raises(ValueError):
        validate_scope(slide_kind, GLOBAL_SLIDE_ID)
    global_kind = JobKind(
        name="test_global",
        lane="cpu",
        priority=0,
        scope="global",
        holds_gpu_lease=False,
        unloads_ollama=False,
        torch_free=True,
        runner="tests.helper:fn",
    )
    validate_scope(global_kind, GLOBAL_SLIDE_ID)
    with pytest.raises(ValueError):
        validate_scope(global_kind, "slide_abc123")


def test_legacy_constants_reexported():
    assert analysis_worker.JOB_FEATURE_EXTRACTION == JOB_FEATURE_EXTRACTION == "feature_extraction"
    assert analysis_worker.JOB_INFERENCE == JOB_INFERENCE == "inference"
    assert analysis_worker.JOB_TYPES == JOB_TYPES == tuple(JOB_KINDS)


def test_job_kinds_import_is_torch_free():
    """The registry (and the error taxonomy) import with torch absent (D-04)."""
    import subprocess
    import sys

    script = (
        "import sys; "
        "import wsi_ai.workers.job_kinds, wsi_ai.workers.errors; "
        "heavy = [m for m in "
        "('torch', 'torchvision', 'timm', 'qdrant_client', 'weasyprint', 'transformers') "
        "if m in sys.modules]; "
        "assert not heavy, heavy; print('OK')"
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]
