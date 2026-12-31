"""Phase 10 (10-09): the torch-free synthetic inference fixture (D-50) and the real-V0-shaped card fixture.

Everything here is SYNTHETIC; it verifies plumbing (readers, alignment, ranking), not model behaviour.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.inference.results import (
    INFERENCE_PIPELINE_VERSION,
    inference_dir,
    load_attention_arrays,
    load_inference_result,
    model_confidence,
    verify_inference_artifacts,
)
from wsi_ai.inference.synthetic_fixture import (
    SYNTHETIC_PROVENANCE,
    SyntheticInferenceFixture,
    write_synthetic_inference,
    write_synthetic_inference_for_manifest,
    write_synthetic_manifest,
)
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.models.model_card import MODEL_CARD_FILE, URL_FIELDS, validate_model_card
from wsi_ai.privacy import scan_public_payload
from wsi_ai.visualization import (
    HeatmapError,
    check_alignment,
    descending_rank,
    load_inference_attention,
)

AI_ROOT = Path(__file__).resolve().parents[1]


def _write(slide_path: Path, data_dir: Path, processed_dir: Path, tmp_path: Path, **options) -> SyntheticInferenceFixture:
    return write_synthetic_inference(
        slide_path=slide_path,
        data_dir=data_dir,
        processed_dir=processed_dir,
        models_dir=tmp_path / "models",
        **options,
    )


def test_fixture_loads_via_existing_readers(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path)

    manifest = load_patch_manifest(processed_dir / fx.slide_id / fx.extraction_id)
    assert manifest.patch_count == fx.patch_count > 1

    contract = read_contract(tmp_path / "models" / fx.model_id)
    assert contract.is_synthetic and contract.format_version == "1.1"

    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result is not None and result["model_id"] == fx.model_id
    assert result["extraction_id"] == fx.extraction_id and result["patch_count"] == fx.patch_count

    att = load_inference_attention(processed_dir, fx.slide_id, fx.inference_id)
    assert att.attention.shape == (fx.patch_count,)
    check_alignment(att, manifest)  # coordinates equal the manifest rows


def test_fixture_peak_is_rank1(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path)
    att = load_inference_attention(processed_dir, fx.slide_id, fx.inference_id)

    assert int(descending_rank(att.attention)[fx.peak_patch_index]) == 1
    assert fx.low_patch_index != fx.peak_patch_index
    assert float(att.attention[fx.low_patch_index]) == pytest.approx(float(att.attention.min()))
    assert fx.grid.cols * fx.grid.rows >= fx.patch_count


# --------------------------------------------------------------------------- Task 2: fixture modes
def _arrays(processed_dir: Path, fx: SyntheticInferenceFixture) -> dict:
    arrays = load_attention_arrays(processed_dir, fx.slide_id, fx.inference_id)
    assert arrays is not None
    return arrays


def test_fixture_contribution_sums_to_logits(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path, with_class_contribution=True)
    arrays = _arrays(processed_dir, fx)

    contribution = np.asarray(arrays["class_contribution"], dtype=np.float64)
    logits = np.asarray(arrays["logits"], dtype=np.float64)
    assert contribution.shape == (fx.patch_count, 2)
    assert np.max(np.abs(contribution.sum(axis=0) - logits)) < 1e-4
    assert json.loads(arrays["attrs"]["class_names"]) == ["LUAD", "LUSC"]
    assert arrays["attrs"]["pipeline_version"] == INFERENCE_PIPELINE_VERSION
    assert arrays["attrs"]["schema_version"] == "1.1"

    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["has_class_contribution"] is True
    assert result["class_logits"] == pytest.approx({"LUAD": logits[0], "LUSC": logits[1]}, abs=1e-6)
    assert verify_inference_artifacts(processed_dir, fx.slide_id, fx.inference_id)["ok"] is True


def test_context_mil_fixture_has_m1_shape(slide_path, data_dir, processed_dir, tmp_path):
    """20D-D5: the M1-shaped variant — format 1.2, coords required, one phikon_v2 entry, schema 1.1."""
    fx = _write(
        slide_path, data_dir, processed_dir, tmp_path,
        model_id="probe_context_mil", architecture="context_mil",
    )

    contract = read_contract(tmp_path / "models" / fx.model_id)
    assert contract.architecture == "context_mil" and contract.format_version == "1.2"
    assert contract.requires_coords is True
    assert [entry["encoder_id"] for entry in contract.encoders] == ["phikon_v2"]
    assert contract.model_config["mixer"] == "mamba"

    card = json.loads((tmp_path / "models" / fx.model_id / MODEL_CARD_FILE).read_text(encoding="utf-8"))
    assert card["honesty_level"] == "SYNTHETIC-TESTED"
    assert validate_model_card(card, contract=contract) == []

    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["model_architecture"] == "context_mil" and result["encoder_ids"] == ["phikon_v2"]
    assert result["has_class_contribution"] is True and result["attention_schema_version"] == "1.1"
    assert verify_inference_artifacts(processed_dir, fx.slide_id, fx.inference_id)["ok"] is True

    with pytest.raises(ValueError, match="architecture"):
        _write(
            slide_path, data_dir, processed_dir, tmp_path,
            model_id="probe_bad_arch", architecture="transmil",  # type: ignore[arg-type]
        )


def test_fixture_without_class_contribution_is_a_v10_file(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path, with_class_contribution=False)
    arrays = _arrays(processed_dir, fx)
    assert "class_contribution" not in arrays and "logits" not in arrays
    assert load_inference_attention(processed_dir, fx.slide_id, fx.inference_id).class_contribution is None
    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["has_class_contribution"] is False and result["class_logits"] is None


def test_fixture_is_labelled_synthetic(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path)
    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["model_provenance"] == SYNTHETIC_PROVENANCE == "synthetic_test_fixture"
    card = json.loads((tmp_path / "models" / fx.model_id / MODEL_CARD_FILE).read_text())
    assert card["honesty_level"] == "SYNTHETIC-TESTED"


def test_fixture_card_modes(slide_path, data_dir, processed_dir, tmp_path):
    models = tmp_path / "models"
    valid = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_valid", card="valid")
    card = json.loads((models / valid.model_id / MODEL_CARD_FILE).read_text())
    assert validate_model_card(card, contract=read_contract(models / valid.model_id)) == []
    assert validate_model_card(card) == []

    missing = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_missing", card="missing")
    assert not (models / missing.model_id / MODEL_CARD_FILE).exists()

    invalid = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_invalid", card="invalid")
    bad = json.loads((models / invalid.model_id / MODEL_CARD_FILE).read_text())
    assert validate_model_card(bad) != []

    with pytest.raises(ValueError, match="card must be"):
        _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_bad", card="nonsense")  # type: ignore[arg-type]


def test_fixture_calibrated_mode(slide_path, data_dir, processed_dir, tmp_path):
    plain = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_plain")
    plain_result = load_inference_result(processed_dir, plain.slide_id, plain.inference_id)
    assert plain_result["calibration"] is None and model_confidence(plain_result)[1] is False

    fx = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_cal", calibrated=True)
    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["calibration"] == {"method": "temperature", "temperature": 1.3, "source": "checkpoint"}
    probabilities = result["calibrated_class_probabilities"]
    assert sum(probabilities.values()) == pytest.approx(1.0)
    assert probabilities["LUAD"] < result["class_probabilities"]["LUAD"]  # T > 1 softens the confidence
    assert model_confidence(result) == (probabilities[result["predicted_class"]], True)
    assert read_contract(tmp_path / "models" / fx.model_id).calibration["temperature"] == 1.3


def test_fixture_without_attention(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path, write_attention=False)
    assert not (inference_dir(processed_dir, fx.slide_id, fx.inference_id) / "attention.h5").exists()
    result = load_inference_result(processed_dir, fx.slide_id, fx.inference_id)
    assert result["attention_available"] is False
    with pytest.raises(HeatmapError) as excinfo:
        load_inference_attention(processed_dir, fx.slide_id, fx.inference_id)
    assert excinfo.value.reason == "attention_missing"


def test_fixture_overlapping_grid(slide_path, data_dir, processed_dir, tmp_path):
    fx = _write(slide_path, data_dir, processed_dir, tmp_path, output_size=128, stride=64)
    assert fx.grid.overlap is True and fx.grid.cell_w == 64
    assert fx.patch_count > 64  # denser than the non-overlapping 8 x 8 grid
    att = load_inference_attention(processed_dir, fx.slide_id, fx.inference_id)
    assert int(descending_rank(att.attention)[fx.peak_patch_index]) == 1


def test_fixture_peak_cell_moves_the_peak(slide_path, data_dir, processed_dir, tmp_path):
    centre = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_centre")
    corner = _write(slide_path, data_dir, processed_dir, tmp_path, model_id="m_corner", peak_cell=(0, 0))
    assert corner.peak_patch_index == 0
    assert centre.peak_patch_index != corner.peak_patch_index


def test_fixture_is_deterministic(slide_path, data_dir, processed_dir, tmp_path):
    first = _write(slide_path, data_dir, processed_dir, tmp_path, seed=7)
    path = inference_dir(processed_dir, first.slide_id, first.inference_id)
    before = (path / "result.json").read_bytes()
    again = _write(slide_path, data_dir, processed_dir, tmp_path, seed=7)
    assert again == first and (path / "result.json").read_bytes() == before


def test_for_manifest_reuses_an_existing_manifest(slide_path, data_dir, processed_dir, tmp_path):
    manifest = write_synthetic_manifest(
        slide_path=slide_path, data_dir=data_dir, processed_dir=processed_dir, output_size=128
    )
    other_processed = tmp_path / "other_processed"
    fx = write_synthetic_inference_for_manifest(
        manifest.directory, processed_dir=other_processed, models_dir=tmp_path / "other_models"
    )
    assert (fx.slide_id, fx.extraction_id) == (manifest.slide_id, manifest.extraction_id)
    copied = load_patch_manifest(other_processed / fx.slide_id / fx.extraction_id)
    assert copied.fingerprint == manifest.fingerprint
    result = load_inference_result(other_processed, fx.slide_id, fx.inference_id)
    assert result["slide_version"] == manifest.slide_version
    check_alignment(load_inference_attention(other_processed, fx.slide_id, fx.inference_id), copied)


def test_fixture_is_torch_free(tmp_path):
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from wsi_ai.inference.synthetic_fixture import write_synthetic_inference\n"
        "root = Path(sys.argv[1])\n"
        "import tifffile, numpy as np\n"
        "data = root / 'raw'; data.mkdir()\n"
        "arr = (np.arange(512 * 512 * 3) % 251).astype(np.uint8).reshape(512, 512, 3)\n"
        "tifffile.imwrite(str(data / 's.tif'), arr, photometric='rgb', tile=(256, 256))\n"
        "fx = write_synthetic_inference(slide_path=data / 's.tif', data_dir=data, processed_dir=root / 'p',\n"
        "                               models_dir=root / 'm', output_size=128)\n"
        "assert fx.patch_count == 16, fx.patch_count\n"
        "bad = [m for m in ('torch', 'timm', 'scipy') if m in sys.modules]\n"
        "assert not bad, f'heavy import: {bad}'\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True, timeout=180, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]


# --------------------------------------------------------------------------- Task 3: real-V0-shaped card fixture
V0_SHAPE_CARD = Path(__file__).parent / "fixtures" / "model_card_v0_shape.json"


def test_v0_shape_card_fixture_is_valid_and_identifier_free():
    text = V0_SHAPE_CARD.read_text(encoding="utf-8")
    card = json.loads(text)

    assert validate_model_card(card) == []
    assert scan_public_payload(card, url_fields=URL_FIELDS, forbid_internal_ids=True) == []
    assert re.search(r"TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}", text) is None

    task = card["task"]
    assert isinstance(task["class_display_names"]["vi_review"], str) and task["class_display_names"]["vi_review"]
    assert all(name in task["class_display_names"] for name in task["class_names"])
    assert isinstance(task["task_name"], str) and task["task_name"]

    held_out = card["held_out_test"]  # top-level, not metrics.held_out_test
    assert held_out["status"] == "not_yet_evaluated" and held_out["text"] and held_out["test_access_count"] == 0
    assert "confidence_bands" in card and card["confidence_bands"] is None

    training = card["training_data"]
    assert training["n_slides"] is None and isinstance(training["n_patients"], dict)
    assert isinstance(training["label_source"], str) and training["label_source"]

    cv = card["cv_estimate"]
    assert {"mean", "ci95", "label"} <= set(cv) and len(cv["ci95"]) == 2
    assert card["calibration"]["qualification"]

    # every hash, commit and run id is the synthetic placeholder (T-10-09-01)
    assert card["model"]["weights_sha256"] == "a" * 64
    assert card["provenance"]["git_commit"] == "0000000"
    assert card["provenance"]["cv_run_id"] == "20260101-0000_synthetic_00000000"
