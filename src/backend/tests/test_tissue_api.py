"""Tests for tissue mask API endpoints (Phase 2)."""

from __future__ import annotations

import numpy as np
import pytest


class TestTissueMaskAPI:
    def test_generate_tissue_mask(self, client, slide_id):
        """POST /api/slides/{id}/tissue-mask generates a mask."""
        resp = client.post(f"/api/slides/{slide_id}/tissue-mask")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["slide_id"] == slide_id
        assert data["mask_id"].startswith("mask_")
        assert data["mask_width"] > 0
        assert data["mask_height"] > 0
        assert data["level0_width"] > 0
        assert data["level0_height"] > 0
        assert 0.0 <= data["tissue_fraction"] <= 1.0
        assert "overlay_url" in data
        assert "cache_key" in data

    def test_generate_with_custom_params(self, client, slide_id):
        """Custom detection parameters are accepted."""
        resp = client.post(
            f"/api/slides/{slide_id}/tissue-mask",
            json={
                "thumbnail_max_dimension": 512,
                "thresholding_method": "fixed",
                "saturation_threshold": 0.05,
                "value_threshold": 0.02,
                "minimum_component_area": 50,
                "minimum_hole_area": 0,
                "morphology_kernel_size": 3,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["processing_parameters"]["thresholding_method"] == "fixed"

    def test_mask_caching(self, client, slide_id):
        """Same params → same mask_id (cache hit)."""
        params = {"thresholding_method": "fixed", "saturation_threshold": 0.1}
        r1 = client.post(f"/api/slides/{slide_id}/tissue-mask", json=params)
        r2 = client.post(f"/api/slides/{slide_id}/tissue-mask", json=params)
        assert r1.json()["mask_id"] == r2.json()["mask_id"]

    def test_different_params_different_mask(self, client, slide_id):
        """Different params → different mask_id."""
        r1 = client.post(
            f"/api/slides/{slide_id}/tissue-mask",
            json={"saturation_threshold": 0.05},
        )
        r2 = client.post(
            f"/api/slides/{slide_id}/tissue-mask",
            json={"saturation_threshold": 0.3},
        )
        assert r1.json()["mask_id"] != r2.json()["mask_id"]

    def test_get_mask_by_id(self, client, slide_id):
        """GET /api/slides/{id}/tissue-mask/{mask_id} retrieves metadata."""
        gen = client.post(f"/api/slides/{slide_id}/tissue-mask")
        mask_id = gen.json()["mask_id"]
        resp = client.get(f"/api/slides/{slide_id}/tissue-mask/{mask_id}")
        assert resp.status_code == 200
        assert resp.json()["mask_id"] == mask_id

    def test_overlay_png(self, client, slide_id):
        """GET .../overlay returns a PNG image."""
        gen = client.post(f"/api/slides/{slide_id}/tissue-mask")
        mask_id = gen.json()["mask_id"]
        resp = client.get(f"/api/slides/{slide_id}/tissue-mask/{mask_id}/overlay")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert len(resp.content) > 0
        # PNG magic bytes.
        assert resp.content[:4] == b"\x89PNG"

    def test_mask_not_found(self, client, slide_id):
        resp = client.get(f"/api/slides/{slide_id}/tissue-mask/mask_nonexistent")
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "tissue_mask_not_found"

    def test_invalid_slide(self, client):
        resp = client.post("/api/slides/slide_nonexistent/tissue-mask")
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "slide_not_found"

    def test_scale_consistency(self, client, slide_id):
        """mask_to_level0_scale * mask_width ≈ level0_width."""
        resp = client.post(f"/api/slides/{slide_id}/tissue-mask")
        data = resp.json()
        assert data["mask_to_level0_scale_x"] * data["mask_width"] == pytest.approx(
            data["level0_width"], rel=0.01
        )
        assert data["mask_to_level0_scale_y"] * data["mask_height"] == pytest.approx(
            data["level0_height"], rel=0.01
        )
