"""Phase 10 (10-09): the torch-free synthetic inference fixture (D-50) and the real-V0-shaped card fixture.

Everything here is SYNTHETIC; it verifies plumbing (readers, alignment, ranking), not model behaviour.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.inference.results import load_inference_result
from wsi_ai.inference.synthetic_fixture import (
    SyntheticInferenceFixture,
    write_synthetic_inference,
)
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.visualization import (
    check_alignment,
    descending_rank,
    load_inference_attention,
)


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
