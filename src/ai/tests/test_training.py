"""MIL training pipeline on SYNTHETIC feature caches.

The synthetic bags have class-dependent embedding shifts so the training loop
has a learnable signal. Passing these tests shows the software trains,
selects, and evaluates correctly — it is NOT evidence of cancer-classification
performance.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.feature_store import FeatureCacheIdentity, FeatureCacheWriter
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import SplitConfig, make_split
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, compute_class_weights, evaluate_bags, train_mil

DIM = 16
PATCH_CFG = {
    "output_width": 256, "output_height": 256, "resolution_mode": "native_level",
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}


def synthetic_manifest(slide_id: str, n: int) -> PatchManifest:
    xs = np.arange(n, dtype=np.int64) * 256
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": "ext_" + "0" * 16,
            "extraction_config": PATCH_CFG, "native_level": 0, "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=xs, y_level0=np.zeros(n, np.int64),
        width_level0=np.full(n, 256, np.int64), height_level0=np.full(n, 256, np.int64),
        output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
    )


def write_synthetic_cache(processed: Path, slide_id: str, label: int, rng, encoder_id="test_tiny_cnn"):
    n = int(rng.integers(20, 60))
    m = synthetic_manifest(slide_id, n)
    ident = FeatureCacheIdentity.build(
        m, encoder_id=encoder_id, encoder_version="0.0.1",
        encoder_weights_sha256="synthetic-test-weights", preprocessing_fingerprint="fp",
    )
    emb = rng.normal(size=(n, DIM)).astype(np.float32)
    # Class signal lives in a subset of "informative" instances.
    k = max(1, n // 5)
    emb[:k, label] += 3.0
    with FeatureCacheWriter(processed, ident, m, DIM, {"encoder_id": encoder_id}) as w:
        w.write_batch(np.arange(n), emb)
        w.commit({"note": "synthetic"})


@pytest.fixture
def synthetic_setup(tmp_path):
    rng = np.random.default_rng(0)
    task = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    processed = tmp_path / "processed"
    for p in range(40):
        label = p % 2
        for s in range(2 if p % 5 == 0 else 1):
            ref = f"synthetic/p{p}_s{s}.tif"
            sid = compute_slide_id(ref)
            rows.append(f"{sid},{ref},P{p},{task.class_names[label]}")
            write_synthetic_cache(processed, sid, label, rng)
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    ds = load_labeled_dataset(csv, task)
    split = make_split(ds, SplitConfig(seed=5))
    return task, ds, split, processed


def test_resolve_bags_uses_selector(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn", patch_signature=PATCH_CFG)
    bags, missing, _ = resolve_bags(processed, ds, split.train, sel)
    assert len(bags) == len(split.train) and not missing
    other = FeatureSelector(encoder_id="resnet50_trunc_imagenet")
    bags, missing, _ = resolve_bags(processed, ds, split.train, other)
    assert not bags and len(missing) == len(split.train)
    wrong_patch = FeatureSelector(encoder_id="test_tiny_cnn", patch_signature={**PATCH_CFG, "native_level": 1})
    assert not resolve_bags(processed, ds, split.train, wrong_patch)[0]


def test_resolve_bags_unknown_slide_id_is_clear_error(synthetic_setup):
    _, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn", patch_signature=PATCH_CFG)
    with pytest.raises(ValueError, match="not in the dataset"):
        resolve_bags(processed, ds, [*split.train, "slide_unknown"], sel)


def test_resolve_bags_tolerates_corrupt_manifest_listing_entry(synthetic_setup, monkeypatch):
    import wsi_ai.training.bag_dataset as bd

    _, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn", patch_signature=PATCH_CFG)

    def boom(_directory):
        raise KeyError("identity")

    monkeypatch.setattr(bd, "open_feature_cache", boom)
    bags, missing, notes = resolve_bags(processed, ds, split.train, sel)
    assert not bags and len(missing) == len(split.train) and notes


def test_bag_sampling_is_deterministic_and_bounded(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    bags, _, _ = resolve_bags(processed, ds, split.train, FeatureSelector(encoder_id="test_tiny_cnn"))
    train = FeatureBagDataset(bags, training=True, max_instances=10, seed=3)
    train.set_epoch(1)
    a = train[0][0]
    b = train[0][0]
    assert a.shape[0] == 10 and np.array_equal(a.numpy(), b.numpy())
    train.set_epoch(2)
    assert not np.array_equal(train[0][0].numpy(), a.numpy())
    full = FeatureBagDataset(bags, training=False, max_instances=10)
    assert full[0][0].shape[0] == bags[0].patch_count  # evaluation never subsamples


def test_default_dataset_coords_is_none(synthetic_setup):
    """Default datasets carry no coords so v1 training never reads a stride (19-08)."""
    _, ds, split, processed = synthetic_setup
    bags, _, _ = resolve_bags(processed, ds, split.train[:1], FeatureSelector(encoder_id="test_tiny_cnn"))
    _, coords, _, _ = FeatureBagDataset(bags)[0]
    assert coords is None


def test_class_weights():
    w = compute_class_weights([0, 0, 0, 1], 3, "inverse_frequency")
    assert w[2] == 0 and w[1] > w[0]
    assert compute_class_weights([0, 1], 2, "none") is None


def test_train_select_and_evaluate(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    train_bags, _, _ = resolve_bags(processed, ds, split.train, sel)
    val_bags, _, _ = resolve_bags(processed, ds, split.val, sel)
    test_bags, _, _ = resolve_bags(processed, ds, split.test, sel)
    cfg = TrainingConfig(seed=1, epochs=15, learning_rate=1e-3, early_stopping_patience=5, device="cpu",
                         max_instances_train=32)
    logs: list[str] = []
    result = train_mil(
        ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=32, attention_dim=16),
        FeatureBagDataset(train_bags, training=True, max_instances=32, seed=1),
        FeatureBagDataset(val_bags),
        cfg, task.class_names, log=logs.append,
    )
    assert 1 <= result.best_epoch <= len(result.history)
    assert result.selection_metric == "val_macro_f1"
    assert result.history[result.best_epoch - 1]["val_macro_f1"] == pytest.approx(result.best_value)
    assert not result.model.training
    # Synthetic signal is learnable: software sanity check only.
    metrics, preds, _ = evaluate_bags(result.model, FeatureBagDataset(test_bags), "cpu", task.class_names)
    assert metrics["accuracy"] >= 0.75
    assert len(preds) == len(test_bags)
    assert set(preds[0]["probabilities"]) == {"neg", "pos"}


def test_training_is_reproducible(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    tr, _, _ = resolve_bags(processed, ds, split.train, sel)
    va, _, _ = resolve_bags(processed, ds, split.val, sel)
    cfg = TrainingConfig(seed=4, epochs=3, device="cpu")
    mc = ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)
    h1 = train_mil(mc, FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None).history
    h2 = train_mil(mc, FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None).history
    assert [r["train_loss"] for r in h1] == pytest.approx([r["train_loss"] for r in h2])


def test_empty_bags_rejected(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    bags, _, _ = resolve_bags(processed, ds, split.train[:1], FeatureSelector(encoder_id="test_tiny_cnn"))
    import dataclasses

    with pytest.raises(ValueError, match="Empty bags"):
        FeatureBagDataset([dataclasses.replace(bags[0], patch_count=0)])
