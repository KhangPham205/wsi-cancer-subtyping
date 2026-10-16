"""07-24 trainer tests: the opt-in ``restore_best=False`` keeps the final epoch's weights.

GAP-1 (protocol v3 refit) needs a trainer that can keep the last epoch instead of the best
inner-validation epoch. The default (``restore_best=True``) must behave exactly as before.
Synthetic data only; software-behaviour checks, not performance evidence.
"""

from __future__ import annotations

import pytest
import torch
from test_training import DIM, synthetic_setup  # noqa: F401  (fixture re-export)
from test_training_runner import TRAIN, VAL, build_world, make_ctx, quick_cfg, selector
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.runner import run_training
from wsi_ai.training.trainer import TrainingConfig, TrainingConfigError, train_mil

_TIMING_KEYS = {"epoch_seconds", "load_seconds"}


def _bags(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    tr, _, _ = resolve_bags(processed, ds, split.train, sel)
    va, _, _ = resolve_bags(processed, ds, split.val, sel)
    return task, tr, va


def _mc():
    return ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)


def _run(synthetic_setup, cfg):
    task, tr, va = _bags(synthetic_setup)
    return train_mil(
        _mc(), FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg, task.class_names, log=lambda s: None
    )


def _strip_timing(history):
    return [{k: v for k, v in row.items() if k not in _TIMING_KEYS} for row in history]


def _capture_states(monkeypatch):
    """Wrap trainer.evaluate_bags: capture the model state at every epoch, return the real evaluation."""
    import wsi_ai.training.trainer as trainer

    orig = trainer.evaluate_bags
    captured: dict[int, dict] = {}

    def capturing(model, ds, device, class_names, criterion=None):
        captured[len(captured) + 1] = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        return orig(model, ds, device, class_names, criterion)

    monkeypatch.setattr(trainer, "evaluate_bags", capturing)
    return captured


def _scripted_with_metrics(monkeypatch, losses):
    """Scripted per-epoch validation loss with a distinct metrics mapping per epoch."""
    import wsi_ai.training.trainer as trainer

    it = iter(enumerate(losses, start=1))

    def fake(model, ds, device, class_names, criterion=None):
        epoch, loss = next(it)
        metrics = {"accuracy": 0.1 * epoch, "macro_f1": 0.1 * epoch, "macro_auroc": 0.1 * epoch, "epoch_marker": epoch}
        return metrics, [{"slide_id": f"epoch-{epoch}"}], loss

    monkeypatch.setattr(trainer, "evaluate_bags", fake)


def test_default_and_explicit_restore_best_are_identical(synthetic_setup):
    default = _run(synthetic_setup, TrainingConfig(seed=4, epochs=3, device="cpu"))
    explicit = _run(synthetic_setup, TrainingConfig(seed=4, epochs=3, device="cpu", restore_best=True))
    assert _strip_timing(default.history) == _strip_timing(explicit.history)
    assert (default.best_epoch, default.best_value) == (explicit.best_epoch, explicit.best_value)
    assert default.model.state_dict().keys() == explicit.model.state_dict().keys()
    for k, v in default.model.state_dict().items():
        assert torch.equal(v.cpu(), explicit.model.state_dict()[k].cpu())


def test_restore_best_false_keeps_final_epoch_weights(synthetic_setup, monkeypatch):
    captured = _capture_states(monkeypatch)
    cfg = TrainingConfig(seed=1, epochs=4, early_stopping_patience=4, restore_best=False, device="cpu")
    res = _run(synthetic_setup, cfg)
    assert len(res.history) == 4
    assert res.best_epoch == 4 == len(res.history)
    assert res.stopped_early is False
    for k, v in res.model.state_dict().items():
        assert torch.equal(v.cpu(), captured[4][k])


def test_restore_best_false_reports_last_epoch_values(synthetic_setup, monkeypatch):
    _scripted_with_metrics(monkeypatch, [0.5, 0.9, 0.8])
    cfg = TrainingConfig(
        seed=1, epochs=3, early_stopping_patience=5, selection_metric="val_loss", restore_best=False, device="cpu"
    )
    res = _run(synthetic_setup, cfg)
    assert res.best_epoch == 3
    assert res.best_value == pytest.approx(0.8)
    assert res.val_metrics["epoch_marker"] == 3
    assert res.val_predictions == [{"slide_id": "epoch-3"}]

    # The same script with the default still selects epoch 1.
    _scripted_with_metrics(monkeypatch, [0.5, 0.9, 0.8])
    cfg_default = TrainingConfig(
        seed=1, epochs=3, early_stopping_patience=5, selection_metric="val_loss", restore_best=True, device="cpu"
    )
    res_default = _run(synthetic_setup, cfg_default)
    assert res_default.best_epoch == 1
    assert res_default.best_value == pytest.approx(0.5)
    assert res_default.val_metrics["epoch_marker"] == 1


@pytest.mark.parametrize("bad", [0, 1, "no", None])
def test_restore_best_must_be_a_bool(bad):
    with pytest.raises(TrainingConfigError):
        TrainingConfig(restore_best=bad)


def test_to_dict_records_restore_best():
    assert TrainingConfig().to_dict()["restore_best"] is True
    assert TrainingConfig(restore_best=False).to_dict()["restore_best"] is False


# --------------------------------------------------------------------------- seam (run_training)


def _seam_run(tmp_path, cfg):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], training_config=cfg)
    return run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None,
    )


def test_run_training_records_restore_best_false(tmp_path):
    out = _seam_run(tmp_path, quick_cfg(epochs=3, early_stopping_patience=3, restore_best=False))
    assert out.contract.training["config"]["restore_best"] is False
    assert out.report["training_config"]["restore_best"] is False
    assert out.best_epoch == 3 == len(out.history)
    assert out.contract.training["best_epoch"] == 3
    assert out.contract.validate() == []


def test_run_training_default_records_restore_best_true(tmp_path):
    out = _seam_run(tmp_path, quick_cfg())
    assert out.contract.training["config"]["restore_best"] is True
    assert out.report["training_config"]["restore_best"] is True
