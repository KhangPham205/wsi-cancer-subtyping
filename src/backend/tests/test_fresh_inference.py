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


# --------------------------------------------------------------------------- order and id guards
def test_require_fresh_hidden_synthetic_404_before_stale(settings: Settings, wsi_path: Path) -> None:
    """Synthetic results are hidden unless allowed, and the hiding wins over staleness (D-08 step 4 before 6)."""
    assert settings.allow_synthetic_models is False
    fixture = _seed(settings, wsi_path)
    os.utime(wsi_path, ns=(1, 1))  # the slide is also stale: a 409 here would reveal the result exists
    with TestClient(create_app(settings)) as client:
        with pytest.raises(ModelUnavailableError) as info:
            _service(client.app).require_fresh_inference(fixture.inference_id)
    assert info.value.status_code == 404
    assert info.value.code == "model_unavailable"


def test_require_fresh_extraction_id_revalidated(synthetic_settings: Settings, wsi_path: Path) -> None:
    fixture = _seed(synthetic_settings, wsi_path)
    result_path = (
        inference_dir(synthetic_settings.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
        / INFERENCE_RESULT
    )
    result = json.loads(result_path.read_text())
    result["extraction_id"] = "../x"
    result_path.write_text(json.dumps(result))
    with TestClient(create_app(synthetic_settings)) as client:
        with pytest.raises(InferenceNotFoundError) as info:
            _service(client.app).require_fresh_inference(fixture.inference_id)
    assert "../x" not in info.value.detail


def test_require_fresh_unknown_and_invalid_ids(synthetic_settings: Settings, wsi_path: Path) -> None:
    fixture = _seed(synthetic_settings, wsi_path)
    with TestClient(create_app(synthetic_settings)) as client:
        service = _service(client.app)
        for bad in ("inf_zz", "inf_" + "0" * 16, "../etc/passwd", ""):
            with pytest.raises(InferenceNotFoundError):
                service.require_fresh_inference(bad)
        service.require_fresh_inference(fixture.inference_id)  # fills the id -> slide cache
        wsi_path.unlink()
        with pytest.raises(SlideNotFoundError) as info:
            service.require_fresh_inference(fixture.inference_id)
    assert info.value.status_code == 404
    assert str(wsi_path) not in info.value.detail


def test_require_fresh_cached_slide_falls_back_when_result_disappears(
    synthetic_settings: Settings, wsi_path: Path
) -> None:
    fixture = _seed(synthetic_settings, wsi_path)
    with TestClient(create_app(synthetic_settings)) as client:
        service = _service(client.app)
        service.require_fresh_inference(fixture.inference_id)
        (
            inference_dir(synthetic_settings.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
            / INFERENCE_RESULT
        ).unlink()
        with pytest.raises(InferenceNotFoundError):
            service.require_fresh_inference(fixture.inference_id)


# --------------------------------------------------------------------------- errors and settings
def test_new_error_codes() -> None:
    from app import errors

    expected = {
        "StaleInferenceError": ("stale_inference", 409),
        "HeatmapUnavailableError": ("heatmap_unavailable", 409),
        "InvalidHeatmapParamsError": ("invalid_heatmap_params", 422),
        "ModelCardNotFoundError": ("model_card_not_found", 404),
        "InvalidModelCardError": ("model_card_invalid", 409),
    }
    for name, (code, status) in expected.items():
        cls = getattr(errors, name)
        assert issubclass(cls, errors.WsiError)
        assert (cls.code, cls.status_code) == (code, status), name
        assert cls("attention_missing").detail == "attention_missing"


def test_explain_cache_bytes_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WSI_EXPLAIN_CACHE_BYTES", raising=False)
    assert Settings().explain_cache_bytes == 67108864
    monkeypatch.setenv("WSI_EXPLAIN_CACHE_BYTES", "1024")
    assert Settings().explain_cache_bytes == 1024


# --------------------------------------------------------------------------- caches
def test_byte_lru_thread_safe_and_bounded() -> None:
    import random
    import threading

    import numpy as np

    from app.services.render_cache import ByteLRU, ExplainCaches, ObjectLRU

    cache = ByteLRU(10_000)
    failures: list[BaseException] = []

    def hammer(seed: int) -> None:
        rng = random.Random(seed)
        try:
            for _ in range(500):
                key = f"k{rng.randrange(40)}"
                if rng.random() < 0.5:
                    cache.put(key, bytes(rng.randrange(1, 1500)))
                else:
                    cache.get(key)
                assert cache.total_bytes <= 10_000
        except BaseException as exc:  # noqa: BLE001 - surfaced below
            failures.append(exc)

    threads = [threading.Thread(target=hammer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert failures == []
    assert cache.total_bytes <= 10_000
    assert cache.total_bytes == sum(len(cache.get(k) or b"") for k in [f"k{i}" for i in range(40)])

    # a value larger than the budget is never stored
    assert cache.put("huge", bytes(20_000)) is False
    assert cache.get("huge") is None

    # least recently used goes first
    lru = ByteLRU(30)
    lru.put("a", bytes(10))
    lru.put("b", bytes(10))
    assert lru.get("a") is not None
    lru.put("c", bytes(15))
    assert lru.get("b") is None
    assert lru.get("a") is not None and lru.get("c") is not None
    assert len(lru) == 2 and lru.total_bytes == 25

    # replacing a key does not double-count it
    lru.put("a", bytes(5))
    assert lru.total_bytes == 20

    objects = ObjectLRU(2)
    objects.put("x", 1)
    objects.put("y", 2)
    assert objects.get("x") == 1
    objects.put("z", 3)
    assert objects.get("y") is None
    assert objects.get("x") == 1 and objects.get("z") == 3
    assert len(objects) == 2

    # immutable bytes: concurrent readers get identical bodies
    shared = ByteLRU(1000)
    body = b"png-bytes" * 10
    shared.put("render", body)
    seen: list[bytes | None] = []
    readers = [threading.Thread(target=lambda: seen.append(shared.get("render"))) for _ in range(8)]
    for t in readers:
        t.start()
    for t in readers:
        t.join()
    assert seen == [body] * 8

    caches = ExplainCaches.from_settings(Settings(explain_cache_bytes=4000))
    assert caches.rendered.max_bytes == 3000 and caches.thumbnails.max_bytes == 1000
    assert caches.attention.max_entries == 8 and caches.manifests.max_entries == 8
    thumb = np.zeros((10, 10), dtype=np.uint8)
    assert caches.thumbnails.put("t", thumb) is True and caches.thumbnails.total_bytes == thumb.nbytes
    assert caches.thumbnails.put("big", np.zeros((40, 40), dtype=np.uint8)) is False
