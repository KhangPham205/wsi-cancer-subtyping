"""Coords through the inference path + attention.h5 1.2 acceptance (Phase 19, 19-03).

Synthetic only: tiny ABMIL/dual-path checkpoints, synthetic feature caches and
synthetic slides. Verifies that predictor, batch_predict and pipeline forward
grid coords on full bags in manifest order, that v1 models never read a stride
(``requires_coords`` False), and that a model that requires coords fails loudly
when they cannot be computed. Also pins schema 1.1/1.2 acceptance in frozen
``inference/results.py`` (D9): a good 1.2 file and the three tampered variants
of notebook 19-03 (rows, column sum, wrong column).
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import torch

from wsi_ai.inference import batch_predict as batch_module
from wsi_ai.inference import pipeline as pipeline_module
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    load_checkpoint,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.coords import (
    CoordinateGridError,
    MissingCoordinatesError,
    coords_for_cache,
    grid_coords,
)
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig

CFG = ABMILConfig(in_dim=16, num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0)
DUAL_CFG = DualPathABMILConfig(
    in_dim=16, num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0,
    branch_roles=("cnn", "transformer"), branch_dims=(8, 8), align_dim=4,
    fusion="concat_channel_attention", ca_reduction=2,
)
PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
ENCODER = {
    "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123",
}
TASK = {
    "task_id": "synthetic_task", "task_name": "Synthetic",
    "label_mapping": {"neg": 0, "pos": 1}, "num_classes": 2, "prediction_unit": "slide",
}


def _contract(model_id="synthetic_abmil_coords_inf", architecture="abmil", model_config=None, embedding_dim=16):
    return CheckpointContract(
        model_id=model_id, model_version="0.0.1", architecture=architecture,
        model_config=model_config or CFG.to_dict(), task=dict(TASK), embedding_dim=embedding_dim,
        encoder=dict(ENCODER), patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic fixture"}, software=software_versions(),
        provenance=PROVENANCE_SYNTHETIC, format_version="1.1",
    )


def _predictor(tmp_path, cfg=CFG, model_id="synthetic_abmil_coords_inf"):
    torch.manual_seed(0)
    contract = _contract(model_id=model_id)
    save_checkpoint(tmp_path / model_id, contract, ABMIL(cfg))
    from wsi_ai.models.model_registry import ModelRegistry

    reg = ModelRegistry(tmp_path, allow_synthetic=True)
    return MILPredictor.from_registry(reg, model_id, "cpu", instance_chunk_size=64)


def _grid(n, cols=6, stride=256):
    idx = np.arange(n, dtype=np.int64)
    return grid_coords(idx % cols * stride, idx // cols * stride, stride, stride)


def test_predictor_forwards_coords_to_model(tmp_path):
    pred = _predictor(tmp_path)
    seen: dict = {}
    real = pred.model.forward

    def spy(bag, instance_chunk_size=None, **kw):
        seen.update(kw)
        return real(bag, instance_chunk_size=instance_chunk_size, **kw)

    pred.model.forward = spy  # type: ignore[method-assign]
    emb = np.random.default_rng(0).normal(size=(24, 16)).astype(np.float32)
    coords = _grid(24)
    pred.predict(emb, coords=coords)
    assert "coords" in seen and seen["coords"] is not None
    assert tuple(seen["coords"].shape) == (24, 2)
    # None stays None
    pred.predict(emb, coords=None)
    assert seen["coords"] is None


def test_predictor_byte_identical_with_coords(tmp_path):
    for cfg, model_id in ((CFG, "syn_abmil_ci"),):
        pred = _predictor(tmp_path, cfg=cfg, model_id=model_id)
        emb = np.random.default_rng(1).normal(size=(24, 16)).astype(np.float32)
        coords = _grid(24)
        a = pred.predict(emb, coords=None)
        b = pred.predict(emb, coords=coords)
        assert np.array_equal(a.probabilities, b.probabilities)
        assert np.array_equal(a.attention, b.attention)
        assert a.class_contribution is not None and b.class_contribution is not None
        assert np.array_equal(a.class_contribution, b.class_contribution)


def test_predictor_dual_path_byte_identical_with_coords(tmp_path):
    torch.manual_seed(0)
    encoders = [
        {
            "role": "cnn", "encoder_id": "enc_cnn", "encoder_version": "0.0.1",
            "encoder_weights_sha256": "synthetic-weights-cnn", "preprocessing_fingerprint": "fp-cnn",
            "embedding_dim": 8, "license": None,
        },
        {
            "role": "transformer", "encoder_id": "enc_tr", "encoder_version": "0.0.1",
            "encoder_weights_sha256": "synthetic-weights-tr", "preprocessing_fingerprint": "fp-tr",
            "embedding_dim": 8, "license": None,
        },
    ]
    legacy = {k: encoders[0][k] for k in (
        "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")}
    contract = CheckpointContract(
        model_id="syn_dual_ci", model_version="0.0.1", architecture="dual_path_abmil",
        model_config=DUAL_CFG.to_dict(), task=dict(TASK), embedding_dim=16,
        encoder=dict(legacy), patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic"}, software=software_versions(),
        provenance=PROVENANCE_SYNTHETIC, format_version="1.1", encoders=encoders,
    )
    save_checkpoint(tmp_path / "syn_dual_ci", contract, DualPathABMIL(DUAL_CFG))
    from wsi_ai.models.model_registry import ModelRegistry

    reg = ModelRegistry(tmp_path, allow_synthetic=True)
    pred = MILPredictor.from_registry(reg, "syn_dual_ci", "cpu", instance_chunk_size=64)
    emb = np.random.default_rng(2).normal(size=(20, 16)).astype(np.float32)
    coords = _grid(20)
    a = pred.predict(emb, coords=None)
    b = pred.predict(emb, coords=coords)
    assert np.array_equal(a.probabilities, b.probabilities)
    assert np.array_equal(a.attention, b.attention)


def test_predictor_requires_coords_raises_without_coords(tmp_path):
    pred = _predictor(tmp_path, model_id="syn_req_ci")
    pred.model.requires_coords = True  # type: ignore[attr-defined]
    emb = np.zeros((4, 16), np.float32)
    with pytest.raises(MissingCoordinatesError):
        pred.predict(emb, coords=None)
    # and with coords it passes (ABMIL ignores them)
    pred.predict(emb, coords=_grid(4))


def test_predictor_rejects_row_mismatch(tmp_path):
    pred = _predictor(tmp_path, model_id="syn_mismatch_ci")
    emb = np.zeros((4, 16), np.float32)
    with pytest.raises(ValueError, match="rows"):
        pred.predict(emb, coords=_grid(5))


def test_attention_probes_positional_calls_still_work():
    from wsi_ai.inference.attention_probes import attention_for_bag

    torch.manual_seed(0)
    model = ABMIL(CFG).eval()
    bag = torch.randn(10, 16)
    att = attention_for_bag(model, bag, 4)
    assert att.shape == (10,) and abs(float(att.sum()) - 1.0) < 1e-5


# --------------------------------------------------------------------------- #
# batch_predict: conditional coords (19-08 principle)
# --------------------------------------------------------------------------- #

def _batch_world(tmp_path):
    from test_multipart_bags import EXT_A, make_dataset, write_cache

    dataset, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20)
    return dataset, processed, sid


def _batch_checkpoint(tmp_path, dims=(8,)):
    from test_multipart_bags import _contract, _encoder_entry

    ids = ("enc_a",) if len(dims) == 1 else ("enc_a", "enc_b")
    roles = ("cnn",) if len(dims) == 1 else ("cnn", "transformer")
    entries = [_encoder_entry(r, e, d) for r, e, d in zip(roles, ids, dims)]
    contract = _contract(entries)
    torch.manual_seed(0)
    model = ABMIL(ABMILConfig(in_dim=dims[0], num_classes=2)) if len(dims) == 1 else None
    if model is None:
        raise ValueError("only single-part helper")
    save_checkpoint(tmp_path / "ckpt", contract, model)
    return tmp_path / "ckpt"


def test_batch_coords_for_bag_exact_and_row_aligned(tmp_path):
    from test_multipart_bags import EXT_A, _write_top_stride, make_dataset, write_cache

    from wsi_ai.training.bag_dataset import resolve_bags
    from test_multipart_bags import selector

    dataset, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20)
    _write_top_stride(processed, sid, EXT_A, 256, 256)
    (bag,), missing, _ = resolve_bags(processed, dataset, [sid], selector("enc_a"))
    assert not missing
    coords = batch_module._coords_for_bag(bag)
    assert coords.shape == (20, 2) and coords.dtype == np.int64
    assert coords.tolist() == [[0, i] for i in range(20)]


def test_batch_v1_never_reads_stride(tmp_path, monkeypatch):
    from test_multipart_bags import EXT_A, make_dataset

    dataset, processed, sid = _batch_world(tmp_path)
    ckpt = _batch_checkpoint(tmp_path)
    # No sibling patch_manifest.json stride file exists here, and coords_for_cache must not be called.
    monkeypatch.setattr(
        batch_module, "coords_for_cache", lambda entry: (_ for _ in ()).throw(AssertionError("v1 must not read stride"))
    )
    (member,) = batch_module.predict_member(
        ckpt, [sid], processed_dir=processed, dataset=dataset, extractions={sid: EXT_A},
        device="cpu", allow_synthetic=True,
    )
    assert member.patch_count == 20 and member.attention is not None


def test_batch_requires_coords_uses_cells_and_fails_loudly(tmp_path, monkeypatch):
    from test_multipart_bags import EXT_A, _write_top_stride, make_dataset, write_cache

    from wsi_ai.training.bag_dataset import resolve_bags
    from test_multipart_bags import selector

    dataset, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20)
    _write_top_stride(processed, sid, EXT_A, 256, 256)
    (bag,), _, _ = resolve_bags(processed, dataset, [sid], selector("enc_a"))

    real_load = batch_module.load_checkpoint

    def patched_load(*a, **k):
        contract, model = real_load(*a, **k)
        model.requires_coords = True  # type: ignore[attr-defined]
        return contract, model

    monkeypatch.setattr(batch_module, "load_checkpoint", patched_load)
    ckpt = _batch_checkpoint(tmp_path)
    (member,) = batch_module.predict_member(
        ckpt, [sid], processed_dir=processed, dataset=dataset, extractions={sid: EXT_A},
        device="cpu", allow_synthetic=True,
    )
    assert member.patch_count == 20
    # Row alignment: coords rows equal the bag rows.
    assert batch_module._coords_for_bag(bag).shape[0] == member.patch_count

    # Without the stride file the same requires-coords model fails loudly.
    import shutil

    shutil.rmtree(processed / sid / EXT_A)
    with pytest.raises(CoordinateGridError):
        batch_module.predict_member(
            ckpt, [sid], processed_dir=processed, dataset=dataset, extractions={sid: EXT_A},
            device="cpu", allow_synthetic=True,
        )


# --------------------------------------------------------------------------- #
# pipeline: conditional coords
# --------------------------------------------------------------------------- #

def test_pipeline_v1_never_reads_stride(monkeypatch, tmp_path, manifest, slide_path, processed_dir):
    from test_inference import DualEnv

    env = DualEnv(monkeypatch, tmp_path, manifest, slide_path, processed_dir)
    env.save_single()
    monkeypatch.setattr(
        pipeline_module, "coords_for_cache",
        lambda entry: (_ for _ in ()).throw(AssertionError("v1 must not read stride")),
    )
    result = env.run(model_id="synthetic_v0")
    assert result["status"] == "completed" and result["patch_count"] == manifest.patch_count


def test_pipeline_requires_coords_row_aligned(monkeypatch, tmp_path, manifest, slide_path, processed_dir):
    from test_inference import DualEnv

    from wsi_ai.models.abmil import ABMIL as ABMILClass

    env = DualEnv(monkeypatch, tmp_path, manifest, slide_path, processed_dir)
    env.save_single()
    monkeypatch.setattr(ABMILClass, "requires_coords", True, raising=False)
    try:
        result = env.run(model_id="synthetic_v0")
    finally:
        monkeypatch.undo()
    assert result["status"] == "completed"
    # The stored attention rows equal the manifest rows (full bag, manifest order).
    import h5py

    from wsi_ai.inference.results import INFERENCE_ATTENTION, inference_dir

    with h5py.File(inference_dir(processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
        assert f["attention"].shape == (manifest.patch_count,)
        assert np.array_equal(f["x_level0"][()], manifest.x_level0)
        assert np.array_equal(f["y_level0"][()], manifest.y_level0)


# --------------------------------------------------------------------------- #
# results.py 1.2 acceptance (D9, notebook 19-03): good + three tampers
# --------------------------------------------------------------------------- #

def _write_12_pair(tmp_path, tamper=None):
    """Hand-built 1.1 pair plus its 1.2 copy (good or tampered like the notebook)."""
    import h5py

    from test_inference_results_v11 import CLASS_NAMES, write_artifacts
    from wsi_ai.inference.results import (
        INFERENCE_ATTENTION,
        INFERENCE_RESULT,
        inference_dir,
        verify_inference_artifacts,
    )

    slide_id, inference_id = "slide_0123456789abcdef", "inf_0123456789abcdef"
    import shutil

    src = inference_dir(tmp_path, slide_id, inference_id)
    if src.exists():
        shutil.rmtree(src)
    write_artifacts(tmp_path, slide_id=slide_id, inference_id=inference_id)
    src = inference_dir(tmp_path, slide_id, inference_id)
    good_id = "inf_" + format(abs(hash("good12")) % 16**16, "016x")
    dst = inference_dir(tmp_path, slide_id, good_id)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    path = dst / INFERENCE_ATTENTION
    with h5py.File(path, "r+") as f:
        n = f["attention"].shape[0]
        logits = f["logits"][()]
        pred = int(np.argmax(logits))
        rng = np.random.default_rng(0)
        other = rng.random(n)
        other /= other.sum()
        ca = np.zeros((n, len(logits)), np.float32)
        ca[:, pred] = f["attention"][()]
        ca[:, 1 - pred] = other
        if tamper == "rows":
            ca = ca[:-1]
        if tamper == "column":
            ca[:, 1 - pred] *= 1.3
        if tamper == "pred":
            ca = ca[:, ::-1].copy()
        f.create_dataset("class_attention", data=ca)
        f.attrs.update({
            "schema_version": "1.2", "requires_coords": True, "coord_unit": "grid",
            "ordering": "hilbert", "supports_exact_contribution": True,
        })
    result_path = dst / INFERENCE_RESULT
    result = json.loads(result_path.read_text())
    result["inference_id"] = good_id
    result_path.write_text(json.dumps(result))
    report = verify_inference_artifacts(tmp_path, slide_id, good_id)
    return report


def test_results_11_unchanged_and_12_good(tmp_path):
    from test_inference_results_v11 import INFERENCE_ID, SLIDE_ID, write_artifacts

    from wsi_ai.inference.results import verify_inference_artifacts

    write_artifacts(tmp_path)
    rep11 = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert rep11["ok"] is True and rep11["schema_version"] == "1.1" and rep11["problems"] == []
    rep12 = _write_12_pair(tmp_path)
    assert rep12["ok"] is True and rep12["problems"] == [] and rep12["schema_version"] == "1.2"


def test_results_12_rows_tamper_fails(tmp_path):
    rep = _write_12_pair(tmp_path, tamper="rows")
    assert rep["ok"] is False and any("class_attention has shape" in p for p in rep["problems"])


def test_results_12_column_sum_tamper_fails(tmp_path):
    rep = _write_12_pair(tmp_path, tamper="column")
    assert rep["ok"] is False and any("columns sum to 1" in p for p in rep["problems"])


def test_results_12_wrong_column_tamper_fails(tmp_path):
    rep = _write_12_pair(tmp_path, tamper="pred")
    assert rep["ok"] is False and any("predicted-class column" in p for p in rep["problems"])


def test_results_class_attention_requires_12(tmp_path):
    import h5py

    from test_inference_results_v11 import INFERENCE_ID, SLIDE_ID, write_artifacts
    from wsi_ai.inference.results import INFERENCE_ATTENTION, inference_dir, verify_inference_artifacts

    write_artifacts(tmp_path)
    path = inference_dir(tmp_path, SLIDE_ID, INFERENCE_ID) / INFERENCE_ATTENTION
    with h5py.File(path, "r+") as f:
        n = f["attention"].shape[0]
        f.create_dataset("class_attention", data=np.zeros((n, 2), np.float32))
    rep = verify_inference_artifacts(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert rep["ok"] is False and any("schema_version is not 1.2" in p for p in rep["problems"])
