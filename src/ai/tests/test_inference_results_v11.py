"""Attention 1.1 reader and artifact verifier (09-06, D-17): torch-free, strict, hand-written fixtures.

Every artifact here is built by hand in ``tmp_path`` (no model, no encoder), so the reader and verifier are
exercised exactly as the API process and ``experiments/verify_inference.py`` use them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np
import pytest
from wsi_ai.inference.results import (
    ATTENTION_SCHEMA_VERSION,
    ATTN_ATTENTION,
    ATTN_CHANNEL_GATE_MEAN,
    ATTN_CLASS_CONTRIBUTION,
    ATTN_LOGITS,
    INFERENCE_ATTENTION,
    INFERENCE_PIPELINE_VERSION,
    INFERENCE_RESULT,
    bag_feature_key,
    compute_inference_id,
    inference_dir,
    load_attention_arrays,
    load_inference_result,
    verify_inference_artifacts,
)
from wsi_ai.privacy import scan_public_payload

AI_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_CASES_FILE = AI_ROOT / "tests" / "fixtures" / "inference_pipeline_versions.json"
SLIDE_ID = "slide_0123456789abcdef"
INFERENCE_ID = "inf_0123456789abcdef"
CLASS_NAMES = ["LUAD", "LUSC"]
N_PATCHES = 6


def write_artifacts(
    processed_dir: Path,
    *,
    slide_id: str = SLIDE_ID,
    inference_id: str = INFERENCE_ID,
    n: int = N_PATCHES,
    schema_version: str | None = ATTENTION_SCHEMA_VERSION,
    with_contribution: bool = True,
    with_result: bool = True,
    residual_cell: float = 0.0,
) -> dict[str, np.ndarray]:
    """A valid schema-1.1 pair: contributions whose column sums equal the logits, softmax-like attention."""
    rng = np.random.default_rng(7)
    attention = rng.random(n).astype(np.float64)
    attention /= attention.sum()
    contribution = rng.normal(size=(n, len(CLASS_NAMES)))
    logits = contribution.sum(axis=0)
    contribution = contribution.astype(np.float32)
    logits = logits.astype(np.float32)
    contribution[0, 0] += np.float32(residual_cell)  # corrupt one cell on request

    directory = inference_dir(processed_dir, slide_id, inference_id)
    directory.mkdir(parents=True)
    with h5py.File(directory / INFERENCE_ATTENTION, "w") as f:
        f.create_dataset(ATTN_ATTENTION, data=attention.astype(np.float32))
        if with_contribution:
            f.create_dataset(ATTN_CLASS_CONTRIBUTION, data=contribution)
        f.create_dataset(ATTN_LOGITS, data=logits)
        f.attrs["inference_id"] = inference_id
        f.attrs["pipeline_version"] = INFERENCE_PIPELINE_VERSION
        f.attrs["class_names"] = json.dumps(CLASS_NAMES)
        if schema_version is not None:
            f.attrs["schema_version"] = schema_version
    if with_result:
        result = {
            "inference_id": inference_id,
            "status": "completed",
            "slide_id": slide_id,
            "class_names": CLASS_NAMES,
            "predicted_class": CLASS_NAMES[0],
            "predicted_index": 0,
            "class_probabilities": {CLASS_NAMES[0]: 0.75, CLASS_NAMES[1]: 0.25},
            "class_logits": {name: float(logits[i]) for i, name in enumerate(CLASS_NAMES)},
            "has_class_contribution": with_contribution,
            "patch_count": n,
            "pipeline_version": INFERENCE_PIPELINE_VERSION,
        }
        (directory / INFERENCE_RESULT).write_text(json.dumps(result))
    return {"attention": attention, "contribution": contribution, "logits": logits}


def test_attention_reader_torch_free(tmp_path):
    """The reader runs in an interpreter where torch cannot be imported, and torch is never in sys.modules."""
    write_artifacts(tmp_path)
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('torch', 'torchvision', 'timm'):\n"
        "            raise ImportError('blocked heavy import: ' + name)\n"
        "        return None\n"
        "sys.meta_path.insert(0, Block())\n"
        "from pathlib import Path\n"
        "from wsi_ai.inference.results import load_attention_arrays, verify_inference_artifacts\n"
        f"data = load_attention_arrays(Path({str(tmp_path)!r}), {SLIDE_ID!r}, {INFERENCE_ID!r})\n"
        "assert data is not None and data['attrs']['schema_version'] == '1.1'\n"
        "assert data['class_contribution'].shape == (6, 2)\n"
        f"report = verify_inference_artifacts(Path({str(tmp_path)!r}), {SLIDE_ID!r}, {INFERENCE_ID!r})\n"
        "assert report['ok'], report['problems']\n"
        "assert 'torch' not in sys.modules\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=False, timeout=120)
    assert proc.returncode == 0, proc.stderr


def test_attention_reader_returns_arrays_and_decoded_attrs(tmp_path):
    truth = write_artifacts(tmp_path)
    data = load_attention_arrays(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert data is not None
    assert np.array_equal(data[ATTN_CLASS_CONTRIBUTION], truth["contribution"])
    assert np.array_equal(data[ATTN_LOGITS], truth["logits"])
    assert data["attrs"]["schema_version"] == "1.1"
    assert json.loads(data["attrs"]["class_names"]) == CLASS_NAMES
    only = load_attention_arrays(tmp_path, SLIDE_ID, INFERENCE_ID, datasets=[ATTN_LOGITS, ATTN_CHANNEL_GATE_MEAN])
    assert set(only) == {ATTN_LOGITS, "attrs"}  # a dataset the file lacks is simply absent


def test_verify_inference_artifacts_detects_bad_residual(tmp_path):
    write_artifacts(tmp_path, residual_cell=0.01)
    report = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID, expected_patch_count=N_PATCHES)
    assert report["ok"] is False
    assert report["contribution_residual_max"] == pytest.approx(0.01, abs=1e-5)
    assert any("column sums differ from the logits" in p for p in report["problems"])


def test_verify_inference_artifacts_ok_and_missing(tmp_path):
    write_artifacts(tmp_path)
    report = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID, expected_patch_count=N_PATCHES)
    assert report["ok"] is True and report["problems"] == []
    assert report["rows"] == N_PATCHES and report["schema_version"] == "1.1"
    assert report["attention_sum"] == pytest.approx(1.0, abs=1e-6)
    assert report["has_class_contribution"] is True and report["logits_match_result"] is True
    assert report["contribution_residual_max"] <= 1e-5
    assert set(report) == {
        "pipeline_version", "schema_version", "rows", "attention_sum", "has_class_contribution",
        "contribution_residual_max", "logits_match_result", "ok", "problems",
    }

    unknown = "inf_fedcba9876543210"
    assert load_attention_arrays(tmp_path, SLIDE_ID, unknown) is None
    missing = verify_inference_artifacts(tmp_path, SLIDE_ID, unknown)
    assert missing["ok"] is False
    assert any("attention.h5 is missing" in p for p in missing["problems"])
    assert any("result.json is missing" in p for p in missing["problems"])

    for bad_id in ("../../etc/passwd", "inf_XYZ", "inf_0123456789abcdef/../x", ""):
        assert load_attention_arrays(tmp_path, SLIDE_ID, bad_id) is None
        assert verify_inference_artifacts(tmp_path, SLIDE_ID, bad_id)["ok"] is False
    for bad_slide in ("..", "a/b", "", "../" + SLIDE_ID):
        assert load_attention_arrays(tmp_path, bad_slide, INFERENCE_ID) is None


@pytest.mark.parametrize(
    ("kwargs", "needle"),
    [
        ({"schema_version": "1.0"}, "schema_version"),
        ({"schema_version": None}, "schema_version"),
        ({"with_result": False}, "result.json is missing"),
    ],
)
def test_verify_inference_artifacts_flags_schema_and_missing_result(tmp_path, kwargs, needle):
    write_artifacts(tmp_path, **kwargs)
    report = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert report["ok"] is False and any(needle in p for p in report["problems"])


def test_verify_inference_artifacts_flags_row_count_attention_sum_and_logits(tmp_path):
    write_artifacts(tmp_path)
    wrong_rows = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID, expected_patch_count=N_PATCHES + 1)
    assert wrong_rows["ok"] is False and any("expected 7" in p for p in wrong_rows["problems"])

    path = inference_dir(tmp_path, SLIDE_ID, INFERENCE_ID) / INFERENCE_ATTENTION
    with h5py.File(path, "r+") as f:
        f[ATTN_ATTENTION][0] += 0.5  # attention no longer sums to 1
        f[ATTN_LOGITS][0] += 0.25  # logits no longer match result.json (nor the contribution sums)
    report = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID, expected_patch_count=N_PATCHES)
    assert report["ok"] is False
    assert report["logits_match_result"] is False
    assert any("attention sums to" in p for p in report["problems"])
    assert any("logits differ from result.json" in p for p in report["problems"])


def test_verify_inference_artifacts_without_contribution_is_consistent_only_when_result_agrees(tmp_path):
    """A model without contributions is legitimate when result.json says so, and a defect when it does not."""
    write_artifacts(tmp_path, with_contribution=False)
    report = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert report["ok"] is True
    assert report["has_class_contribution"] is False and report["contribution_residual_max"] is None

    result_path = inference_dir(tmp_path, SLIDE_ID, INFERENCE_ID) / INFERENCE_RESULT
    result = json.loads(result_path.read_text())
    result["has_class_contribution"] = True
    result_path.write_text(json.dumps(result))
    disagree = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert disagree["ok"] is False and any("disagrees" in p for p in disagree["problems"])


# --------------------------------------------------------------------------- 09-02: R-47 pipeline-version fixture
FIXTURE_SLIDE_ID = "slide_00000000000009a1"
FIXTURE_FEATURE_ID = "feat_00000000000009a1"
FIXTURE_WEIGHTS_SHA = "9" * 64
REAL_MODEL_ID = "fixture_v0_abmil_real_v1"
SYNTHETIC_MODEL_ID = "fixture_v0_abmil_synthetic_v1"
# Ids recorded under pipeline 1.0.0 BEFORE the bump (pre-bump commit); these literals never change.
GOLDEN_REAL_ID_1_0_0 = "inf_4c389af20c047990"
GOLDEN_SYNTHETIC_ID_1_0_0 = "inf_3209372899d8f8e9"
# The same real-provenance inputs under the final 1.1.0 pipeline (recorded in the bump commit).
GOLDEN_REAL_ID_1_1_0 = "inf_afcad0712fcb422b"
D21_KEYS = (
    "encoder_ids", "feature_cache_ids", "feature_cache_hits", "bag_feature_key", "model_fusion", "class_logits",
    "has_class_contribution", "class_contribution_residual_max", "attention_schema_version",
)
ALLOWED_PHASE14 = {"409 inference_pipeline_stale", "persist", "persist_watermarked"}


def versioned_inference_id(feature_id: str, model_id: str, weights_sha256: str, pipeline_version: str) -> str:
    """The id rule written out with an explicit version, so a 1.0.0 id can be recomputed after the constant moves."""
    raw = f"{feature_id}|{model_id}|{weights_sha256}|{pipeline_version}"
    return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def load_pipeline_cases() -> dict:
    return json.loads(PIPELINE_CASES_FILE.read_text(encoding="utf-8"))


def test_pipeline_version_fixture_cases(tmp_path):
    document = load_pipeline_cases()
    assert document["schema"] == "inference-pipeline-cases/1.0"
    cases = {case["case_id"]: case for case in document["cases"]}
    order = ["real_stale_1_0_0", "real_current_1_1_0", "synthetic_1_0_0"]
    assert [case["case_id"] for case in document["cases"]] == order

    stale, current, synthetic = (cases[name] for name in order)
    assert stale["inference_id"] == GOLDEN_REAL_ID_1_0_0
    assert current["inference_id"] == GOLDEN_REAL_ID_1_1_0
    assert synthetic["inference_id"] == GOLDEN_SYNTHETIC_ID_1_0_0
    assert GOLDEN_REAL_ID_1_0_0 == versioned_inference_id(FIXTURE_FEATURE_ID, REAL_MODEL_ID, FIXTURE_WEIGHTS_SHA, "1.0.0")
    assert GOLDEN_SYNTHETIC_ID_1_0_0 == versioned_inference_id(
        FIXTURE_FEATURE_ID, SYNTHETIC_MODEL_ID, FIXTURE_WEIGHTS_SHA, "1.0.0"
    )
    # the stale case keeps its 1.0.0 id; the current case is the id compute_inference_id produces NOW
    assert stale["inference_id"] != current["inference_id"]
    assert current["inference_id"] == compute_inference_id(
        bag_feature_key([FIXTURE_FEATURE_ID]), REAL_MODEL_ID, FIXTURE_WEIGHTS_SHA
    )
    assert stale["result"]["pipeline_version"] == "1.0.0" and stale["result"]["model_provenance"] == "trained_on_labeled_data"
    assert not set(D21_KEYS) & set(stale["result"])  # a stored 1.0.0 result has no 1.1 keys
    assert synthetic["result"]["pipeline_version"] == "1.0.0"
    assert synthetic["result"]["model_provenance"] == "synthetic_test_fixture"
    result = current["result"]
    assert result["pipeline_version"] == INFERENCE_PIPELINE_VERSION == "1.1.0"
    assert result["model_provenance"] == "trained_on_labeled_data"
    assert set(D21_KEYS) <= set(result)
    assert result["model_fusion"] is None and result["has_class_contribution"] is True
    assert result["attention_schema_version"] == ATTENTION_SCHEMA_VERSION
    assert result["bag_feature_key"] == FIXTURE_FEATURE_ID and result["feature_cache_ids"] == [FIXTURE_FEATURE_ID]
    assert stale["expected_phase14"] == "409 inference_pipeline_stale"
    assert current["expected_phase14"] == "persist"
    assert synthetic["expected_phase14"] == "persist_watermarked"

    assert scan_public_payload(document, forbid_internal_ids=False) == []
    for case in document["cases"]:
        assert set(case) == {"case_id", "slide_id", "inference_id", "result", "expected_phase14"}
        assert case["slide_id"] == FIXTURE_SLIDE_ID and case["expected_phase14"] in ALLOWED_PHASE14
        assert case["result"]["inference_id"] == case["inference_id"] and case["result"]["slide_id"] == case["slide_id"]
        directory = inference_dir(tmp_path, case["slide_id"], case["inference_id"])
        directory.mkdir(parents=True)
        (directory / INFERENCE_RESULT).write_text(json.dumps(case["result"]), encoding="utf-8")
        assert load_inference_result(tmp_path, case["slide_id"], case["inference_id"]) == case["result"]


def test_pipeline_version_is_final_1_1_0():
    """The v1.0 pipeline version is 1.1.0 and is assigned in exactly one place (D-17, R-08)."""
    assert INFERENCE_PIPELINE_VERSION == "1.1.0"
    assignment = re.compile(r"^\s*INFERENCE_PIPELINE_VERSION\s*(?::[^=]+)?=(?!=)", re.MULTILINE)
    hits = [
        path.relative_to(AI_ROOT).as_posix()
        for path in sorted((AI_ROOT / "wsi_ai").rglob("*.py"))
        if assignment.search(path.read_text(encoding="utf-8"))
    ]
    assert hits == ["wsi_ai/inference/results.py"]


def test_inference_id_golden():
    """A fixed literal for fixed inputs: any change to the id rule or the version re-keys every stored result."""
    key = bag_feature_key([FIXTURE_FEATURE_ID])
    assert compute_inference_id(key, REAL_MODEL_ID, FIXTURE_WEIGHTS_SHA) == "inf_afcad0712fcb422b"
    assert compute_inference_id(key, SYNTHETIC_MODEL_ID, FIXTURE_WEIGHTS_SHA) == versioned_inference_id(
        FIXTURE_FEATURE_ID, SYNTHETIC_MODEL_ID, FIXTURE_WEIGHTS_SHA, "1.1.0"
    )
    # the Phase 5 pin inputs: inf_ec4db68eb1718257 under 1.0.0, inf_0709addf0dadecc1 under 1.1.0
    cmu1 = bag_feature_key(["feat_4f087f39734f8c14"])
    assert compute_inference_id(cmu1, "pin_abmil_v1", "0" * 64) == "inf_0709addf0dadecc1"
    assert versioned_inference_id("feat_4f087f39734f8c14", "pin_abmil_v1", "0" * 64, "1.0.0") == "inf_ec4db68eb1718257"
