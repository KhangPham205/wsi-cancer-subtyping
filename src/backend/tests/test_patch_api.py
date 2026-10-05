"""Tests for patch extraction API endpoints (Phase 2)."""

from __future__ import annotations

import pytest

# Exact key set of POST /patches/extract (HYG-03, D-14): IDs and counts only.
# 04-02 extended it with the tolerance fields (numbers/booleans, never paths).
EXTRACT_RESPONSE_KEYS = {
    "extraction_id",
    "slide_id",
    "patch_count",
    "total_candidates",
    "accepted_count",
    "rejected_count",
    "effective_mpp_x",
    "effective_mpp_y",
    "mpp_tolerance_applied",
}

_NATIVE_L0 = {"extraction": {"resolution_mode": "native_level", "native_level": 0}}


def _walk_strings(obj, path="$"):
    """Yield (location, text) for every dict key and string value, recursively."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield f"{path}.<key {key!r}>", str(key)
            yield from _walk_strings(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, value in enumerate(obj):
            yield from _walk_strings(value, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def test_extract_response_has_only_ids_and_counts(client, slide_id):
    """HYG-03 / D-14: the extract response carries no filesystem path."""
    resp = client.post(f"/api/slides/{slide_id}/patches/extract", json=_NATIVE_L0)
    assert resp.status_code == 200, resp.text
    assert set(resp.json()) == EXTRACT_RESPONSE_KEYS


def test_no_filesystem_paths_in_phase2_json_responses(
    client, slide_id, settings, tmp_path
):
    """HYG-03 / D-15: no Phase 2 JSON body leaks the tmp, data or processed dir."""
    bodies: dict[str, object] = {}

    def record(label: str, resp) -> object:
        assert resp.status_code == 200, f"{label}: {resp.status_code} {resp.text}"
        bodies[label] = resp.json()
        return bodies[label]

    record("GET /api/health", client.get("/api/health"))
    record("GET /api/slides", client.get("/api/slides"))
    record("GET /api/slides/{id}", client.get(f"/api/slides/{slide_id}"))
    mask = record(
        "POST tissue-mask", client.post(f"/api/slides/{slide_id}/tissue-mask")
    )
    record(
        "GET tissue-mask/{mask_id}",
        client.get(f"/api/slides/{slide_id}/tissue-mask/{mask['mask_id']}"),
    )
    record(
        "POST patches/preview",
        client.post(f"/api/slides/{slide_id}/patches/preview", json=_NATIVE_L0),
    )
    record(
        "POST patches/extract",
        client.post(f"/api/slides/{slide_id}/patches/extract", json=_NATIVE_L0),
    )
    record(
        "GET patch-extractions",
        client.get(f"/api/slides/{slide_id}/patch-extractions"),
    )
    assert len(bodies) == 8

    forbidden = {
        "tmp_path": str(tmp_path),
        "resolved_data_dir": str(settings.resolved_data_dir),
        "resolved_processed_dir": str(settings.resolved_processed_dir),
    }
    for label, body in bodies.items():
        for location, text in _walk_strings(body):
            for name, needle in forbidden.items():
                assert needle not in text, f"{label} leaks {name} at {location}"


class TestPatchGridAPI:
    def test_preview_native_level(self, client, slide_id):
        """POST /patches/preview with native_level mode."""
        resp = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "output_width": 256,
                    "output_height": 256,
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["slide_id"] == slide_id
        assert data["extraction_id"].startswith("ext_")
        assert data["total_candidates"] > 0
        assert data["accepted_count"] > 0
        assert len(data["patches"]) > 0
        assert data["patches"][0]["patch_id"].startswith("p")

    def test_preview_with_roi(self, client, slide_id):
        """Preview with an ROI restricts the grid."""
        full = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
            },
        ).json()
        roi = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
                "roi": {"x": 0, "y": 0, "width": 1024, "height": 1024},
            },
        ).json()
        assert roi["accepted_count"] < full["accepted_count"]

    def test_preview_with_tissue_mask(self, client, slide_id):
        """Preview with tissue mask filters patches."""
        mask = client.post(f"/api/slides/{slide_id}/tissue-mask").json()
        resp = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                    "min_tissue_fraction": 0.1,
                },
                "tissue_mask_id": mask["mask_id"],
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        # All accepted patches should have tissue_fraction >= 0.1.
        for p in data["patches"]:
            assert p["estimated_tissue_fraction"] >= 0.1

    def test_preview_deterministic(self, client, slide_id):
        """Same config → same extraction_id and same patches."""
        body = {
            "extraction": {
                "resolution_mode": "native_level",
                "native_level": 0,
            },
        }
        r1 = client.post(f"/api/slides/{slide_id}/patches/preview", json=body).json()
        r2 = client.post(f"/api/slides/{slide_id}/patches/preview", json=body).json()
        assert r1["extraction_id"] == r2["extraction_id"]
        assert r1["accepted_count"] == r2["accepted_count"]
        assert r1["patches"][0]["x_level0"] == r2["patches"][0]["x_level0"]

    def test_invalid_native_level(self, client, slide_id):
        """Out-of-range native_level → 422."""
        resp = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 99,
                },
            },
        )
        assert resp.status_code == 422

    def test_target_mpp_missing_slide_mpp(self, client, slide_id):
        """target_mpp mode on a slide without MPP metadata → 422."""
        resp = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "target_mpp",
                    "target_mpp_x": 0.5,
                    "target_mpp_y": 0.5,
                },
            },
        )
        # Synthetic TIFF has no MPP metadata → should fail.
        assert resp.status_code == 422


class TestPatchPreviewAPI:
    def test_patch_preview_jpeg(self, client, slide_id):
        """GET patch preview returns a JPEG image."""
        preview = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
            },
        ).json()
        extraction_id = preview["extraction_id"]
        patch_id = preview["patches"][0]["patch_id"]

        resp = client.get(
            f"/api/slides/{slide_id}/patches/{extraction_id}/preview/{patch_id}"
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "image/jpeg"
        assert len(resp.content) > 0
        # JPEG magic bytes.
        assert resp.content[:2] == b"\xff\xd8"
        # Spatial metadata in headers.
        assert "x-patch-x-level0" in {k.lower() for k in resp.headers.keys()}

    def test_patch_preview_spatial_correctness(self, client, slide_id):
        """Patch preview headers match the grid metadata."""
        preview = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
            },
        ).json()
        extraction_id = preview["extraction_id"]
        p0 = preview["patches"][0]

        resp = client.get(
            f"/api/slides/{slide_id}/patches/{extraction_id}/preview/{p0['patch_id']}"
        )
        assert resp.status_code == 200
        headers = {k.lower(): v for k, v in resp.headers.items()}
        assert int(headers["x-patch-x-level0"]) == p0["x_level0"]
        assert int(headers["x-patch-y-level0"]) == p0["y_level0"]
        assert int(headers["x-patch-w-level0"]) == p0["width_level0"]
        assert int(headers["x-patch-h-level0"]) == p0["height_level0"]

    def test_patch_not_found(self, client, slide_id):
        resp = client.get(
            f"/api/slides/{slide_id}/patches/ext_nonexistent/preview/p_nonexistent"
        )
        assert resp.status_code == 404


class TestPatchExtractionPersistence:
    def test_extract_persists_to_disk(self, client, slide_id, settings):
        """POST /patches/extract saves HDF5 + manifest."""
        resp = client.post(
            f"/api/slides/{slide_id}/patches/extract",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                },
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["extraction_id"].startswith("ext_")
        assert data["patch_count"] > 0

        # Check files exist: located via settings, not through the response (D-16).
        out_dir = settings.processed_dir / slide_id / data["extraction_id"]
        assert (out_dir / "patches.h5").exists()
        assert (out_dir / "patch_manifest.json").exists()

        # Verify manifest content.
        import json

        manifest = json.loads((out_dir / "patch_manifest.json").read_text())
        assert manifest["slide_id"] == slide_id
        assert manifest["patch_count"] == data["patch_count"]
        assert manifest["coordinate_system"] == "level0_wsi_pixels"

        # Verify HDF5 content.
        import h5py

        with h5py.File(str(out_dir / "patches.h5"), "r") as f:
            assert "patch_id" in f
            assert "x_level0" in f
            assert f["x_level0"].shape[0] == data["patch_count"]


# --------------------------------------------------------------------------- #
# MPP tolerance (HYG-02, D-05..D-12)
# --------------------------------------------------------------------------- #
def _target_mpp_body(**extra) -> dict:
    extraction = {
        "resolution_mode": "target_mpp",
        "target_mpp_x": 0.5,
        "target_mpp_y": 0.5,
        **extra,
    }
    return {"extraction": extraction}


def _set_slide_mpp(monkeypatch, value: float) -> None:
    monkeypatch.setattr("app.services.patch_service._get_mpp", lambda osr, axis: value)


def test_preview_target_mpp_within_tolerance(client, slide_id, monkeypatch):
    """Tracer: a 0.5023 um/px slide previews in target_mpp mode, tolerance recorded."""
    _set_slide_mpp(monkeypatch, 0.499)
    strict = client.post(f"/api/slides/{slide_id}/patches/preview", json=_target_mpp_body())
    assert strict.status_code == 200, strict.text
    a = strict.json()
    assert a["mpp_tolerance_applied"] is False

    _set_slide_mpp(monkeypatch, 0.5023)
    tolerant = client.post(f"/api/slides/{slide_id}/patches/preview", json=_target_mpp_body())
    assert tolerant.status_code == 200, tolerant.text
    b = tolerant.json()
    assert b["mpp_tolerance_applied"] is True
    assert b["effective_mpp_x"] == pytest.approx(0.5023)
    assert b["effective_mpp_y"] == pytest.approx(0.5023)
    assert b["footprint_w"] == 256 and b["footprint_h"] == 256

    # The key gains the tolerance only when it changed the geometry (D-08).
    assert a["extraction_id"] != b["extraction_id"]


def test_extract_patch_count_limit_is_422(client, slide_id):
    """HYG-02 / D-11: exceeding max_patch_count is an explicit 422, never a truncation."""
    resp = client.post(
        f"/api/slides/{slide_id}/patches/extract",
        json={"extraction": {**_NATIVE_L0["extraction"], "max_patch_count": 1}},
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["code"] == "patch_count_limit_exceeded"


def test_preview_target_mpp_outside_tolerance_is_422(client, slide_id, monkeypatch):
    _set_slide_mpp(monkeypatch, 0.53)
    resp = client.post(f"/api/slides/{slide_id}/patches/preview", json=_target_mpp_body())
    assert resp.status_code == 422, resp.text
    err = resp.json()["error"]
    assert err["code"] == "extraction_config_error"
    assert "finer" in err["detail"]


def test_preview_strict_when_tolerance_zero(client, slide_id, monkeypatch):
    _set_slide_mpp(monkeypatch, 0.5023)
    resp = client.post(
        f"/api/slides/{slide_id}/patches/preview",
        json=_target_mpp_body(mpp_tolerance=0),
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["code"] == "extraction_config_error"


def test_mpp_tolerance_out_of_range_is_422(client, slide_id, monkeypatch):
    _set_slide_mpp(monkeypatch, 0.5023)
    for bad in (-0.01, 0.1001):
        resp = client.post(
            f"/api/slides/{slide_id}/patches/preview",
            json=_target_mpp_body(mpp_tolerance=bad),
        )
        assert resp.status_code == 422, (bad, resp.text)
    # Exactly 0.10 is accepted and tolerates 0.5023.
    resp = client.post(
        f"/api/slides/{slide_id}/patches/preview",
        json=_target_mpp_body(mpp_tolerance=0.10),
    )
    assert resp.status_code == 200, resp.text
    # Exactly 0.0 passes validation and then fails the strict geometry check.
    resp = client.post(
        f"/api/slides/{slide_id}/patches/preview",
        json=_target_mpp_body(mpp_tolerance=0.0),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "extraction_config_error"


def test_extract_under_tolerance_writes_resolution_block(client, slide_id, settings, monkeypatch):
    import json

    _set_slide_mpp(monkeypatch, 0.5023)
    resp = client.post(
        f"/api/slides/{slide_id}/patches/extract", json=_target_mpp_body()
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["mpp_tolerance_applied"] is True
    assert data["effective_mpp_x"] == pytest.approx(0.5023)

    manifest = json.loads(
        (settings.processed_dir / slide_id / data["extraction_id"] / "patch_manifest.json").read_text()
    )
    res = manifest["resolution"]
    assert res["mpp_tolerance_applied"] is True
    assert res["effective_mpp_x"] == pytest.approx(0.5023)
    assert res["relative_mpp_error_x"] == pytest.approx(0.0046)
    assert manifest["extraction_config"]["mpp_tolerance"] == 0.05

    # The persisted extraction is listed with its resolution block.
    listed = client.get(f"/api/slides/{slide_id}/patch-extractions").json()
    mine = next(e for e in listed if e["extraction_id"] == data["extraction_id"])
    assert mine["resolution"]["mpp_tolerance_applied"] is True


def test_extraction_id_unchanged_for_native_request(client, slide_id, settings):
    """A request the tolerance did not touch keeps today's ID formula (D-08)."""
    from wsi_ai.imaging.patch_extraction import ExtractionResolutionMode, PatchExtractionConfig
    from wsi_ai.imaging.patch_manifest import compute_extraction_id

    resp = client.post(f"/api/slides/{slide_id}/patches/extract", json=_NATIVE_L0)
    assert resp.status_code == 200, resp.text
    config = PatchExtractionConfig(
        resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=0
    )
    assert resp.json()["extraction_id"] == compute_extraction_id(slide_id, config, None, None)
    assert resp.json()["mpp_tolerance_applied"] is False
