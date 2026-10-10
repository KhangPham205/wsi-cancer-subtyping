"""TRN-01 trainer tests: default-history pin, plateau scheduler, accumulation, logits.

Synthetic data only; software-behaviour checks, not performance evidence.
"""

from __future__ import annotations

import pytest
from test_training import DIM, synthetic_setup  # noqa: F401  (fixture re-export)
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, train_mil


# Recorded on the UNMODIFIED Phase 3 trainer (test_training.py:143-152 setup).
# (train_loss, train_accuracy, val_loss, val_accuracy, val_macro_f1, val_macro_auroc)
PINNED_HISTORY = [
    (0.8161277734872067, 0.48484848484848486, 0.7548186381657919, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.8052759585958539, 0.48484848484848486, 0.749581926398807, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.7976621904156425, 0.48484848484848486, 0.7429613934622871, 0.5555555555555556, 0.35714285714285715, 0.2),
]


def _bags(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    tr, _, _ = resolve_bags(processed, ds, split.train, sel)
    va, _, _ = resolve_bags(processed, ds, split.val, sel)
    return task, tr, va


def test_default_config_history_unchanged(synthetic_setup):
    task, tr, va = _bags(synthetic_setup)
    cfg = TrainingConfig(seed=4, epochs=3, device="cpu")
    mc = ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)
    h = train_mil(mc, FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None).history
    assert len(h) == 3
    for row, (tl, ta, vl, va_, vf, vauc) in zip(h, PINNED_HISTORY, strict=True):
        assert row["train_loss"] == pytest.approx(tl, rel=1e-5)
        assert row["train_accuracy"] == pytest.approx(ta, rel=1e-5)
        assert row["val_loss"] == pytest.approx(vl, rel=1e-5)
        assert row["val_accuracy"] == pytest.approx(va_, rel=1e-5)
        assert row["val_macro_f1"] == pytest.approx(vf, rel=1e-5)
        assert row["val_macro_auroc"] == pytest.approx(vauc, rel=1e-5)
    assert {"epoch", "train_loss", "train_accuracy", "val_loss", "val_accuracy",
            "val_macro_f1", "val_macro_auroc"} <= set(h[0])


# --------------------------------------------------------------------------- helpers


def _mc():
    return ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)


def _scripted(monkeypatch, losses):
    """Replace evaluate_bags with a scripted per-epoch validation loss."""
    import wsi_ai.training.trainer as trainer

    it = iter(losses)

    def fake(model, ds, device, class_names, criterion=None):
        return {"accuracy": 0.5, "macro_f1": 0.5, "macro_auroc": 0.5}, [], next(it)

    monkeypatch.setattr(trainer, "evaluate_bags", fake)


def _run(synthetic_setup, cfg, log=lambda s: None):
    task, tr, va = _bags(synthetic_setup)
    return train_mil(_mc(), FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=log)


def test_reduce_on_plateau_halves_lr_after_patience(synthetic_setup, monkeypatch):
    _scripted(monkeypatch, [1.0, 0.9, 0.95, 0.96, 0.97, 0.98])
    cfg = TrainingConfig(
        seed=1, epochs=6, learning_rate=1e-3, early_stopping_patience=5, selection_metric="val_loss",
        device="cpu", lr_scheduler={"type": "reduce_on_plateau", "factor": 0.5, "patience": 2},
    )
    logs: list[str] = []
    res = _run(synthetic_setup, cfg, log=logs.append)
    assert [r["lr"] for r in res.history] == pytest.approx([1e-3] * 5 + [5e-4])
    assert any(m.startswith("lr ") and "->" in m for m in logs)
