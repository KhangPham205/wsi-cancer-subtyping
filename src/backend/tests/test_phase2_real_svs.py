"""Integration tests against a genuine SVS file (CMU-1.svs).

These tests run only when a real .svs file is present in data/raw/.
They verify the full Phase 2 pipeline: tissue detection → overlay → patch grid →
patch preview → persistence, all against a real scanner-produced WSI.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# Detect real SVS files in the actual data/raw directory.
_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"
_REAL_SVS = sorted(_DATA_DIR.glob("*.svs")) if _DATA_DIR.is_dir() else []


@pytest.fixture(scope="module")
def real_svs_path() -> Path:
    if not _REAL_SVS:
        pytest.skip("No genuine .svs file in data/raw/")
    return _REAL_SVS[0]


@pytest.fixture(scope="module")
def real_client(real_svs_path: Path, tmp_path_factory):
    """TestClient pointed at the real data directory."""
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app

    # Explicit processed_dir: the persisted CMU-1 manifest is the real Phase 2
    # artifact consumed by the Phase 3 real-SVS feature-extraction test.
    from tests.settings_factory import assistant_tmp_kwargs

    settings = Settings(
        data_dir=real_svs_path.parent,
        processed_dir=real_svs_path.parent.parent / "processed",
        jobs_dir=tmp_path_factory.mktemp("jobs"),
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
        cors_origins="*",
        **assistant_tmp_kwargs(tmp_path_factory.mktemp("assistant")),
    )
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def real_slide_id(real_client) -> str:
    resp = real_client.get("/api/slides")
    assert resp.status_code == 200
    slides = resp.json()
    assert slides, "No slides discovered in data/raw/"
    return slides[0]["slide_id"]


class TestRealSVSPhase2:
    """Full Phase 2 pipeline against a genuine SVS."""

    def test_metadata_has_mpp(self, real_client, real_slide_id):
        """CMU-1.svs should have MPP metadata."""
        resp = real_client.get(f"/api/slides/{real_slide_id}")
        meta = resp.json()
        assert meta["width"] > 0 and meta["height"] > 0
        print(f"\nReal SVS: {meta['width']}×{meta['height']}, "
              f"mpp=({meta['mpp_x']}, {meta['mpp_y']}), "
              f"vendor={meta['vendor']}, levels={meta['level_count']}")

    def test_tissue_detection(self, real_client, real_slide_id):
        """Tissue detection on real SVS produces a non-trivial mask."""
        resp = real_client.post(f"/api/slides/{real_slide_id}/tissue-mask")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        print(f"\nTissue fraction: {data['tissue_fraction']:.4f}")
        print(f"Mask size: {data['mask_width']}×{data['mask_height']}")
        print(f"Algorithm: {data['algorithm_name']} v{data['algorithm_version']}")
        # A real tissue slide should have some tissue.
        assert data["tissue_fraction"] > 0.0
        assert data["tissue_fraction"] < 1.0  # And some background.

    def test_overlay_png_valid(self, real_client, real_slide_id):
        """Overlay PNG is a valid image."""
        mask = real_client.post(f"/api/slides/{real_slide_id}/tissue-mask").json()
        resp = real_client.get(f"/api/slides/{real_slide_id}/tissue-mask/{mask['mask_id']}/overlay")
        assert resp.status_code == 200
        assert resp.content[:4] == b"\x89PNG"
        print(f"\nOverlay PNG: {len(resp.content)} bytes")

    def test_patch_grid_native_level(self, real_client, real_slide_id):
        """Patch grid at native level 0 on real SVS."""
        resp = real_client.post(
            f"/api/slides/{real_slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                    "min_tissue_fraction": 0.1,
                },
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        print(f"\nPatch grid (native L0): {data['accepted_count']} accepted "
              f"out of {data['total_candidates']} candidates")
        assert data["total_candidates"] > 0

    def test_patch_grid_target_mpp(self, real_client, real_slide_id):
        """Patch grid at target MPP on real SVS (if MPP available)."""
        meta = real_client.get(f"/api/slides/{real_slide_id}").json()
        if meta["mpp_x"] is None or meta["mpp_y"] is None:
            pytest.skip("Slide has no MPP metadata")

        resp = real_client.post(
            f"/api/slides/{real_slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "target_mpp",
                    "target_mpp_x": 0.5,
                    "target_mpp_y": 0.5,
                    "min_tissue_fraction": 0.1,
                },
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        print(f"\nPatch grid (target MPP 0.5): {data['accepted_count']} accepted, "
              f"footprint={data['footprint_w']}×{data['footprint_h']}")
        assert data["footprint_w"] > 0

    def test_patch_preview_real(self, real_client, real_slide_id):
        """Read a real patch from the SVS and verify it's a valid JPEG."""
        # First generate a mask for tissue filtering.
        mask = real_client.post(f"/api/slides/{real_slide_id}/tissue-mask").json()

        grid = real_client.post(
            f"/api/slides/{real_slide_id}/patches/preview",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                    "min_tissue_fraction": 0.1,
                },
                "tissue_mask_id": mask["mask_id"],
            },
        ).json()

        if not grid["patches"]:
            pytest.skip("No accepted patches")

        p0 = grid["patches"][0]
        resp = real_client.get(
            f"/api/slides/{real_slide_id}/patches/{grid['extraction_id']}/preview/{p0['patch_id']}"
        )
        assert resp.status_code == 200
        assert resp.content[:2] == b"\xff\xd8"  # JPEG magic
        print(f"\nPatch preview: {len(resp.content)} bytes, "
              f"pos=({p0['x_level0']}, {p0['y_level0']}), "
              f"tissue={p0['estimated_tissue_fraction']:.3f}")

    def test_persistent_extraction(self, real_client, real_slide_id, real_svs_path):
        """Full persistent extraction with HDF5 + manifest."""
        mask = real_client.post(f"/api/slides/{real_slide_id}/tissue-mask").json()
        resp = real_client.post(
            f"/api/slides/{real_slide_id}/patches/extract",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                    "min_tissue_fraction": 0.1,
                    "max_patch_count": 5000,
                },
                "tissue_mask_id": mask["mask_id"],
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        print(
            f"\nPersistent extraction: {data['patch_count']} patches saved "
            f"as {data['extraction_id']}"
        )

        import h5py
        import json

        # Artifacts are located via the processed dir, not through the response (D-16).
        out_dir = real_svs_path.parent.parent / "processed" / real_slide_id / data["extraction_id"]
        assert (out_dir / "patches.h5").exists()
        assert (out_dir / "patch_manifest.json").exists()

        with h5py.File(str(out_dir / "patches.h5"), "r") as f:
            count = f["x_level0"].shape[0]
            assert count == data["patch_count"]

        manifest = json.loads((out_dir / "patch_manifest.json").read_text())
        assert manifest["slide_id"] == real_slide_id
        assert manifest["coordinate_system"] == "level0_wsi_pixels"


# --------------------------------------------------------------------------- #
# HYG-02 identity gate: runs against a TEMP processed_dir only (never data/processed)
# --------------------------------------------------------------------------- #
_PINNED_CMU1_SLIDE_ID = "slide_f1b85e66658ec8c9"
_PINNED_CMU1_MASK_ID = "mask_bca7cc324f46078c"
_PINNED_CMU1_EXTRACTION_ID = "ext_8517d0cebf0b6e74"
_PINNED_CMU1_FINGERPRINT = "a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da"


def test_cmu1_extraction_id_and_fingerprint_unchanged(tmp_path):
    """The shipped CMU-1 identity must not move (HYG-02, D-08, R-level proof).

    Builds its own client on a tmp processed_dir so it can never overwrite the
    real data/processed artifact, then re-extracts CMU-1 in the pinned native
    configuration and compares the extraction ID and manifest fingerprint.
    """
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app
    from wsi_ai.imaging.patch_manifest import load_patch_manifest
    from wsi_ai.slide_identity import compute_slide_id

    if not (_DATA_DIR / "CMU-1.svs").is_file():
        pytest.skip("No genuine CMU-1.svs in data/raw/")
    slide_id = compute_slide_id("CMU-1.svs")
    assert slide_id == _PINNED_CMU1_SLIDE_ID

    processed = tmp_path / "processed"
    from tests.settings_factory import assistant_tmp_kwargs

    settings = Settings(
        data_dir=_DATA_DIR,
        processed_dir=processed,
        jobs_dir=tmp_path / "jobs",
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
        cors_origins="*",
        **assistant_tmp_kwargs(tmp_path / "assistant"),
    )
    with TestClient(create_app(settings)) as client:
        listed = client.get("/api/slides")
        assert listed.status_code == 200, listed.text
        assert slide_id in {s["slide_id"] for s in listed.json()}

        mask_resp = client.post(f"/api/slides/{slide_id}/tissue-mask")
        assert mask_resp.status_code == 200, mask_resp.text
        mask_id = mask_resp.json()["mask_id"]
        if mask_id != _PINNED_CMU1_MASK_ID:
            pytest.skip("CMU-1 file version differs from pinned artifact")

        resp = client.post(
            f"/api/slides/{slide_id}/patches/extract",
            json={
                "extraction": {
                    "resolution_mode": "native_level",
                    "native_level": 0,
                    "min_tissue_fraction": 0.1,
                    "max_patch_count": 5000,
                },
                "tissue_mask_id": mask_id,
            },
        )
        assert resp.status_code == 200, resp.text
        extraction_id = resp.json()["extraction_id"]

    assert extraction_id == _PINNED_CMU1_EXTRACTION_ID
    manifest = load_patch_manifest(processed / slide_id / extraction_id)
    assert manifest.fingerprint == _PINNED_CMU1_FINGERPRINT
