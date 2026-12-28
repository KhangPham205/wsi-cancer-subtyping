"""Slide library (Phase 22 step 2): thumbnails and the analysis state of each listed slide."""

from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np
import openslide
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from wsi_ai.inference.synthetic_fixture import write_synthetic_inference
from wsi_ai.workers.job_kinds import JOB_INFERENCE

from app.core.config import Settings
from app.main import create_app
from app.services import thumbnail_service
from tests.conftest import make_corrupt_svs


def _states(client: TestClient) -> dict[str, tuple[str | None, str | None]]:
    return {s["display_name"]: (s["analysis_state"], s["result_model_id"]) for s in client.get("/api/slides").json()}


def _seed(settings: Settings, wsi_path: Path):
    return write_synthetic_inference(
        slide_path=wsi_path,
        data_dir=settings.resolved_data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )


@pytest.fixture
def seeded(settings: Settings, wsi_path: Path):
    settings = settings.model_copy(update={"allow_synthetic_models": True})
    fixture = _seed(settings, wsi_path)
    with TestClient(create_app(settings)) as client:
        yield client, fixture


# ------------------------------------------------------------------ thumbnails
def test_thumbnail_is_a_small_jpeg_of_the_tissue(client, slide_id) -> None:
    resp = client.get(f"/api/slides/{slide_id}/thumbnail.jpg")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/jpeg"
    image = Image.open(io.BytesIO(resp.content))
    assert max(image.size) == thumbnail_service.THUMBNAIL_SIZE
    pixels = np.asarray(image).astype(int)
    assert pixels[5, -5, 0] > 230 and pixels[5, 5, 0] < 25  # the fixture's red gradient runs left to right


def test_thumbnail_never_reads_the_embedded_label_or_macro(client, slide_id, monkeypatch) -> None:
    def forbidden(self):
        raise AssertionError("associated images can show patient identifiers")

    monkeypatch.setattr(openslide.OpenSlide, "associated_images", property(forbidden))
    assert client.get(f"/api/slides/{slide_id}/thumbnail.jpg").status_code == 200


def test_thumbnail_revalidates_and_follows_the_file_version(client, slide_id, wsi_path, monkeypatch) -> None:
    url = f"/api/slides/{slide_id}/thumbnail.jpg"
    reads = []
    real = thumbnail_service.read_thumbnail
    monkeypatch.setattr(thumbnail_service, "read_thumbnail", lambda *a: reads.append(1) or real(*a))
    etag = client.get(url).headers["etag"]
    client.get(url)
    assert client.get(url, headers={"If-None-Match": etag}).status_code == 304
    assert len(reads) == 1
    os.utime(wsi_path, ns=(1, 1))
    changed = client.get(url, headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["etag"] != etag
    assert len(reads) == 2


def test_thumbnail_refuses_a_huge_read(client, slide_id, monkeypatch) -> None:
    monkeypatch.setattr(thumbnail_service, "MAX_SOURCE_PIXELS", 1000)
    resp = client.get(f"/api/slides/{slide_id}/thumbnail.jpg")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "thumbnail_unavailable"


def test_one_broken_slide_does_not_break_the_list(client, data_dir, slide_id) -> None:
    make_corrupt_svs(data_dir / "broken.svs")
    slides = {s["display_name"]: s["slide_id"] for s in client.get("/api/slides").json()}
    assert set(slides) == {"sample", "broken"}
    bad = client.get(f"/api/slides/{slides['broken']}/thumbnail.jpg")
    assert bad.json()["error"]["code"] in {"slide_unsupported", "slide_corrupted"}
    assert str(data_dir) not in bad.text
    assert client.get(f"/api/slides/{slides['sample']}/thumbnail.jpg").status_code == 200


# ------------------------------------------------------------------ analysis states
def test_state_not_analysed(client, wsi_path) -> None:
    assert _states(client) == {"sample": ("not_analysed", None)}


def test_state_ready_names_the_model_but_not_the_class(seeded) -> None:
    client, fixture = seeded
    assert _states(client) == {"sample": ("ready", fixture.model_id)}
    assert not any("class" in key or "prob" in key for key in client.get("/api/slides").json()[0])


def test_state_running_while_a_job_is_active(seeded) -> None:
    client, fixture = seeded
    client.app.state.job_service.store.submit(JOB_INFERENCE, fixture.slide_id, "inf_" + "1" * 16, {})
    assert _states(client) == {"sample": ("running", fixture.model_id)}


def test_a_result_for_an_older_file_is_not_ready(seeded, wsi_path) -> None:
    client, _ = seeded
    os.utime(wsi_path, ns=(1, 1))
    assert _states(client) == {"sample": ("not_analysed", None)}


def test_hidden_synthetic_result_is_not_listed(settings: Settings, wsi_path: Path) -> None:
    _seed(settings, wsi_path)
    with TestClient(create_app(settings)) as client:
        assert _states(client) == {"sample": ("not_analysed", None)}


def test_a_failing_lookup_leaves_the_slide_listed(client, wsi_path, monkeypatch) -> None:
    def boom(*_a):
        raise OSError("unreadable")

    monkeypatch.setattr(client.app.state.analysis_service, "_analysis_state", boom)
    assert _states(client) == {"sample": (None, None)}


def test_metadata_carries_the_training_tag(client, slide_id, monkeypatch) -> None:
    assert client.get(f"/api/slides/{slide_id}").json()["cohort_partition"] is None
    monkeypatch.setattr("app.services.slide_registry._dev_cohort_slide_ids", lambda _dir: frozenset({slide_id}))
    assert client.get(f"/api/slides/{slide_id}").json()["cohort_partition"] == "development"
