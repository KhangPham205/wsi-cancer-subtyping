"""Backend/batch extraction-ID parity under the MPP tolerance (HYG-02, D-13).

``prepare_manifest`` (batch) and ``PatchService`` (backend) must name the same
extraction for the same slide and configuration, with and without the tolerance
changing the geometry. The slide is a SYNTHETIC pyramidal TIFF; the reported MPP
is injected through a thin ``openslide.OpenSlide`` proxy, so no real slide is
read and nothing is written outside ``tmp_path``.
"""

from __future__ import annotations

import numpy as np
import pytest
from wsi_ai.imaging.patch_extraction import ExtractionResolutionMode, PatchExtractionConfig
from wsi_ai.imaging.patch_manifest import compute_extraction_id
from wsi_ai.imaging.tissue_detection import TissueDetectionConfig, compute_mask_id
from wsi_ai.slide_identity import compute_slide_id, slide_file_version

prepare_features = pytest.importorskip("prepare_features")
openslide = pytest.importorskip("openslide")
tifffile = pytest.importorskip("tifffile")


def _write_pyramidal_tiff(path, base: int = 1024, levels: int = 2) -> None:
    rng = np.random.default_rng(0)
    arr = rng.integers(0, 256, size=(base, base, 3), dtype=np.uint8)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256))
        for i in range(1, levels):
            f = 2**i
            tif.write(arr[::f, ::f, :], photometric="rgb", tile=(256, 256), subfiletype=1)


class _MppProxy:
    """Wraps a real OpenSlide handle and overrides the reported MPP."""

    def __init__(self, real, mpp: float) -> None:
        self._real = real
        self._props = dict(real.properties)
        self._props[openslide.PROPERTY_NAME_MPP_X] = str(mpp)
        self._props[openslide.PROPERTY_NAME_MPP_Y] = str(mpp)

    @property
    def properties(self):
        return self._props

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def slide(tmp_path):
    data_dir = tmp_path / "raw"
    data_dir.mkdir()
    path = data_dir / "synthetic.tif"
    _write_pyramidal_tiff(path)
    return path, compute_slide_id(path.relative_to(data_dir))


def _prepare(monkeypatch, tmp_path, slide, mpp: float):
    path, slide_id = slide
    real_open = openslide.OpenSlide
    monkeypatch.setattr(openslide, "OpenSlide", lambda p: _MppProxy(real_open(p), mpp))
    cfg = PatchExtractionConfig(
        resolution_mode=ExtractionResolutionMode.TARGET_MPP,
        target_mpp_x=0.5,
        target_mpp_y=0.5,
    )
    tissue_cfg = TissueDetectionConfig()
    processed = tmp_path / "processed"
    manifest, reused = prepare_features.prepare_manifest(
        path, slide_id, processed, cfg, tissue_cfg
    )
    mask_id = compute_mask_id(slide_id, slide_file_version(path), tissue_cfg.cache_key())
    return manifest, reused, cfg, slide_id, mask_id


def test_prepare_manifest_id_consistent_under_tolerance(monkeypatch, tmp_path, slide):
    manifest, reused, cfg, slide_id, mask_id = _prepare(monkeypatch, tmp_path, slide, 0.5023)
    assert reused is False
    expected = compute_extraction_id(slide_id, cfg, None, mask_id, mpp_tolerance_applied=True)
    assert manifest.extraction_id == expected
    assert manifest.directory.name == expected
    res = manifest.metadata["resolution"]
    assert res["mpp_tolerance_applied"] is True
    assert res["effective_mpp_x"] == pytest.approx(0.5023)
    assert manifest.extraction_config["mpp_tolerance"] == 0.05
    assert manifest.metadata["footprint"] == {"width": 256, "height": 256}
    # The legacy ID is a different artifact: the tolerance must change the identity.
    assert expected != compute_extraction_id(slide_id, cfg, None, mask_id)


def test_prepare_manifest_legacy_id_when_not_applied(monkeypatch, tmp_path, slide):
    manifest, _, cfg, slide_id, mask_id = _prepare(monkeypatch, tmp_path, slide, 0.499)
    assert manifest.extraction_id == compute_extraction_id(slide_id, cfg, None, mask_id)
    assert manifest.metadata["resolution"]["mpp_tolerance_applied"] is False
    assert "mpp_tolerance" not in manifest.extraction_config


def test_prepare_manifest_reuses_tolerance_manifest(monkeypatch, tmp_path, slide):
    first, reused_first, *_ = _prepare(monkeypatch, tmp_path, slide, 0.5023)
    second, reused_second, *_ = _prepare(monkeypatch, tmp_path, slide, 0.5023)
    assert reused_first is False and reused_second is True
    assert second.fingerprint == first.fingerprint


def test_prepare_manifest_rejects_out_of_tolerance_mpp(monkeypatch, tmp_path, slide):
    from wsi_ai.imaging.patch_extraction import MppOutOfToleranceError

    with pytest.raises(MppOutOfToleranceError):
        _prepare(monkeypatch, tmp_path, slide, 0.53)
    assert not (tmp_path / "processed").exists()
