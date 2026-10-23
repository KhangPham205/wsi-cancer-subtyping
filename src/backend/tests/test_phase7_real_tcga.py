"""Phase 7 real verification: the registered V0 predicts on the D-04 development slide (D-35).

Runs only after the V0 refit has been registered (07-22) and the pinned Phase 7 artifacts exist. Until
then it SKIPS with a reason naming the missing prerequisite.

The slide is **in-sample** for the refit, so its prediction is not evidence about the model and the test
asserts nothing about the true class. R-40: the test never writes into the real ``data/processed`` or
``data/models``. Everything the app writes (results, jobs, logs) lands in ``tmp_path``; the real raw slide
directory is read-only, and the pinned manifest, the feature cache and the registered V0 directory are
COPIED into tmp. Real locations come from ``data_root()`` because the autouse fixture points every
``WSI_*`` variable at tmp.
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
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec
from wsi_ai.inference.results import model_confidence
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED
from wsi_ai.models.model_card import MODEL_CARD_FILE
from wsi_ai.runtime.gpu_lease import GpuLease
from wsi_ai.runtime.paths import data_root, gpu_lock_path

V0_MODEL_ID = "tcga_nsclc_v0_abmil_resnet50trunc_v1"
TASK_ID = "tcga_nsclc_luad_lusc"
CLASSES = {"LUAD", "LUSC"}
FORBIDDEN_FINDINGS = {"TCGA_BARCODE", "GDC_UUID", "PATH_LIKE"}


def real_split_path() -> Path:
    """The real frozen CV split (read only). Located from ``data_root()``: the autouse fixture points
    ``WSI_SPLITS_DIR`` at tmp, so ``splits_dir()`` would not find it."""
    return data_root() / "splits" / TASK_ID / "cv_split_v1.json"


def real_test_lock_access_count(*, split_path: Path | None = None, locks_root: Path | None = None) -> int:
    """How many times the real held-out test has been accessed, read only (RESEARCH C15, T-16-44).

    ``TestLock.from_cv_split_dict(...).access_count()`` reads the lock file when it exists and answers 0 otherwise; it
    never creates the directory or the file, and nothing here acquires the lock. ``locks_root`` defaults to the real
    ``data/eval_locks`` (``data_root()``, for the same reason as :func:`real_split_path`). A missing split means the
    test cannot have been unlocked, so the count is 0.
    """
    from wsi_ai.evaluation.test_lock import TestLock

    path = real_split_path() if split_path is None else split_path
    if not path.is_file():
        return 0
    root = data_root() / "eval_locks" if locks_root is None else locks_root
    return TestLock.from_cv_split_dict(json.loads(path.read_text(encoding="utf-8")), root=root).access_count()


def expected_held_out_status(access_count: int) -> str:
    """The ``held_out_test_status`` the real V0 card must carry for a lock that reports ``access_count`` (RESEARCH C15):
    not yet evaluated before the unlock, evaluated from the first counted access."""
    return "evaluated" if access_count >= 1 else "not_yet_evaluated"


def _real_locations() -> dict[str, Path]:
    root = data_root()
    return {
        "registered V0 dir": root / "models" / "checkpoints" / V0_MODEL_ID,
        "label CSV": root / "raw" / "tcga_nsclc" / "labels" / "tcga_nsclc_luad_lusc_v1.csv",
        "cohort_extractions_v1.json": root / "splits" / TASK_ID / "cohort_extractions_v1.json",
        "installed resnet50_trunc_imagenet weights": root / "models" / "encoders" / DEFAULT_ENCODER_ID,
        "real raw data dir": root / "raw",
    }


def _missing_prerequisite() -> str | None:
    """Reason naming the first missing prerequisite, or ``None`` when the real run can start."""
    locations = _real_locations()
    v0 = locations["registered V0 dir"]
    for name, path in locations.items():
        if name == "registered V0 dir":
            if not ((v0 / "checkpoint.json").is_file() and (v0 / MODEL_CARD_FILE).is_file()):
                return f"no registered V0 model (checkpoint.json and {MODEL_CARD_FILE} in {V0_MODEL_ID}); run 07-22 first"
        elif not path.exists():
            return f"missing {name}"
    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    if not encoder_availability(spec, locations["installed resnet50_trunc_imagenet weights"].parent)["available"]:
        return "the installed resnet50_trunc_imagenet weights are not available"
    return None


_MISSING = _missing_prerequisite()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=f"Phase 7 real V0 prerequisite: {_MISSING}")


def _pick_dev_slide(processed: Path) -> tuple[str, str, str]:
    """The D-04 slide: first dev slide by sorted slide_id whose pinned manifest dir and feature cache exist."""
    registry = json.loads(_real_locations()["cohort_extractions_v1.json"].read_text(encoding="utf-8"))
    for row in sorted(registry["slides"], key=lambda r: r["slide_id"]):
        if row.get("partition") != "dev":
            continue
        slide_id, ext_id, feat_id = row["slide_id"], row["extraction_id"], row["feature_id"]
        if (processed / slide_id / ext_id).is_dir() and (processed / slide_id / "features" / feat_id).is_dir():
            return slide_id, ext_id, feat_id
    pytest.skip("no dev slide in cohort_extractions_v1.json has its pinned manifest and feature cache in data/processed")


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


def test_real_v0_prediction_on_dev_slide(tmp_path: Path) -> None:
    locations = _real_locations()
    real_processed = data_root() / "processed"
    slide_id, ext_id, feat_id = _pick_dev_slide(real_processed)

    lock = gpu_lock_path(jobs_dir=data_root() / "jobs")
    holder = GpuLease.read_holder(lock)
    if holder is not None:
        pytest.skip(f"GPU lease held by {holder.holder_kind}/{holder.purpose}")

    # Everything the app writes goes to tmp: copies of the pinned artifacts, never the real directories.
    processed = tmp_path / "processed"
    shutil.copytree(real_processed / slide_id / ext_id, processed / slide_id / ext_id)
    shutil.copytree(real_processed / slide_id / "features" / feat_id, processed / slide_id / "features" / feat_id)
    models = tmp_path / "models"
    shutil.copytree(locations["registered V0 dir"], models / V0_MODEL_ID)
    encoders = tmp_path / "encoders"
    encoders.mkdir()
    (encoders / DEFAULT_ENCODER_ID).symlink_to(locations["installed resnet50_trunc_imagenet weights"])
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
            pytest.skip("the D-04 slide is not discoverable in the real raw data directory")
        meta = client.get(f"/api/slides/{slide_id}")
        assert meta.status_code == 200

        resp = client.post(f"/api/slides/{slide_id}/predict", json={"extraction_id": ext_id, "model_id": V0_MODEL_ID})
        assert resp.status_code in (200, 202), resp.text
        body = resp.json()
        if body["status"] != "completed":
            job = _wait_job(client, body["job"]["job_id"])
            assert job["status"] == "completed", job
        inf = client.get(f"/api/inference/{body['inference_id']}")
        assert inf.status_code == 200, inf.text
        result = inf.json()["result"]

        assert result["model_provenance"] == PROVENANCE_TRAINED == "trained_on_labeled_data"
        pred = result["predicted_class"]
        assert pred in CLASSES
        calibrated = result["calibrated_class_probabilities"]
        assert model_confidence(result) == (calibrated[pred], True)
        assert abs(sum(calibrated.values()) - 1.0) < 1e-6
        raw = result["class_probabilities"]
        assert max(calibrated, key=calibrated.get) == max(raw, key=raw.get) == pred
        assert result["feature_cache_hit"] is True

        models_resp = client.get("/api/models")
        assert models_resp.status_code == 200
        (entry,) = [m for m in models_resp.json() if m["model_id"] == V0_MODEL_ID]
        assert entry["honesty_level"] == "TRAINED-ON-REAL"
        # The card follows the real lock (read only): not_yet_evaluated before the unlock, evaluated once the lock counts
        # an access and the card was updated (plans 16-01 and 16-23).
        assert entry["held_out_test_status"] == expected_held_out_status(real_test_lock_access_count())
        assert entry["calibration_method"] == "temperature"

        _assert_public("/api/slides", slides.json())
        _assert_public("slide metadata", meta.json())
        _assert_public("/api/models", models_resp.json())
        _assert_public("inference result", result)

    # R-40: the real processed dir gained no inference result; the result went to tmp.
    assert _inference_listing(real_processed, slide_id) == real_inference_before
    assert any((processed / slide_id / "inference").iterdir())
