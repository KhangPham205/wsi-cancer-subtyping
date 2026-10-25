"""Phase 3 against a genuine SVS (CMU-1.svs) and its real Phase 2 manifest.

Runs only when a real .svs, a persisted Phase 2 manifest for it, and the
encoder weights are present. It exercises the production path: API ->
job store -> separate worker process -> real ResNet-50 encoder (CUDA if
available) -> persistent feature cache in data/processed.

No trained classifier exists for any real task in this repository, so the
prediction check asserts the honest "model unavailable" response. The
synthetic-checkpoint check at the end only verifies that real embeddings flow
through the MIL predictor; its output is discarded, never persisted, and is
not a prediction.
"""

from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np
import pytest
from app.core.config import Settings
from app.main import create_app
from tests.settings_factory import assistant_tmp_kwargs
from fastapi.testclient import TestClient
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec
from wsi_ai.slide_identity import compute_slide_id

REPO = Path(__file__).resolve().parents[3]
RAW = REPO / "data" / "raw"
PROCESSED = REPO / "data" / "processed"
WEIGHTS = REPO / "data" / "models" / "encoders"
REAL_SVS = sorted(RAW.glob("*.svs"))
HAS_WEIGHTS = encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), WEIGHTS)["available"]

pytestmark = pytest.mark.skipif(not REAL_SVS or not HAS_WEIGHTS, reason="needs a real .svs and encoder weights")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    settings = Settings(
        data_dir=RAW, processed_dir=PROCESSED, encoder_weights_dir=WEIGHTS,
        models_dir=tmp_path_factory.mktemp("empty_models"), jobs_dir=tmp_path_factory.mktemp("jobs"),
        ai_worker_enabled=True, max_open_slides=2, openslide_cache_bytes=0,
        **assistant_tmp_kwargs(tmp_path_factory.mktemp("assistant")),
    )
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture(scope="module")
def slide_and_extraction(client):
    slides = client.get("/api/slides").json()
    for slide in slides:
        ready = [e for e in client.get(f"/api/slides/{slide['slide_id']}/patch-extractions").json()
                 if e["status"] == "ready"]
        if ready:
            return slide["slide_id"], max(ready, key=lambda e: e["patch_count"])
    pytest.skip("No ready Phase 2 manifest for the real slide (run test_phase2_real_svs.py first).")


def wait_job(client, job_id, timeout=1800):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.5)
    raise AssertionError(f"job did not finish: {job}")


def test_real_feature_extraction_through_worker(client, slide_and_extraction):
    sid, ext = slide_and_extraction
    t0 = time.time()
    r = client.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext["extraction_id"]})
    assert r.status_code in (200, 202), r.text
    body = r.json()
    if body["status"] != "completed":
        job = wait_job(client, body["job"]["job_id"])
        assert job["status"] == "completed", job
        assert job["progress_done"] == job["progress_total"] == ext["patch_count"]
    feat = client.get(f"/api/slides/{sid}/features/{body['feature_id']}").json()
    assert feat["status"] == "completed"
    cache = feat["cache"]
    assert cache["patch_count"] == ext["patch_count"] and cache["embedding_dim"] == 1024
    rt = cache["runtime"]
    print(f"\nReal SVS features: {cache['patch_count']}x{cache['embedding_dim']} on {rt['device']['device']} "
          f"({rt['precision']}), {rt['runtime_seconds']} s, {rt['patches_per_second']} patches/s, "
          f"peak VRAM {rt['peak_gpu_memory_allocated_bytes']}, worker peak RSS {rt['process_peak_rss_bytes']}; "
          f"wall {time.time() - t0:.1f} s")

    again = client.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext["extraction_id"]})
    assert again.status_code == 200 and again.json()["status"] == "completed"


def test_embeddings_align_with_real_patch_preview(client, slide_and_extraction):
    """Row i of the real feature cache corresponds to Phase 2 patch i (same pixels as the preview)."""
    import h5py
    from wsi_ai.features.patch_dataset import ManifestPatchDataset
    from wsi_ai.imaging.patch_manifest import load_patch_manifest

    sid, ext = slide_and_extraction
    cache = client.get(f"/api/slides/{sid}/features").json()[0]
    manifest = load_patch_manifest(PROCESSED / sid / ext["extraction_id"])
    with h5py.File(PROCESSED / sid / "features" / cache["feature_id"] / "features.h5") as f:
        assert np.array_equal(f["x_level0"][()], manifest.x_level0)
        assert [p.decode() for p in f["patch_id"][:5]] == manifest.patch_ids[:5]

    # The Phase 2 preview endpoint serves from its in-memory grid: regenerate the
    # (deterministic) tissue mask and grid with the manifest's configuration.
    mask_id = manifest.metadata.get("tissue_mask_id")
    if mask_id is not None and client.post(f"/api/slides/{sid}/tissue-mask").json()["mask_id"] != mask_id:
        pytest.skip("Manifest used non-default tissue parameters; pixel-parity check skipped.")
    cfg = manifest.extraction_config
    grid = client.post(f"/api/slides/{sid}/patches/preview", json={
        "extraction": {k: cfg[k] for k in ("output_width", "output_height", "resolution_mode", "native_level",
                                          "min_tissue_fraction", "max_patch_count")},
        "tissue_mask_id": manifest.metadata.get("tissue_mask_id"),
    })
    if grid.status_code != 200 or grid.json()["extraction_id"] != manifest.extraction_id:
        pytest.skip("Tissue mask for this manifest is not in memory; pixel-parity check skipped.")
    # The slide behind this extraction, not just the first .svs: data/raw may hold several real slides.
    slide_path = next(p for p in REAL_SVS if compute_slide_id(p.relative_to(RAW)) == sid)
    ds = ManifestPatchDataset(slide_path, manifest, get_encoder_spec(DEFAULT_ENCODER_ID).preprocessing)
    for row in (0, manifest.patch_count // 2):
        jpeg = client.get(f"/api/slides/{sid}/patches/{manifest.extraction_id}/preview/{manifest.patch_ids[row]}")
        # The preview is our pixels JPEG-encoded (quality 90): identical input
        # pixels give byte-identical JPEG output.
        buf = io.BytesIO()
        ds.read_image(row).save(buf, format="JPEG", quality=90)
        assert jpeg.content == buf.getvalue()
    ds.close()


def test_prediction_is_honestly_unavailable_without_trained_model(client, slide_and_extraction):
    sid, ext = slide_and_extraction
    assert client.get("/api/models").json() == []
    r = client.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext["extraction_id"], "model_id": "none"})
    assert r.status_code == 404
    assert "Model unavailable — training/checkpoint required." in r.json()["error"]["detail"]
    status = client.get(f"/api/slides/{sid}/analysis-status").json()
    assert status["inference_results"] == []


def test_real_embeddings_flow_through_mil_predictor(client, slide_and_extraction, tmp_path):
    """Mechanics only: a random-init synthetic checkpoint consumes the real bag.

    Nothing is written to data/processed and the output is not a prediction.
    """
    import torch
    from wsi_ai.features.feature_store import (
        FEATURE_ALGORITHM,
        FEATURE_ALGORITHM_VERSION,
        list_feature_caches,
        open_feature_cache,
    )
    from wsi_ai.inference.predictor import MILPredictor
    from wsi_ai.models.abmil import ABMIL, ABMILConfig
    from wsi_ai.models.checkpoint import (
        CheckpointContract,
        patch_signature,
        save_checkpoint,
        software_versions,
    )
    from wsi_ai.models.model_registry import ModelRegistry

    sid, ext = slide_and_extraction
    # Since Phase 8 the same extraction can also hold ConvNeXtV2-T and Swin-T caches (768-d);
    # this mechanics test uses the 1024-d ResNet-50 baseline cache.
    meta = next(m for m in list_feature_caches(PROCESSED, sid)
                if m["identity"]["extraction_id"] == ext["extraction_id"]
                and m["identity"]["encoder_id"] == DEFAULT_ENCODER_ID)
    entry = open_feature_cache(PROCESSED / sid / "features" / meta["feature_id"])
    ident = entry.identity
    torch.manual_seed(0)
    contract = CheckpointContract(
        model_id="synthetic_mechanics", model_version="0", architecture="abmil",
        model_config=ABMILConfig(in_dim=1024, num_classes=3).to_dict(),
        task={"task_id": "synthetic_task", "task_name": "synthetic", "label_mapping": {"x": 0, "y": 1, "z": 2},
              "num_classes": 3, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={k: ident[k] for k in ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
        patch_extraction=patch_signature(entry.manifest["source_patch_manifest"]["extraction_config"]),
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={}, software=software_versions(), provenance="synthetic_test_fixture",
    )
    save_checkpoint(tmp_path / contract.model_id, contract, ABMIL(ABMILConfig.from_dict(contract.model_config)))
    predictor = MILPredictor.from_registry(ModelRegistry(tmp_path, allow_synthetic=True), contract.model_id,
                                           "auto", instance_chunk_size=1000)
    predictor.validate_features(entry.manifest)
    emb = entry.load_embeddings()
    a = predictor.predict(emb)
    b = predictor.predict(emb)
    assert a.attention.shape == (entry.patch_count,)
    assert abs(float(a.probabilities.sum()) - 1.0) < 1e-5
    assert np.allclose(a.probabilities, b.probabilities)
    assert not any((PROCESSED / sid / "inference").glob("*"))
