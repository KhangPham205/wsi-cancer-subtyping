"""Unit tests for coordinate transformations."""

from __future__ import annotations

import math

import numpy as np
import pytest

from wsi_ai.imaging.coordinate_transform import (
    ROI,
    MaskScale,
    clip_roi_to_bounds,
    level0_region_to_mask_region,
    level0_to_mask_coords,
    level0_to_native_level_coords,
    mask_to_level0_coords,
    mask_to_level0_scale,
    native_level_to_level0_coords,
    validate_roi,
)


class TestMaskScale:
    def test_basic_scale(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        assert s.scale_x == 16.0
        assert s.scale_y == 16.0

    def test_non_square(self):
        s = mask_to_level0_scale(8000, 4000, 100, 50)
        assert s.scale_x == 80.0
        assert s.scale_y == 80.0

    def test_anisotropic(self):
        s = mask_to_level0_scale(8000, 4000, 100, 100)
        assert s.scale_x == 80.0
        assert s.scale_y == 40.0

    def test_zero_dims_rejected(self):
        with pytest.raises(ValueError):
            mask_to_level0_scale(0, 4096, 256, 256)
        with pytest.raises(ValueError):
            mask_to_level0_scale(4096, 4096, 0, 256)


class TestLevel0MaskConversion:
    def test_round_trip(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        x0, y0 = 100.0, 200.0
        mx, my = level0_to_mask_coords(x0, y0, s)
        x1, y1 = mask_to_level0_coords(mx, my, s)
        assert math.isclose(x0, x1)
        assert math.isclose(y0, y1)

    def test_origin_maps_to_origin(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        mx, my = level0_to_mask_coords(0, 0, s)
        assert mx == 0.0 and my == 0.0

    def test_max_maps_to_max(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        mx, my = level0_to_mask_coords(4096, 4096, s)
        assert math.isclose(mx, 256.0)
        assert math.isclose(my, 256.0)


class TestLevel0RegionToMaskRegion:
    def test_full_slide(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        roi = ROI(0, 0, 4096, 4096)
        x, y, w, h = level0_region_to_mask_region(roi, s, 256, 256)
        assert (x, y, w, h) == (0, 0, 256, 256)

    def test_quarter(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        roi = ROI(0, 0, 2048, 2048)
        x, y, w, h = level0_region_to_mask_region(roi, s, 256, 256)
        assert x == 0 and y == 0
        assert w == 128 and h == 128

    def test_clipped_to_mask(self):
        s = mask_to_level0_scale(4096, 4096, 256, 256)
        roi = ROI(3000, 3000, 2000, 2000)
        x, y, w, h = level0_region_to_mask_region(roi, s, 256, 256)
        assert x + w <= 256 and y + h <= 256


class TestNativeLevelConversion:
    def test_round_trip(self):
        ds = 4.0
        lx, ly = level0_to_native_level_coords(100, 200, ds)
        assert lx == 25.0 and ly == 50.0
        x, y = native_level_to_level0_coords(lx, ly, ds)
        assert math.isclose(x, 100.0) and math.isclose(y, 200.0)

    def test_non_integer_downsample(self):
        ds = 3.7
        lx, ly = level0_to_native_level_coords(100, 200, ds)
        assert math.isclose(lx, 100 / 3.7)
        assert math.isclose(ly, 200 / 3.7)

    def test_zero_downsample_rejected(self):
        with pytest.raises(ValueError):
            level0_to_native_level_coords(100, 200, 0.0)


class TestValidateROI:
    def test_valid(self):
        r = validate_roi(10, 20, 100, 200)
        assert r.x == 10 and r.y == 20 and r.width == 100 and r.height == 200

    def test_negative_dims(self):
        with pytest.raises(ValueError):
            validate_roi(0, 0, -10, 100)

    def test_zero_area(self):
        with pytest.raises(ValueError):
            validate_roi(0, 0, 0, 100)

    def test_negative_origin(self):
        with pytest.raises(ValueError):
            validate_roi(-1, 0, 100, 100)


class TestClipROI:
    def test_inside_bounds(self):
        r = clip_roi_to_bounds(10, 10, 100, 100, 4096, 4096)
        assert r is not None
        assert (r.x, r.y, r.width, r.height) == (10, 10, 100, 100)

    def test_partial_clip(self):
        r = clip_roi_to_bounds(4000, 4000, 200, 200, 4096, 4096)
        assert r is not None
        assert r.x == 4000 and r.y == 4000
        assert r.width == 96 and r.height == 96

    def test_entirely_outside(self):
        r = clip_roi_to_bounds(5000, 5000, 100, 100, 4096, 4096)
        assert r is None

    def test_negative_origin_clipped(self):
        r = clip_roi_to_bounds(-50, -50, 100, 100, 4096, 4096)
        assert r is not None
        assert r.x == 0 and r.y == 0
        assert r.width == 50 and r.height == 50

    def test_at_boundary(self):
        r = clip_roi_to_bounds(4096, 0, 100, 100, 4096, 4096)
        assert r is None  # starts exactly at the edge
