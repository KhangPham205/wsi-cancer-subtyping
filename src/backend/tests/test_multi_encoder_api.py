"""Phase 8 multi-encoder API (ENC-03, D-29..D-34).

Everything runs against synthetic encoder specs registered with
``monkeypatch.setitem(ENCODER_SPECS, ...)`` and dummy weight files under the
isolating ``settings`` fixture; the worker is disabled, so jobs stay queued and
no torch/timm is involved. Synthetic fixtures only: nothing here is a result.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.features.feature_store import FeatureCacheWriter, feature_job_key

SYNTH_IDS = ("synth_a", "synth_b", "synth_c", "synth_d")
ROI_16 = {"x": 0, "y": 0, "width": 1024, "height": 1024}


def _synthetic_spec(encoder_id: str, **overrides):
    base = ENCODER_SPECS["resnet50_trunc_imagenet"]
    fields = dict(
        encoder_id=encoder_id, weights_filename=f"{encoder_id}.bin", weights_sha256_prefix=None,
        weights_url=None, embedding_dim=8, display_name=f"Synthetic {encoder_id}",
    )
    fields.update(overrides)
    return dataclasses.replace(base, **fields)


def install_synthetic_encoder(monkeypatch, weights_dir: Path, encoder_id: str, *, install_file: bool = True, **overrides):
    """Register a synthetic spec and (optionally) write its dummy weights file."""
    spec = _synthetic_spec(encoder_id, **overrides)
    monkeypatch.setitem(ENCODER_SPECS, encoder_id, spec)
    if install_file:
        target = weights_dir / encoder_id / spec.weights_filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(f"synthetic weights for {encoder_id}".encode())
    return spec


@pytest.fixture
def synth_encoders(monkeypatch, settings):
    for encoder_id in SYNTH_IDS:
        install_synthetic_encoder(monkeypatch, settings.resolved_encoder_weights_dir, encoder_id)
    return SYNTH_IDS


@pytest.fixture
def extraction_id(client, slide_id) -> str:
    resp = client.post(
        f"/api/slides/{slide_id}/patches/extract",
        json={"extraction": {"resolution_mode": "native_level", "native_level": 0}, "roi": ROI_16},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["extraction_id"]


def extract(client, slide_id, extraction_id, **body):
    return client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": extraction_id, **body})


def write_cache(client, slide_id, extraction_id, encoder_id):
    """Publish a synthetic feature cache for ``encoder_id`` (what a finished worker would leave behind)."""
    service = client.app.state.analysis_service
    _, _, manifest = service._ready_manifest(slide_id, extraction_id)
    spec, weights_sha = service._encoder(encoder_id)
    identity = service._identity(manifest, spec, weights_sha)
    n = manifest.patch_count
    with FeatureCacheWriter(service.processed_dir, identity, manifest, spec.embedding_dim, {"encoder_id": encoder_id}) as w:
        w.write_batch(np.arange(n), np.ones((n, spec.embedding_dim), dtype=np.float32))
        w.commit({"note": "synthetic"})
    return identity.feature_id()


def dedup_key(client, job_id) -> str:
    return client.app.state.job_service.store.get(job_id).dedup_key


def job_spec(client, job_id) -> dict:
    return client.app.state.job_service.store.get(job_id).spec


# --------------------------------------------------------------------------- tracer
def test_get_feature_finds_composite_job(client, slide_id, extraction_id, synth_encoders):
    a, b, *_ = synth_encoders
    posted = extract(client, slide_id, extraction_id, encoder_ids=[a, b])
    assert posted.status_code == 202, posted.text
    body = posted.json()
    assert body["encoder_ids"] == [a, b] and len(body["feature_ids"]) == 2
    assert body["feature_id"] == body["feature_ids"][0] and body["encoder_id"] == a
    job_id = body["job"]["job_id"]

    for index, encoder_id in enumerate((a, b)):
        got = client.get(f"/api/slides/{slide_id}/features/{body['feature_ids'][index]}")
        assert got.status_code == 200, got.text
        status = got.json()
        assert status["job"]["job_id"] == job_id
        assert status["encoder_id"] == encoder_id
        assert status["status"] == "queued"
        assert "slide_path" not in str(status)


def test_extract_accepts_encoder_ids_and_legacy_encoder_id(client, slide_id, extraction_id, synth_encoders):
    a = synth_encoders[0]
    legacy = extract(client, slide_id, extraction_id, encoder_id=a)
    modern = extract(client, slide_id, extraction_id, encoder_ids=[a])
    assert legacy.status_code == modern.status_code == 202
    assert legacy.json()["feature_id"] == modern.json()["feature_id"]
    assert legacy.json()["job"]["job_id"] == modern.json()["job"]["job_id"]
    job_id = legacy.json()["job"]["job_id"]
    assert dedup_key(client, job_id) == legacy.json()["feature_id"]  # single id: key unchanged
    spec = job_spec(client, job_id)
    assert spec["encoder_id"] == a and spec["encoder_ids"] == [a]
    assert spec["feature_ids"] == [legacy.json()["feature_id"]]


def test_multi_dedup_uses_sorted_missing_feature_ids(client, slide_id, extraction_id, synth_encoders):
    a, b, c, d = synth_encoders
    first = extract(client, slide_id, extraction_id, encoder_ids=[b, a]).json()
    job_id = first["job"]["job_id"]
    fid = dict(zip(first["encoder_ids"], first["feature_ids"]))
    assert dedup_key(client, job_id) == feature_job_key([fid[a], fid[b]])
    assert dedup_key(client, job_id) == "+".join(sorted([fid[a], fid[b]]))
    spec = job_spec(client, job_id)
    assert spec["encoder_ids"] == [b, a] and spec["feature_ids"] == [fid[b], fid[a]]  # request order
    assert spec["encoder_id"] == b

    # a repeat, in either order, maps to the same job
    assert extract(client, slide_id, extraction_id, encoder_ids=[b, a]).json()["job"]["job_id"] == job_id
    assert extract(client, slide_id, extraction_id, encoder_ids=[a, b]).json()["job"]["job_id"] == job_id

    # a superset whose extra part is already cached maps to the same job, listing only the missing parts
    cached_fid = write_cache(client, slide_id, extraction_id, c)
    superset = extract(client, slide_id, extraction_id, encoder_ids=[a, b, c])
    assert superset.status_code == 202
    assert superset.json()["job"]["job_id"] == job_id
    assert superset.json()["feature_ids"][2] == cached_fid
    assert superset.json()["cache"] is None  # part 0 (a) is still missing
    assert [cache["feature_id"] for cache in superset.json()["caches"]] == [cached_fid]

    # overlapping but different missing sets create a second job
    other = extract(client, slide_id, extraction_id, encoder_ids=[b, d])
    assert other.status_code == 202
    assert other.json()["job"]["job_id"] != job_id
    assert dedup_key(client, other.json()["job"]["job_id"]) != dedup_key(client, job_id)
    assert len(client.app.state.job_service.list_jobs(slide_id)) == 2


def test_all_cached_returns_200_completed(client, slide_id, extraction_id, synth_encoders):
    a, b, *_ = synth_encoders
    fid_a = write_cache(client, slide_id, extraction_id, a)
    fid_b = write_cache(client, slide_id, extraction_id, b)
    resp = extract(client, slide_id, extraction_id, encoder_ids=[a, b])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed" and body["job"] is None
    assert body["feature_ids"] == [fid_a, fid_b] and body["encoder_ids"] == [a, b]
    assert body["feature_id"] == fid_a and body["cache"]["feature_id"] == fid_a
    assert [cache["feature_id"] for cache in body["caches"]] == [fid_a, fid_b]
    assert client.app.state.job_service.list_jobs(slide_id) == []
