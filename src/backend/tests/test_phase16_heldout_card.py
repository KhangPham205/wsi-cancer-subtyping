"""Phase 16 real-state tests: the registered V0 and V4 cards follow the held-out lock (16-14, EVV-03, D-35).

Two kinds of test live here:

* unit tests of the read-only lock helpers (always run, tmp dirs only): the status a real V0 card is expected to carry
  is a function of the lock count, never of a guess (RESEARCH C15);
* ``test_registered_deployed_card_evaluated_access_count_1`` (skip-guarded): after the one counted access of plan 16-01
  and the card update of 16-23, ``GET /api/models`` serves V4 and V0 as ``evaluated`` with a ``held_out_test_access_count``
  equal to the lock's own count (``real_test_lock_access_count()``, 1 today, not a literal: it follows a counted second
  access, 16-31 IN-05b) and a held-out ROC-AUC with a two-number interval. Until then it SKIPS with a reason, because no
  evaluated real card exists.

Nothing here can spend the held-out test (T-16-44): the lock is only read, through ``TestLock.access_count()`` on a lock
path that is never created, and no function in this module acquires, runs an ``evaluate_test`` stage or scores a test
slide. The registered model directories are COPIED into ``tmp_path`` before the app reads them (R-40), so no real model
card or registry file is touched either.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from tests.settings_factory import assistant_tmp_kwargs
from tests.test_phase7_real_tcga import (
    V0_MODEL_ID,
    expected_held_out_status,
    real_split_path,
    real_test_lock_access_count,
)
from wsi_ai.models.model_card import MODEL_CARD_FILE
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.paths import data_root

V4_MODEL_ID = "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1"


def _split_dict(task_id: str = "tcga_nsclc_luad_lusc") -> dict:
    slide_ids = ["slide_0000000000000001", "slide_0000000000000002", "slide_0000000000000003"]
    digest = hashlib.sha256("\n".join(sorted(slide_ids)).encode("utf-8")).hexdigest()
    return {"schema": "cv-split/1.0", "task_id": task_id, "test": {"slide_ids": slide_ids, "slide_ids_sha256": digest}}


# --------------------------------------------------------------------------- the read-only lock helpers
@pytest.mark.parametrize("count, expected", [(0, "not_yet_evaluated"), (1, "evaluated"), (3, "evaluated")])
def test_expected_held_out_status_follows_the_lock_count(count: int, expected: str) -> None:
    """RESEARCH C15: V0 stays not_yet_evaluated at 0 accesses and is evaluated from the first counted access."""
    assert expected_held_out_status(count) == expected


def test_lock_count_is_read_only_and_never_creates_the_lock(tmp_path: Path) -> None:
    split = _split_dict()
    split_path = tmp_path / "splits" / "cv_split_v1.json"
    split_path.parent.mkdir()
    split_path.write_text(json.dumps(split), encoding="utf-8")
    locks = tmp_path / "eval_locks"

    assert real_test_lock_access_count(split_path=split_path, locks_root=locks) == 0
    assert not locks.exists(), "reading the count must not create the lock directory or file (T-16-44)"

    from wsi_ai.evaluation.test_lock import TestLock

    path = TestLock.from_cv_split_dict(split, root=locks).path
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"access_count": 2, "accesses": []}), encoding="utf-8")  # a lock written by hand
    assert real_test_lock_access_count(split_path=split_path, locks_root=locks) == 2


def test_lock_count_without_a_split_is_zero_and_creates_nothing(tmp_path: Path) -> None:
    locks = tmp_path / "eval_locks"
    assert real_test_lock_access_count(split_path=tmp_path / "missing.json", locks_root=locks) == 0
    assert not locks.exists()


def test_real_lock_paths_come_from_the_repo_root_not_the_isolated_environment() -> None:
    """The autouse fixture points WSI_EVAL_LOCKS_DIR and WSI_SPLITS_DIR at tmp; the real ones are under data/."""
    assert real_split_path() == data_root() / "splits" / "tcga_nsclc_luad_lusc" / "cv_split_v1.json"


# --------------------------------------------------------------------------- the skip-guarded real evaluated-card test
def _skip_reason() -> str | None:
    root = data_root() / "models" / "checkpoints"
    for model_id in (V4_MODEL_ID, V0_MODEL_ID):
        directory = root / model_id
        if not ((directory / "checkpoint.json").is_file() and (directory / MODEL_CARD_FILE).is_file()):
            return f"the registered model {model_id} is absent (checkpoint.json and {MODEL_CARD_FILE})"
    if not real_split_path().is_file():
        return "the real frozen split cv_split_v1.json is absent, so the held-out lock cannot be read"
    if real_test_lock_access_count() == 0:
        return "the real held-out lock reports 0 accesses: no evaluated real card exists before plan 16-01 unlocks the test"
    return None


def _copied_registry_settings(tmp_path: Path) -> Settings:
    """Settings over a COPY of the registered V4 and V0 model directories, so no real file is touched (R-40)."""
    models = tmp_path / "models"
    for model_id in (V4_MODEL_ID, V0_MODEL_ID):
        shutil.copytree(data_root() / "models" / "checkpoints" / model_id, models / model_id)
    raw = tmp_path / "raw"
    raw.mkdir()
    return Settings(
        data_dir=raw, processed_dir=tmp_path / "processed", models_dir=models, encoder_weights_dir=tmp_path / "encoders",
        jobs_dir=tmp_path / "jobs", ai_worker_enabled=False, max_open_slides=2, openslide_cache_bytes=0,
        **assistant_tmp_kwargs(tmp_path),
    )


def test_registered_deployed_card_evaluated_access_count_1(tmp_path: Path) -> None:
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)

    lock_count = real_test_lock_access_count()
    assert lock_count >= 1
    settings = _copied_registry_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/models")
        assert response.status_code == 200, response.text
        by_id = {m["model_id"]: m for m in response.json()}

    for model_id in (V4_MODEL_ID, V0_MODEL_ID):
        entry = by_id[model_id]
        assert entry["status"] == "available", entry
        assert entry["held_out_test_status"] == "evaluated", model_id
        # IN-05b: the count follows the lock, so a counted second access is not hidden by a literal; a card that still
        # carries the older count then fails here until the cards are re-applied (T-16-109).
        assert entry["held_out_test_access_count"] == lock_count, model_id
        roc = entry["held_out_roc_auc"]
        assert roc is not None and isinstance(roc["value"], float), model_id
        assert isinstance(roc["ci95"], list) and len(roc["ci95"]) == 2, model_id
        assert all(isinstance(bound, float) for bound in roc["ci95"]), model_id


def test_registered_attention_cards_name_the_randomisation_level(tmp_path: Path) -> None:
    """16-33: the re-applied V4 and V0 cards name the randomisation level and carry the attention_uv rho (gap truth 8).

    ``GET /api/models/{id}/card`` serves ``randomisation_stage`` ``instance_encoder``, ``randomisation_level``
    ``encoder_and_head`` and ``attention_uv_level`` ``attention_head`` with an ``attention_uv_median_rho`` that holds a
    float value and a two-float 95 % interval. The registered directories are copied first; the lock is only read.
    """
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)

    settings = _copied_registry_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        for model_id in (V4_MODEL_ID, V0_MODEL_ID):
            response = client.get(f"/api/models/{model_id}/card")
            assert response.status_code == 200, (model_id, response.text)
            body = response.json()
            checks = body["metrics"]["held_out_test"]["attention_checks"]
            assert checks["randomisation_stage"] == "instance_encoder", model_id
            assert checks["randomisation_level"] == "encoder_and_head", model_id
            assert checks["attention_uv_level"] == "attention_head", model_id
            rho = checks["attention_uv_median_rho"]
            assert isinstance(rho["value"], float), model_id
            assert isinstance(rho["ci95"], list) and len(rho["ci95"]) == 2, model_id
            assert all(isinstance(bound, float) for bound in rho["ci95"]), model_id
            assert scan_public_payload(body, forbid_internal_ids=True) == [], model_id
