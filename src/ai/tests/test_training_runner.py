"""The training seam (``wsi_ai.training.runner``) on SYNTHETIC feature caches.

Passing these tests shows the seam trains, evaluates only the requested sets and writes a valid,
path-free 1.1 contract; it is NOT evidence of classification performance.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheIdentity,
    FeatureCacheWriter,
)
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, read_contract
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.training.bag_dataset import FeatureSelector
from wsi_ai.training.runner import (
    TrainingContext,
    run_training,
)
from wsi_ai.training.trainer import TrainingConfig

PATCH_CFG = {
    "output_width": 256, "output_height": 256, "resolution_mode": "native_level",
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
EXT_A = "ext_" + "a" * 16
EXT_B = "ext_" + "b" * 16
FP_A = "a" * 64
FP_B = "b" * 64
T_OLD = "2026-01-01T00:00:00Z"
T_NEW = "2026-02-01T00:00:00Z"
N_SLIDES = 30
TRAIN = slice(0, 20)
VAL = slice(20, 26)
TEST = slice(26, 30)


def _manifest(slide_id: str, n: int, extraction_id: str, fingerprint: str) -> PatchManifest:
    xs = np.arange(n, dtype=np.int64) * 256
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": extraction_id,
            "extraction_config": PATCH_CFG, "native_level": 0, "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=xs, y_level0=np.zeros(n, np.int64),
        width_level0=np.full(n, 256, np.int64), height_level0=np.full(n, 256, np.int64),
        output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
        _fingerprint=fingerprint,
    )


def write_cache(processed: Path, slide_id: str, label: int, rng, *, encoder_id: str, dim: int, n: int,
                extraction_id: str = EXT_A, fingerprint: str = FP_A, created_at: str = T_OLD) -> str:
    manifest = _manifest(slide_id, n, extraction_id, fingerprint)
    identity = FeatureCacheIdentity.build(
        manifest, encoder_id=encoder_id, encoder_version="0.0.1",
        encoder_weights_sha256=f"weights-{encoder_id}", preprocessing_fingerprint=f"fp-{encoder_id}",
    )
    emb = rng.normal(size=(n, dim)).astype(np.float32)
    emb[: max(1, n // 5), label] += 3.0  # learnable class signal
    with FeatureCacheWriter(processed, identity, manifest, dim, {"encoder_id": encoder_id}) as w:
        w.write_batch(np.arange(n), emb)
        entry = w.commit({"note": "synthetic"})
    path = entry.directory / FEATURE_MANIFEST
    data = json.loads(path.read_text())
    data["created_at"] = created_at
    path.write_text(json.dumps(data, indent=2))
    return entry.feature_id


def selector(encoder_id: str) -> FeatureSelector:
    return FeatureSelector(
        encoder_id=encoder_id,
        encoder_weights_sha256=f"weights-{encoder_id}",
        preprocessing_fingerprint=f"fp-{encoder_id}",
        patch_signature=PATCH_CFG,
    )


def build_world(tmp_path: Path, encoders=(("enc_a", 16),), task: TaskConfig | None = None):
    """30 patients/slides alternating labels; one cache per (slide, encoder) of extraction A."""
    rng = np.random.default_rng(0)
    task = task or TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    processed = tmp_path / "processed"
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    ids: list[str] = []
    for i in range(N_SLIDES):
        ref = f"synthetic/s{i}.tif"
        sid = compute_slide_id(ref)
        ids.append(sid)
        rows.append(f"{sid},{ref},P{i},{task.class_names[i % 2]}")
        n = int(rng.integers(20, 40))
        for enc, dim in encoders:
            write_cache(processed, sid, i % 2, rng, encoder_id=enc, dim=dim, n=n)
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return task, load_labeled_dataset(csv, task), processed, ids


def quick_cfg(**kw) -> TrainingConfig:
    base = dict(seed=3, epochs=4, learning_rate=1e-3, early_stopping_patience=3, device="cpu",
                max_instances_train=32)
    base.update(kw)
    return TrainingConfig(**base)


def make_ctx(task, dataset, processed, selectors, **kw) -> TrainingContext:
    kw.setdefault("training_config", quick_cfg())
    kw.setdefault("provenance", PROVENANCE_SYNTHETIC)
    kw.setdefault("model_overrides", {"hidden_dim": 8, "attention_dim": 4})
    return TrainingContext(task=task, dataset=dataset, processed_dir=processed, selectors=tuple(selectors), **kw)


# --------------------------------------------------------------------------- #
# Tracer: one run through the seam end to end
# --------------------------------------------------------------------------- #
def test_run_training_single_part_contract_11(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"train": ids[TRAIN], "val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None,
    )
    c = out.contract
    assert c.format_version == "1.1"
    assert c.encoders[0]["role"] == "primary" and len(c.encoders) == 1
    assert c.validate() == []
    assert (out.checkpoint_dir / "checkpoint.json").is_file() and (out.checkpoint_dir / "model_weights.pt").is_file()
    assert out.checkpoint_dir == tmp_path / "run" / "checkpoint" / "seam_model"
    assert read_contract(out.checkpoint_dir).model_id == "seam_model"
    # only the requested sets were evaluated; the held-out set was never touched
    assert set(out.predictions) == {"train", "val"} and set(out.metrics) == {"train", "val"}
    evaluated = {p["slide_id"] for preds in out.predictions.values() for p in preds}
    assert evaluated.isdisjoint(ids[TEST])
    assert "test_metrics" not in c.training
    assert not out.model.training
    assert next(out.model.parameters()).device.type == "cpu"
    times = sorted(r["epoch_seconds"] for r in out.history)
    mid = len(times) // 2
    expected = times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2
    assert out.epoch_seconds == pytest.approx(expected)
    assert out.report["class_weights_note"] == "val loss uses the training-fold class weights"
    assert c.model_config == {"in_dim": 16, "num_classes": 2, "hidden_dim": 8, "attention_dim": 4}


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_public_task_block_no_paths(tmp_path):
    task = TaskConfig(
        task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1},
        dataset_manifest=Path("/abs/dir/labels.csv"), extra={"label_csv": "/abs/x.csv"},
    )
    task, ds, processed, ids = build_world(tmp_path, task=task)
    out = run_training(
        make_ctx(task, ds, processed, [selector("enc_a")]),
        train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None,
    )
    assert out.contract.task["dataset_manifest"] == "labels.csv"
    assert out.contract.task["extra"]["label_csv"] == "x.csv"
    saved = json.loads((out.checkpoint_dir / "checkpoint.json").read_text())
    assert [s for s in _strings(saved) if s.startswith("/") or "\\" in s] == []
