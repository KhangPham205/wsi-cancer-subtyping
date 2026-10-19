"""Freshness check, new error classes and render caches (Phase 10, plan 10-14, D-08..D-10, D-17).

Every test builds ``Settings`` with every data directory (data, processed, models, encoders, jobs) in ``tmp_path``
through the shared ``settings`` fixture, so none touches the real ``data/`` tree (D-58, R-40).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from wsi_ai.inference.results import INFERENCE_RESULT, inference_dir
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference

from app.core.config import Settings
from app.errors import InferenceNotFoundError, ModelUnavailableError, SlideNotFoundError, StaleInferenceError
from app.main import create_app
from app.services.analysis_service import AnalysisService, FreshInference


def _seed(settings: Settings, wsi_path: Path) -> SyntheticInferenceFixture:
    return write_synthetic_inference(
        slide_path=wsi_path,
        data_dir=settings.resolved_data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )


def _service(app) -> AnalysisService:
    return app.state.analysis_service


@pytest.fixture
def synthetic_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"allow_synthetic_models": True})


# --------------------------------------------------------------------------- tracer
def test_require_fresh_inference_returns_paths(synthetic_settings: Settings, wsi_path: Path) -> None:
    fixture = _seed(synthetic_settings, wsi_path)
    with TestClient(create_app(synthetic_settings)) as client:
        fresh = _service(client.app).require_fresh_inference(fixture.inference_id)
    assert isinstance(fresh, FreshInference)
    assert fresh.slide_id == fixture.slide_id
    assert fresh.record.slide_id == fixture.slide_id
    assert fresh.result["inference_id"] == fixture.inference_id
    assert fresh.manifest_dir == synthetic_settings.resolved_processed_dir / fixture.slide_id / fixture.extraction_id
    assert fresh.inference_dir == inference_dir(
        synthetic_settings.resolved_processed_dir, fixture.slide_id, fixture.inference_id
    )


def test_require_fresh_stale_after_utime_409(synthetic_settings: Settings, wsi_path: Path) -> None:
    fixture = _seed(synthetic_settings, wsi_path)
    with TestClient(create_app(synthetic_settings)) as client:
        service = _service(client.app)
        service.require_fresh_inference(fixture.inference_id)
        os.utime(wsi_path, ns=(1, 1))
        with pytest.raises(StaleInferenceError) as info:
            service.require_fresh_inference(fixture.inference_id)
    assert info.value.status_code == 409
    assert info.value.code == "stale_inference"
    assert str(wsi_path) not in info.value.detail
