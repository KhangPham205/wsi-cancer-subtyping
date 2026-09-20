"""Unit tests for tissue detection."""

from __future__ import annotations

import numpy as np
import pytest

from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    ThresholdingMethod,
    detect_tissue,
)


def _make_tissue_thumbnail(size: int = 256) -> np.ndarray:
    """Synthetic thumbnail: tissue (colored) in center, white background."""
    img = np.full((size, size, 3), 255, dtype=np.uint8)  # white background
    # Tissue region: colored H&E-like pixels.
    h = size // 4
    start = size // 2 - h // 2
    img[start:start + h, start:start + h, 0] = 180  # pink/red
    img[start:start + h, start:start + h, 1] = 100
    img[start:start + h, start:start + h, 2] = 120
    return img


def _make_white_thumbnail(size: int = 256) -> np.ndarray:
    return np.full((size, size, 3), 255, dtype=np.uint8)


def _make_dark_thumbnail(size: int = 256) -> np.ndarray:
    return np.full((size, size, 3), 5, dtype=np.uint8)


class TestTissueDetection:
    def test_detects_tissue_in_center(self):
        thumb = _make_tissue_thumbnail()
        result = detect_tissue(thumb, 4096, 4096)
        assert result.mask.shape == (256, 256)
        assert result.tissue_fraction > 0.0
        # Tissue should be in the center region.
        center = result.mask[128, 128]
        assert center == 255

    def test_white_slide_no_tissue(self):
        thumb = _make_white_thumbnail()
        result = detect_tissue(thumb, 4096, 4096)
        assert result.tissue_fraction == 0.0
        assert np.all(result.mask == 0)

    def test_dark_background_no_tissue(self):
        thumb = _make_dark_thumbnail()
        result = detect_tissue(thumb, 4096, 4096)
        # Dark background should not be classified as tissue.
        assert result.tissue_fraction == 0.0

    def test_mask_dimensions_match_thumbnail(self):
        thumb = _make_tissue_thumbnail(size=128)
        result = detect_tissue(thumb, 4096, 4096)
        assert result.mask_width == 128
        assert result.mask_height == 128

    def test_scale_properties(self):
        thumb = _make_tissue_thumbnail(size=256)
        result = detect_tissue(thumb, 4096, 4096)
        assert result.scale_x == 4096 / 256
        assert result.scale_y == 4096 / 256

    def test_reproducible(self):
        thumb = _make_tissue_thumbnail()
        r1 = detect_tissue(thumb, 4096, 4096)
        r2 = detect_tissue(thumb, 4096, 4096)
        assert np.array_equal(r1.mask, r2.mask)

    def test_different_config_different_result(self):
        thumb = _make_tissue_thumbnail()
        cfg1 = TissueDetectionConfig(thresholding_method=ThresholdingMethod.FIXED, saturation_threshold=0.05)
        cfg2 = TissueDetectionConfig(thresholding_method=ThresholdingMethod.FIXED, saturation_threshold=0.5)
        r1 = detect_tissue(thumb, 4096, 4096, cfg1)
        r2 = detect_tissue(thumb, 4096, 4096, cfg2)
        # Lower threshold should detect more tissue.
        assert r1.tissue_fraction >= r2.tissue_fraction

    def test_small_component_filtering(self):
        """A tiny tissue speck should be removed by minimum_component_area."""
        img = np.full((256, 256, 3), 255, dtype=np.uint8)
        # Single small colored speck.
        img[10:12, 10:12, 0] = 200
        img[10:12, 10:12, 1] = 50
        img[10:12, 10:12, 2] = 50
        cfg = TissueDetectionConfig(
            thresholding_method=ThresholdingMethod.FIXED,
            saturation_threshold=0.1,
            minimum_component_area=100,
            morphology_kernel_size=0,
        )
        result = detect_tissue(img, 4096, 4096, cfg)
        assert result.tissue_fraction == 0.0  # speck removed

    def test_cache_key_stable(self):
        cfg = TissueDetectionConfig()
        assert cfg.cache_key() == cfg.cache_key()

    def test_cache_key_differs_for_different_config(self):
        cfg1 = TissueDetectionConfig(saturation_threshold=0.1)
        cfg2 = TissueDetectionConfig(saturation_threshold=0.2)
        assert cfg1.cache_key() != cfg2.cache_key()

    def test_weakly_stained_tissue(self):
        """Weakly stained tissue (low saturation but non-white) should be detected."""
        img = np.full((256, 256, 3), 255, dtype=np.uint8)
        # Weak stain: slightly off-white.
        img[64:192, 64:192, 0] = 240
        img[64:192, 64:192, 1] = 220
        img[64:192, 64:192, 2] = 230
        cfg = TissueDetectionConfig(
            thresholding_method=ThresholdingMethod.FIXED,
            saturation_threshold=0.02,
            value_threshold=0.05,
            minimum_component_area=10,
            morphology_kernel_size=0,
        )
        result = detect_tissue(img, 4096, 4096, cfg)
        assert result.tissue_fraction > 0.0

    def test_non_rgb_rejected(self):
        with pytest.raises(ValueError):
            detect_tissue(np.zeros((10, 10), dtype=np.uint8), 4096, 4096)

    def test_algorithm_metadata(self):
        thumb = _make_tissue_thumbnail()
        result = detect_tissue(thumb, 4096, 4096)
        assert result.algorithm_name == "hsv_otsu_v1"
        assert result.algorithm_version == "1.0.0"
