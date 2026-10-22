"""experiments/verify_inference.py: the artifact check used on real data (09-06, FUS-02, R-25).

Artifacts are built by hand under the isolation fixture's ``WSI_PROCESSED_DIR`` (``tmp_path / "processed"``) and the
script runs as a subprocess, the repository convention for CLIs. No model, encoder or GPU is involved.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import h5py
import pytest
from test_inference_results_v11 import (
    CLASS_NAMES,
    INFERENCE_ID,
    N_PATCHES,
    SLIDE_ID,
    write_artifacts,
)
from wsi_ai.inference.results import (
    ATTN_CLASS_CONTRIBUTION,
    INFERENCE_ATTENTION,
    INFERENCE_RESULT,
    inference_dir,
)

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "verify_inference.py"


def run_cli(*args: str, cwd: Path | None = None, **env_over: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)  # keeps the isolation fixture's WSI_PROCESSED_DIR
    env.update(env_over)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=120, check=False,
        env=env, cwd=cwd,
    )


@pytest.fixture
def processed() -> Path:
    path = Path(os.environ["WSI_PROCESSED_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_valid_artifacts_exit_zero_with_report(processed, tmp_path):
    write_artifacts(processed)
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    proc = run_cli("--inference-id", INFERENCE_ID, cwd=cwd)  # no --processed-dir: WSI_PROCESSED_DIR is used (R-25)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["inference_id"] == INFERENCE_ID and out["slide_id"] == SLIDE_ID
    assert out["processed_dir"] == str(processed.resolve()) and Path(out["processed_dir"]).is_absolute()
    for key in ("inference_dir", "attention_path", "result_path"):
        assert Path(out[key]).is_absolute()
    assert out["attention_path"].endswith(INFERENCE_ATTENTION) and out["result_path"].endswith(INFERENCE_RESULT)
    assert out["report"]["ok"] is True and out["report"]["rows"] == N_PATCHES
    assert out["report"]["has_class_contribution"] is True and out["report"]["logits_match_result"] is True
    assert set(out["model_confidence"]) == {"value", "calibrated"}
    assert out["model_confidence"]["calibrated"] is False  # the hand-written result has no calibration block
    assert proc.stderr == ""


def test_explicit_processed_dir_and_slide_id(tmp_path):
    other = tmp_path / "other_processed"
    other.mkdir()
    write_artifacts(other)
    proc = run_cli(
        "--processed-dir", str(other), "--inference-id", INFERENCE_ID, "--slide-id", SLIDE_ID,
        WSI_PROCESSED_DIR=str(tmp_path / "does_not_exist"),
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["processed_dir"] == str(other.resolve())


def test_corrupted_residual_exits_one(processed):
    write_artifacts(processed, residual_cell=0.01)
    proc = run_cli("--inference-id", INFERENCE_ID)
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    assert out["report"]["ok"] is False
    assert out["report"]["contribution_residual_max"] == pytest.approx(0.01, abs=1e-5)
    assert any("column sums differ from the logits" in p for p in out["report"]["problems"])


def test_edited_attention_file_is_detected(processed):
    """T-09-12: an edited attention.h5 does not pass just because it is a well-formed file."""
    write_artifacts(processed)
    path = inference_dir(processed, SLIDE_ID, INFERENCE_ID) / INFERENCE_ATTENTION
    with h5py.File(path, "r+") as f:
        f[ATTN_CLASS_CONTRIBUTION][1, 1] += 0.5
    proc = run_cli("--inference-id", INFERENCE_ID)
    assert proc.returncode == 1 and json.loads(proc.stdout)["report"]["ok"] is False


def test_unknown_id_not_found_and_invalid_id_usage_error(processed):
    write_artifacts(processed)
    unknown = run_cli("--inference-id", "inf_fedcba9876543210")
    assert unknown.returncode == 1 and unknown.stdout == ""
    assert json.loads(unknown.stderr)["error"] == "not_found"

    for bad in ("inf_XYZ", "../../etc/passwd", "inf_0123456789abcdef0", "feat_0123456789abcdef"):
        proc = run_cli("--inference-id", bad)
        assert proc.returncode == 2, bad
        assert json.loads(proc.stderr)["error"] == "invalid_inference_id"

    traversal = run_cli("--inference-id", INFERENCE_ID, "--slide-id", "../" + SLIDE_ID)
    assert traversal.returncode == 2 and json.loads(traversal.stderr)["error"] == "invalid_slide_id"
    wrong_slide = run_cli("--inference-id", INFERENCE_ID, "--slide-id", "slide_ffffffffffffffff")
    assert wrong_slide.returncode == 1 and json.loads(wrong_slide.stderr)["error"] == "not_found"


def test_scan_finds_slide_and_two_matches_are_ambiguous(processed):
    write_artifacts(processed, slide_id="slide_aaaaaaaaaaaaaaaa")
    write_artifacts(processed, slide_id="slide_bbbbbbbbbbbbbbbb", inference_id="inf_1111111111111111")
    found = run_cli("--inference-id", "inf_1111111111111111")
    assert found.returncode == 0, found.stderr
    assert json.loads(found.stdout)["slide_id"] == "slide_bbbbbbbbbbbbbbbb"

    write_artifacts(processed, slide_id="slide_cccccccccccccccc", inference_id="inf_1111111111111111")
    ambiguous = run_cli("--inference-id", "inf_1111111111111111")
    assert ambiguous.returncode == 1 and json.loads(ambiguous.stderr)["error"] == "ambiguous"
    disambiguated = run_cli("--inference-id", "inf_1111111111111111", "--slide-id", "slide_cccccccccccccccc")
    assert disambiguated.returncode == 0, disambiguated.stderr


def test_relative_wsi_processed_dir_is_a_usage_error():
    proc = run_cli("--inference-id", INFERENCE_ID, WSI_PROCESSED_DIR="relative/processed")
    assert proc.returncode == 2
    assert json.loads(proc.stderr)["error"] == "config"


def test_calibrated_confidence_is_reported(processed):
    write_artifacts(processed)
    result_path = inference_dir(processed, SLIDE_ID, INFERENCE_ID) / INFERENCE_RESULT
    result = json.loads(result_path.read_text())
    result["predicted_class"] = CLASS_NAMES[0]
    result["class_probabilities"] = {CLASS_NAMES[0]: 0.9, CLASS_NAMES[1]: 0.1}
    result["calibrated_class_probabilities"] = {CLASS_NAMES[0]: 0.7, CLASS_NAMES[1]: 0.3}
    result_path.write_text(json.dumps(result))
    out = json.loads(run_cli("--inference-id", INFERENCE_ID).stdout)
    assert out["model_confidence"] == {"value": 0.7, "calibrated": True}


def test_verify_inference_is_torch_free_and_calls_the_shared_verifier():
    text = SCRIPT.read_text()
    assert "verify_inference_artifacts" in text and "model_confidence(" in text
    assert "import torch" not in text and "import h5py" not in text  # no second HDF5 reader
