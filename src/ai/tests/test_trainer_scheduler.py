"""TRN-01 trainer tests: default-history pin, plateau scheduler, accumulation, logits.

Synthetic data only; software-behaviour checks, not performance evidence.
"""

from __future__ import annotations

import pytest
from test_training import DIM, synthetic_setup  # noqa: F401  (fixture re-export)
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, train_mil


# Recorded on the UNMODIFIED Phase 3 trainer (test_training.py:143-152 setup). That trainer's
# weighted CrossEntropyLoss cancelled the class weight at one bag per step (05-REVIEW CR-01), so
# these numbers are unweighted training; they now pin class_weighting="none".
# (train_loss, train_accuracy, val_loss, val_accuracy, val_macro_f1, val_macro_auroc)
PINNED_HISTORY = [
    (0.8161277734872067, 0.48484848484848486, 0.7548186381657919, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.8052759585958539, 0.48484848484848486, 0.749581926398807, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.7976621904156425, 0.48484848484848486, 0.7429613934622871, 0.5555555555555556, 0.35714285714285715, 0.2),
]

# Same setup with the default inverse_frequency weights actually applied (CR-01 fix).
PINNED_WEIGHTED_HISTORY = [
    (0.8023882562463934, 0.48484848484848486, 0.7418954201204896, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.7924972438451016, 0.48484848484848486, 0.7372107402384681, 0.5555555555555556, 0.35714285714285715, 0.2),
    (0.7856074111028151, 0.48484848484848486, 0.7312198771965069, 0.5555555555555556, 0.35714285714285715, 0.2),
]


def _bags(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    tr, _, _ = resolve_bags(processed, ds, split.train, sel)
    va, _, _ = resolve_bags(processed, ds, split.val, sel)
    return task, tr, va


@pytest.mark.parametrize(
    ("class_weighting", "pinned"),
    [("none", PINNED_HISTORY), ("inverse_frequency", PINNED_WEIGHTED_HISTORY)],
)
def test_default_config_history_unchanged(synthetic_setup, class_weighting, pinned):
    task, tr, va = _bags(synthetic_setup)
    cfg = TrainingConfig(seed=4, epochs=3, device="cpu", class_weighting=class_weighting)
    mc = ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)
    h = train_mil(mc, FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None).history
    assert len(h) == 3
    for row, (tl, ta, vl, va_, vf, vauc) in zip(h, pinned, strict=True):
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


# --------------------------------------------------------------------------- Task 2


def _count_steps(monkeypatch):
    import torch

    calls = {"n": 0}
    orig = torch.optim.AdamW.step

    def spy(self, *a, **k):
        calls["n"] += 1
        return orig(self, *a, **k)

    monkeypatch.setattr(torch.optim.AdamW, "step", spy)
    return calls


@pytest.mark.parametrize(("k", "expected"), [(1, 10), (4, 3)])
def test_grad_accum_step_count(synthetic_setup, monkeypatch, k, expected):
    task, tr, va = _bags(synthetic_setup)
    calls = _count_steps(monkeypatch)
    cfg = TrainingConfig(seed=1, epochs=1, device="cpu", grad_accum_bags=k)
    train_mil(_mc(), FeatureBagDataset(tr[:10], training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None)
    assert calls["n"] == expected


def test_val_loss_selection_restores_best_state(synthetic_setup, monkeypatch):
    import torch

    _scripted(monkeypatch, [0.8, 0.5, 0.7, 0.9])
    cfg = TrainingConfig(seed=1, epochs=4, early_stopping_patience=5, selection_metric="val_loss", device="cpu")
    captured: dict[int, dict] = {}
    orig_eval = None

    import wsi_ai.training.trainer as trainer

    orig_eval = trainer.evaluate_bags
    epoch_counter = {"n": 0}

    def capturing(model, ds, device, class_names, criterion=None):
        epoch_counter["n"] += 1
        captured[epoch_counter["n"]] = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        return orig_eval(model, ds, device, class_names, criterion)

    monkeypatch.setattr(trainer, "evaluate_bags", capturing)
    res = _run(synthetic_setup, cfg)
    assert res.best_epoch == 2
    assert res.best_value == pytest.approx(0.5)
    for k, v in res.model.state_dict().items():
        assert torch.equal(v.cpu(), captured[2][k])


def test_early_stopping_patience_on_val_loss(synthetic_setup, monkeypatch):
    _scripted(monkeypatch, [0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    cfg = TrainingConfig(seed=1, epochs=6, early_stopping_patience=3, selection_metric="val_loss", device="cpu")
    res = _run(synthetic_setup, cfg)
    assert len(res.history) == 4
    assert res.stopped_early is True


def test_evaluate_bags_returns_logits_consistent_with_probabilities(synthetic_setup):
    import numpy as np
    import torch
    from wsi_ai.training.trainer import evaluate_bags

    task, tr, va = _bags(synthetic_setup)
    res = _run(synthetic_setup, TrainingConfig(seed=1, epochs=1, device="cpu"))
    _, preds, _ = evaluate_bags(res.model, FeatureBagDataset(va), "cpu", task.class_names)
    assert preds
    for row in preds:
        assert len(row["logits"]) == 2
        soft = torch.softmax(torch.tensor(row["logits"], dtype=torch.float64), dim=0).numpy()
        assert np.allclose(soft, [row["probabilities"][n] for n in task.class_names], atol=1e-6)


def test_min_lr_floor(synthetic_setup, monkeypatch):
    _scripted(monkeypatch, [1.0, 1.1, 1.2, 1.3, 1.4, 1.5])
    cfg = TrainingConfig(
        seed=1, epochs=6, learning_rate=1e-3, early_stopping_patience=10, selection_metric="val_loss",
        device="cpu", lr_scheduler={"type": "reduce_on_plateau", "factor": 0.5, "patience": 0, "min_lr": 2.5e-4},
    )
    lrs = [r["lr"] for r in _run(synthetic_setup, cfg).history]
    assert min(lrs) >= 2.5e-4 - 1e-12
    assert lrs[-1] == pytest.approx(2.5e-4)


def test_scheduler_config_coercion_mapping_string_none():
    from wsi_ai.training.trainer import LRSchedulerConfig

    assert LRSchedulerConfig.coerce(None).type == "none"
    d = LRSchedulerConfig.coerce("reduce_on_plateau")
    assert (d.type, d.factor, d.patience, d.min_lr) == ("reduce_on_plateau", 0.5, 2, 1e-6)
    assert LRSchedulerConfig.coerce(d) is d
    cfg = TrainingConfig(lr_scheduler={"type": "reduce_on_plateau", "factor": 0.25, "patience": 3})
    out = cfg.to_dict()["lr_scheduler"]
    assert out["factor"] == 0.25 and out["patience"] == 3 and out["type"] == "reduce_on_plateau"
    assert TrainingConfig(lr_scheduler=out).lr_scheduler == cfg.lr_scheduler
    default = TrainingConfig().to_dict()
    assert default["lr_scheduler"]["type"] == "none"
    assert default["grad_accum_bags"] == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lr_scheduler": {"type": "cosine"}},
        {"lr_scheduler": {"type": "reduce_on_plateau", "factor": 1.0}},
        {"lr_scheduler": {"type": "reduce_on_plateau", "factor": 0}},
        {"lr_scheduler": {"type": "reduce_on_plateau", "patience": -1}},
        {"lr_scheduler": {"type": "reduce_on_plateau", "bogus": 1}},
        {"grad_accum_bags": 0},
    ],
)
def test_invalid_scheduler_rejected(kwargs):
    from wsi_ai.training.trainer import TrainingConfigError

    with pytest.raises(TrainingConfigError):
        TrainingConfig(**kwargs)
    assert issubclass(TrainingConfigError, ValueError)


def test_scheduler_skips_nonfinite_val_loss(synthetic_setup, monkeypatch):
    _scripted(monkeypatch, [1.0, float("nan"), float("inf"), float("nan"), 0.5])
    cfg = TrainingConfig(
        seed=1, epochs=5, learning_rate=1e-3, early_stopping_patience=10, selection_metric="val_loss",
        device="cpu", lr_scheduler={"type": "reduce_on_plateau", "factor": 0.5, "patience": 2},
    )
    lrs = [r["lr"] for r in _run(synthetic_setup, cfg).history]
    assert lrs == pytest.approx([1e-3] * 5)


def test_scheduler_no_verbose_kwarg(synthetic_setup, monkeypatch):
    import torch

    seen: dict = {}
    orig = torch.optim.lr_scheduler.ReduceLROnPlateau

    def spy(*a, **k):
        seen.update(k)
        return orig(*a, **k)

    monkeypatch.setattr(torch.optim.lr_scheduler, "ReduceLROnPlateau", spy)
    _scripted(monkeypatch, [1.0, 0.9])
    cfg = TrainingConfig(seed=1, epochs=2, device="cpu", lr_scheduler="reduce_on_plateau")
    _run(synthetic_setup, cfg)
    assert seen and "verbose" not in seen
    assert seen["mode"] == "min" and seen["threshold_mode"] == "rel"


def test_history_has_lr_epoch_and_load_seconds(synthetic_setup):
    res = _run(synthetic_setup, TrainingConfig(seed=1, epochs=2, device="cpu"))
    for row in res.history:
        assert row["lr"] == pytest.approx(2e-4)
        assert row["epoch_seconds"] > 0
        assert row["load_seconds"] >= 0
