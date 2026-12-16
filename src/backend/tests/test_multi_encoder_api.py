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


# --------------------------------------------------------------------------- catalogue and licences (D-31)
LICENCE_FIELDS = (
    "library", "license_id", "license_url", "license_requires_acceptance", "license_accepted", "weights_size_bytes",
)


def test_encoders_catalogue_lists_dual_specs_after_default(client):
    encoders = client.get("/api/encoders").json()
    assert [e["encoder_id"] for e in encoders] == [
        "resnet50_trunc_imagenet", "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet", "phikon_v2",
    ]
    for entry in encoders:
        assert set(LICENCE_FIELDS) <= set(entry), entry
    resnet, convnext, swin, phikon = encoders
    # Phase 19: the Phikon-v2 spec is catalogued after the v1 specs, non-commercial, acceptance required
    assert phikon["license_id"] == "owkin-phikon-v2-nc" and phikon["license_requires_acceptance"] is True
    assert resnet["library"] == "torchvision" and resnet["license_requires_acceptance"] is False
    assert convnext["library"] == "timm" and convnext["license_id"] == "cc-by-nc-4.0"
    assert convnext["license_requires_acceptance"] is True
    assert convnext["license_url"] and convnext["weights_size_bytes"] == 114561694
    assert convnext["license_accepted"] is None and convnext["available"] is False  # nothing installed here
    assert swin["license_id"] == "mit" and swin["license_requires_acceptance"] is False


# --------------------------------------------------------------------------- request validation (D-29)
@pytest.mark.parametrize("encoders", [
    {"encoder_ids": ["synth_a", "synth_a"]},
    {"encoder_ids": ["synth_a", "synth_b", "synth_c", "synth_d", "synth_e"]},
    {"encoder_ids": []},
    {"encoder_ids": ["Synth_A"]},
    {"encoder_ids": ["synth/a"]},
    {"encoder_ids": ["synth-a"]},
    {"encoder_ids": ["_synth"]},
    {"encoder_ids": ["a" * 65]},
    {"encoder_ids": ["synth_a"], "encoder_id": "synth_a"},
    {"encoder_ids": ["synth_a"], "encoder_id": "resnet50_trunc_imagenet"},
])
def test_encoder_ids_validation(client, slide_id, encoders):
    body = {"extraction_id": "ext_" + "0" * 16, **encoders}
    assert client.post(f"/api/slides/{slide_id}/features/extract", json=body).status_code == 422


def test_first_failing_encoder_id_is_named(client, slide_id, extraction_id, synth_encoders, monkeypatch, settings):
    a, b, *_ = synth_encoders
    install_synthetic_encoder(monkeypatch, settings.resolved_encoder_weights_dir, "synth_missing", install_file=False)

    unknown = extract(client, slide_id, extraction_id, encoder_ids=[a, "nope_encoder", "synth_missing"])
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "unknown_encoder"
    assert "nope_encoder" in unknown.json()["error"]["detail"]

    unavailable = extract(client, slide_id, extraction_id, encoder_ids=[a, "synth_missing", b])
    assert unavailable.status_code == 409 and unavailable.json()["error"]["code"] == "encoder_unavailable"
    assert "synth_missing" in unavailable.json()["error"]["detail"]
    assert client.app.state.job_service.list_jobs(slide_id) == []  # nothing submitted on a failed validation


def test_nc_encoder_without_acceptance_is_409_encoder_unavailable(
    client, slide_id, extraction_id, monkeypatch, settings, tmp_path
):
    from wsi_ai.features.encoder_specs import build_license_record, encoder_weights_path, file_sha256, license_record_path

    weights_dir = settings.resolved_encoder_weights_dir
    spec = install_synthetic_encoder(
        monkeypatch, weights_dir, "synth_nc", license_id="cc-by-nc-4.0",
        license_requires_acceptance=True, license_url="https://example.invalid/licence",
    )

    for body in ({"encoder_ids": ["synth_nc"]}, {"encoder_id": "synth_nc"}):
        resp = extract(client, slide_id, extraction_id, **body)
        assert resp.status_code == 409, resp.text
        error = resp.json()["error"]
        assert error["code"] == "encoder_unavailable"
        assert "synth_nc" in error["detail"] and "cc-by-nc-4.0" in error["detail"]
        assert str(tmp_path) not in error["detail"]  # no filesystem path reaches the client
    assert client.app.state.job_service.list_jobs(slide_id) == []

    entry = next(e for e in client.get("/api/encoders").json() if e["encoder_id"] == "synth_nc")
    assert entry["available"] is False and entry["license_accepted"] is False
    assert entry["license_requires_acceptance"] is True and entry["license_id"] == "cc-by-nc-4.0"

    # positive control: a sha-bound acceptance record makes the same request submit a job
    record = build_license_record(
        spec, file_sha256(encoder_weights_path(spec, weights_dir)), accepted_via="accept", accepted_at="2026-01-01T00:00:00Z"
    )
    import json

    license_record_path(spec, weights_dir).write_text(json.dumps(record))
    assert extract(client, slide_id, extraction_id, encoder_ids=["synth_nc"]).status_code == 202


# --------------------------------------------------------------------------- models and the predict guard (D-31, D-33)
def write_model(models_dir: Path, model_id: str, parts: list[dict], *, format_version: str = "1.1") -> None:
    """Randomly initialised ABMIL whose contract lists ``parts`` (a SYNTHETIC fixture, never a result)."""
    import torch
    from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
    from wsi_ai.models.abmil import ABMIL, ABMILConfig
    from wsi_ai.models.checkpoint import CheckpointContract, save_checkpoint, software_versions

    dim = sum(p["embedding_dim"] for p in parts)
    cfg = ABMILConfig(in_dim=dim, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.25)
    identity_keys = ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")
    extra = {"encoders": parts} if format_version == "1.1" else {}
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.0-synthetic", architecture="abmil", model_config=cfg.to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
              "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=dim, encoder={k: parts[0][k] for k in identity_keys},
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture"}, software=software_versions(),
        provenance="synthetic_test_fixture", format_version=format_version, **extra,
    )
    torch.manual_seed(0)
    save_checkpoint(models_dir / model_id, contract, ABMIL(cfg))


def model_part(role: str, dim: int, suffix: str) -> dict:
    return {
        "role": role, "encoder_id": f"synth_{suffix}", "encoder_version": "1.0.0",
        "encoder_weights_sha256": f"synthetic-weights-{suffix}", "preprocessing_fingerprint": f"fp-{suffix}",
        "embedding_dim": dim, "license": None,
    }


@pytest.fixture
def synthetic_models_client(settings, wsi_path):
    """A client whose registry also lists SYNTHETIC checkpoints (allow_synthetic_models), worker disabled."""
    from app.main import create_app
    from fastapi.testclient import TestClient

    with TestClient(create_app(settings.model_copy(update={"allow_synthetic_models": True}))) as c:
        yield c


def test_models_expose_encoder_ids(synthetic_models_client, settings):
    write_model(settings.resolved_models_dir, "two_part", [model_part("part0", 16, "a"), model_part("part1", 8, "b")])
    write_model(settings.resolved_models_dir, "one_part", [model_part("primary", 16, "a")], format_version="1.0")
    by_id = {m["model_id"]: m for m in synthetic_models_client.get("/api/models").json()}
    assert by_id["two_part"]["encoder_ids"] == ["synth_a", "synth_b"]
    assert by_id["two_part"]["encoder_id"] == "synth_a"
    assert by_id["one_part"]["encoder_ids"] == ["synth_a"]  # a 1.0 contract falls back to [encoder_id]


def write_dual_model(models_dir: Path, model_id: str, parts: list[dict], *, fusion: str = "concat_channel_attention",
                     created_at: str | None = None) -> None:
    """Randomly initialised dual-path ABMIL over ``parts`` (a SYNTHETIC fixture, never a result)."""
    import torch
    from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
    from wsi_ai.models.checkpoint import CheckpointContract, save_checkpoint, software_versions
    from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig

    dims = tuple(p["embedding_dim"] for p in parts)
    cfg = DualPathABMILConfig(
        in_dim=sum(dims), num_classes=2, hidden_dim=16, attention_dim=8, branch_roles=("cnn", "transformer")[: len(dims)],
        branch_dims=dims, align_dim=8, fusion=fusion,
    )
    identity_keys = ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.0-synthetic", architecture="dual_path_abmil",
        model_config=cfg.to_dict(), embedding_dim=sum(dims), format_version="1.1", encoders=parts,
        task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
              "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        encoder={k: parts[0][k] for k in identity_keys},
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture"}, software=software_versions(),
        provenance="synthetic_test_fixture", created_at=created_at,
    )
    torch.manual_seed(0)
    save_checkpoint(models_dir / model_id, contract, DualPathABMIL(cfg))


def installed_parts(client, encoder_ids: tuple[str, ...] = ("synth_a", "synth_b")) -> list[dict]:
    """Contract parts whose weights checksum and preprocessing match the installed synthetic encoders."""
    service = client.app.state.analysis_service
    parts = []
    for role, encoder_id in zip(("cnn", "transformer"), encoder_ids, strict=False):
        spec, weights_sha = service._encoder(encoder_id)
        parts.append({
            "role": role, "encoder_id": encoder_id, "encoder_version": spec.encoder_version,
            "encoder_weights_sha256": weights_sha, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
            "embedding_dim": spec.embedding_dim, "license": None,
        })
    return parts


def _saved_extraction(c) -> tuple[str, str]:
    sid = c.get("/api/slides").json()[0]["slide_id"]
    ext = c.post(
        f"/api/slides/{sid}/patches/extract",
        json={"extraction": {"resolution_mode": "native_level", "native_level": 0}, "roi": ROI_16},
    ).json()["extraction_id"]
    return sid, ext


def _predict(c, sid, ext, model_id):
    return c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": model_id})


def test_predict_multi_encoder_model_submits_one_job(synthetic_models_client, synth_encoders, settings):
    """Tracer (09-08): a dual-path model is predicted through the API as ONE job keyed by the composite id."""
    from wsi_ai.inference.results import bag_feature_key, compute_inference_id

    c = synthetic_models_client
    sid, ext = _saved_extraction(c)
    a, b, *_ = synth_encoders
    ids = [write_cache(c, sid, ext, a), write_cache(c, sid, ext, b)]
    write_dual_model(settings.resolved_models_dir, "two_part", installed_parts(c))
    contract = c.app.state.analysis_service.model_registry.load_contract("two_part")

    resp = _predict(c, sid, ext, "two_part")
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["feature_ids"] == ids and body["feature_id"] == ids[0]
    assert body["inference_id"] == compute_inference_id(bag_feature_key(ids), "two_part", contract.weights_sha256 or "")
    jobs = c.app.state.job_service.list_jobs(sid)
    assert len(jobs) == 1 and jobs[0].job_id == body["job"]["job_id"]
    spec = job_spec(c, jobs[0].job_id)
    assert spec["feature_ids"] == ids and spec["feature_id"] == ids[0]  # contract order, part-0 mirror
    assert dedup_key(c, jobs[0].job_id) == body["inference_id"]
    assert "slide_path" not in str(body) and str(settings.resolved_models_dir) not in str(body)

    # the same request again maps onto the same job (dedup by inference id), still one job
    assert _predict(c, sid, ext, "two_part").json()["job"]["job_id"] == jobs[0].job_id
    assert len(c.app.state.job_service.list_jobs(sid)) == 1

    # the status endpoint reports the same ordered list while the job is pending
    got = c.get(f"/api/inference/{body['inference_id']}").json()
    assert got["status"] == "queued" and got["feature_ids"] == ids and got["feature_id"] == ids[0]


def test_predict_single_encoder_model_id_unchanged(synthetic_models_client, synth_encoders, settings):
    """A one-part model computes the pre-09-08 id (the part id itself) and a spec with ``feature_ids == [feature_id]``."""
    from wsi_ai.inference.results import compute_inference_id

    c = synthetic_models_client
    sid, ext = _saved_extraction(c)
    (part,) = installed_parts(c, ("synth_a",))
    write_model(settings.resolved_models_dir, "one_part", [part], format_version="1.0")
    contract = c.app.state.analysis_service.model_registry.load_contract("one_part")
    service = c.app.state.analysis_service
    _, _, manifest = service._ready_manifest(sid, ext)
    spec_a, sha_a = service._encoder("synth_a")
    feature_id = service._identity(manifest, spec_a, sha_a).feature_id()

    resp = _predict(c, sid, ext, "one_part")
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["inference_id"] == compute_inference_id(feature_id, "one_part", contract.weights_sha256 or "")
    assert body["feature_id"] == feature_id and body["feature_ids"] == [feature_id]
    spec = job_spec(c, body["job"]["job_id"])
    assert spec["feature_id"] == feature_id and spec["feature_ids"] == [feature_id]


def test_predict_dual_path_reuses_completed_result(synthetic_models_client, synth_encoders, settings):
    """A stored result under the composite id is returned as-is: 200, no new job, same ordered feature ids."""
    from tests.test_analysis_api import seed_result
    from wsi_ai.inference.results import bag_feature_key, compute_inference_id

    c = synthetic_models_client
    sid, ext = _saved_extraction(c)
    a, b, *_ = synth_encoders
    ids = [write_cache(c, sid, ext, a), write_cache(c, sid, ext, b)]
    write_dual_model(settings.resolved_models_dir, "two_part", installed_parts(c))
    contract = c.app.state.analysis_service.model_registry.load_contract("two_part")
    inference_id = compute_inference_id(bag_feature_key(ids), "two_part", contract.weights_sha256 or "")
    seed_result(
        settings, sid, inference_id, model_id="two_part", model_architecture="dual_path_abmil",
        feature_cache_id=ids[0], feature_cache_ids=ids, encoder_ids=[a, b], feature_cache_hits=[True, True],
    )

    resp = _predict(c, sid, ext, "two_part")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed" and body["job"] is None
    assert body["inference_id"] == inference_id and body["result"]["inference_id"] == inference_id
    assert body["feature_ids"] == ids and body["feature_id"] == ids[0]
    assert c.app.state.job_service.list_jobs(sid) == []


def test_predict_dual_path_missing_branch_weights_is_encoder_unavailable(
    synthetic_models_client, synth_encoders, settings
):
    c = synthetic_models_client
    sid, ext = _saved_extraction(c)
    write_dual_model(settings.resolved_models_dir, "two_part", installed_parts(c))
    (settings.resolved_encoder_weights_dir / "synth_b" / "synth_b.bin").unlink()  # the second branch's weights go missing

    resp = _predict(c, sid, ext, "two_part")
    assert resp.status_code == 409, resp.text
    error = resp.json()["error"]
    assert error["code"] == "encoder_unavailable"
    assert "synth_b" in error["detail"] and "part 1 (transformer)" in error["detail"]
    assert str(settings.resolved_encoder_weights_dir) not in error["detail"]  # no path reaches the client
    assert c.app.state.job_service.list_jobs(sid) == []


def test_predict_dual_path_checksum_mismatch_names_the_part(synthetic_models_client, synth_encoders, settings):
    c = synthetic_models_client
    sid, ext = _saved_extraction(c)
    parts = installed_parts(c)
    parts[1]["encoder_weights_sha256"] = "0" * 64
    write_dual_model(settings.resolved_models_dir, "two_part", parts)
    resp = _predict(c, sid, ext, "two_part")
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["code"] == "incompatible_model"
    assert resp.json()["error"]["detail"].startswith("part 1 (transformer): ")
    assert c.app.state.job_service.list_jobs(sid) == []
