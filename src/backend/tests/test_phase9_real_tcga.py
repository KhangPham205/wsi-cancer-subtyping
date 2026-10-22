"""Phase 9 real verification: the registered deployed V4 predicts on a development slide (FUS-02, 09-02).

Runs only after 09-03 has registered V4 (``tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1``) and the pinned
Phase 8 artifacts exist. Until then it SKIPS with a reason naming the missing prerequisite; 09-26 runs it unskipped.

The slide is a **development** slide chosen from the frozen split (never a test-split slide, D-03) and is in-sample
for the refit, so its prediction is not evidence about the model and the test asserts nothing about the true class.
R-40: the test never writes into the real ``data/processed`` or ``data/models``. Everything the app writes (results,
jobs, logs) lands in ``tmp_path``; the real raw slide directory and the encoder weights are only read (weights are
symlinked), and the pinned slide manifest, the two feature caches and the registered model directories are COPIED
into tmp exactly as the verified Phase 7 template does. Real locations come from ``data_root()`` because the autouse
fixture points every ``WSI_*`` variable at tmp.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from tests.settings_factory import assistant_tmp_kwargs
from fastapi.testclient import TestClient
from wsi_ai import privacy
from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec
from wsi_ai.inference.results import model_confidence
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED
from wsi_ai.models.model_card import MODEL_CARD_FILE
from wsi_ai.runtime.gpu_lease import GpuLease
from wsi_ai.runtime.paths import data_root, gpu_lock_path

V4_MODEL_ID = "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1"
TASK_ID = "tcga_nsclc_luad_lusc"
CLASSES = {"LUAD", "LUSC"}
CNN_ENCODER = "convnextv2_tiny_in22k_imagenet"
TRANSFORMER_ENCODER = "swin_tiny_in22k_imagenet"
V4_ENCODERS = [CNN_ENCODER, TRANSFORMER_ENCODER]  # contract order: CNN part, then transformer part
NOT_DEPLOYED_VARIANTS = {"V1", "V2", "V3", "V5"}
FORBIDDEN_FINDINGS = {"TCGA_BARCODE", "GDC_UUID", "PATH_LIKE"}
RESIDUAL_TOLERANCE = 1e-3  # D-12


def _real_locations() -> dict[str, Path]:
    root = data_root()
    split_dir = root / "splits" / TASK_ID
    return {
        "registered V4 dir": root / "models" / "checkpoints" / V4_MODEL_ID,
        "frozen split cv_split_v1.json": split_dir / "cv_split_v1.json",
        "cohort_features_v1.json": split_dir / "cohort_features_v1.json",
        "registered checkpoints dir": root / "models" / "checkpoints",
        "installed encoder weights dir": root / "models" / "encoders",
        "real processed dir": root / "processed",
        "real raw data dir": root / "raw",
    }


def _missing_prerequisite() -> str | None:
    """Reason naming the first missing prerequisite, or ``None`` when the real run can start."""
    locations = _real_locations()
    v4 = locations["registered V4 dir"]
    for name, path in locations.items():
        if name == "registered V4 dir":
            if not ((v4 / "checkpoint.json").is_file() and (v4 / MODEL_CARD_FILE).is_file()):
                return f"no registered V4 model (checkpoint.json and {MODEL_CARD_FILE} in {V4_MODEL_ID}); run 09-03 first"
        elif not path.exists():
            return f"missing {name}"
    for encoder_id in V4_ENCODERS:
        if not encoder_availability(get_encoder_spec(encoder_id), locations["installed encoder weights dir"])["available"]:
            return f"the installed {encoder_id} weights are not available"
    return None


_MISSING = _missing_prerequisite()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=f"Phase 9 real V4 prerequisite: {_MISSING}")


def _pick_dev_slide(processed: Path) -> tuple[str, str, dict[str, str]]:
    """A development slide (D-03): first by sorted slide_id that is NOT in the frozen split's test set and whose pinned
    manifest dir and both dual feature caches exist. Returns ``(slide_id, extraction_id, {encoder_id: feature_id})``."""
    locations = _real_locations()
    split = json.loads(locations["frozen split cv_split_v1.json"].read_text(encoding="utf-8"))
    test_ids = set(split["test"]["slide_ids"])
    cohort = json.loads(locations["cohort_features_v1.json"].read_text(encoding="utf-8"))
    for row in sorted(cohort["slides"], key=lambda r: r["slide_id"]):
        slide_id = row["slide_id"]
        if row.get("status") != "ok" or row.get("partition") == "test" or slide_id in test_ids:
            continue
        feature_ids = {encoder_id: row["feature_ids"].get(encoder_id) for encoder_id in V4_ENCODERS}
        if not all(feature_ids.values()):
            continue
        ext_id = row["extraction_id"]
        caches_present = all((processed / slide_id / "features" / fid).is_dir() for fid in feature_ids.values())
        if (processed / slide_id / ext_id).is_dir() and caches_present:
            return slide_id, ext_id, feature_ids  # type: ignore[return-value]
    pytest.skip("no development slide has its pinned manifest and both dual feature caches in data/processed")


def _wait_job(client: TestClient, job_id: str, timeout: float = 900) -> dict:
    deadline = time.time() + timeout
    job: dict = {}
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.5)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def _inference_listing(processed: Path, slide_id: str) -> list[str]:
    directory = processed / slide_id / "inference"
    return sorted(p.name for p in directory.iterdir()) if directory.is_dir() else []


def _assert_public(name: str, payload: object) -> None:
    findings = [f for f in privacy.scan_public_payload(payload) if f.kind in FORBIDDEN_FINDINGS]
    # A finding here is a Phase 6 D-49 redaction defect: report it, do not work around it.
    assert not findings, f"{name}: identifier leak kinds {sorted({f.kind for f in findings})} at {[f.pointer for f in findings]}"


def test_real_v4_prediction_on_dev_slide(tmp_path: Path) -> None:
    locations = _real_locations()
    real_processed = locations["real processed dir"]
    slide_id, ext_id, feature_ids = _pick_dev_slide(real_processed)
    expected_cache_ids = [feature_ids[encoder_id] for encoder_id in V4_ENCODERS]

    lock = gpu_lock_path(jobs_dir=data_root() / "jobs")
    holder = GpuLease.read_holder(lock)
    if holder is not None:
        pytest.skip(f"GPU lease held by {holder.holder_kind}/{holder.purpose}")

    # Everything the app writes goes to tmp: copies of the pinned artifacts, never the real directories.
    processed = tmp_path / "processed"
    shutil.copytree(real_processed / slide_id / ext_id, processed / slide_id / ext_id)
    for feature_id in expected_cache_ids:
        shutil.copytree(real_processed / slide_id / "features" / feature_id, processed / slide_id / "features" / feature_id)
    # The registered V0..V5 directories are copied so GET /api/models lists the deployed flag of every variant.
    models = tmp_path / "models"
    models.mkdir()
    for directory in sorted(locations["registered checkpoints dir"].iterdir()):
        if directory.is_dir() and (directory / "checkpoint.json").is_file():
            shutil.copytree(directory, models / directory.name)
    assert (models / V4_MODEL_ID / "checkpoint.json").is_file()
    encoders = tmp_path / "encoders"
    encoders.mkdir()
    for encoder_id in V4_ENCODERS:  # read-only: weights are only loaded by the worker
        (encoders / encoder_id).symlink_to(locations["installed encoder weights dir"] / encoder_id)
    jobs = tmp_path / "jobs"
    real_inference_before = _inference_listing(real_processed, slide_id)

    settings = Settings(
        data_dir=locations["real raw data dir"],  # read-only: slides are only opened
        processed_dir=processed,
        models_dir=models,
        encoder_weights_dir=encoders,
        jobs_dir=jobs,
        ai_worker_enabled=True,
        max_open_slides=2,
        openslide_cache_bytes=0,
        **assistant_tmp_kwargs(tmp_path),
    )
    with TestClient(create_app(settings)) as client:
        slides = client.get("/api/slides")
        assert slides.status_code == 200
        if slide_id not in {s["slide_id"] for s in slides.json()}:
            pytest.skip("the development slide is not discoverable in the real raw data directory")
        meta = client.get(f"/api/slides/{slide_id}")
        assert meta.status_code == 200

        resp = client.post(f"/api/slides/{slide_id}/predict", json={"extraction_id": ext_id, "model_id": V4_MODEL_ID})
        assert resp.status_code in (200, 202), resp.text
        body = resp.json()
        if body["status"] != "completed":
            job = _wait_job(client, body["job"]["job_id"])
            assert job["status"] == "completed", job
        inf = client.get(f"/api/inference/{body['inference_id']}")
        assert inf.status_code == 200, inf.text
        inference = inf.json()
        result = inference["result"]

        assert result["model_provenance"] == PROVENANCE_TRAINED == "trained_on_labeled_data"
        assert result["model_id"] == V4_MODEL_ID
        assert result["encoder_ids"] == V4_ENCODERS and len(result["encoder_ids"]) == 2
        assert result["feature_cache_ids"] == expected_cache_ids and inference["feature_ids"] == expected_cache_ids
        assert result["pipeline_version"] == "1.1.0"
        assert result["feature_cache_hits"] == [True, True]
        pred = result["predicted_class"]
        assert pred in CLASSES
        assert result["has_class_contribution"] is True
        assert result["class_contribution_residual_max"] is not None
        assert result["class_contribution_residual_max"] <= RESIDUAL_TOLERANCE
        calibrated = result["calibrated_class_probabilities"]
        assert model_confidence(result) == (calibrated[pred], True)
        assert abs(sum(calibrated.values()) - 1.0) < 1e-6
        raw = result["class_probabilities"]
        assert max(calibrated, key=calibrated.get) == max(raw, key=raw.get) == pred

        models_resp = client.get("/api/models")
        assert models_resp.status_code == 200
        listing = models_resp.json()
        (v4,) = [m for m in listing if m["model_id"] == V4_MODEL_ID]
        assert v4["variant"] == "V4" and v4["deployed"] is True
        others = [m for m in listing if m["variant"] in NOT_DEPLOYED_VARIANTS]
        assert others, "the registered V1-V3/V5 directories must be listed for the deployed check"
        assert all(m["deployed"] is False for m in others), [(m["model_id"], m["variant"]) for m in others if m["deployed"]]

        _assert_public("/api/slides", slides.json())
        _assert_public("slide metadata", meta.json())
        _assert_public("/api/models", listing)
        _assert_public("inference result", inference)

    # R-40: the real processed dir gained no inference result; the result went to tmp.
    assert _inference_listing(real_processed, slide_id) == real_inference_before
    assert any((processed / slide_id / "inference").iterdir())
