"""CR-01: inverse-frequency class weights must change the loss at one bag per step.

Synthetic data only; software-behaviour checks, not performance evidence.
"""

from __future__ import annotations

import pytest
import torch
from test_training import DIM, synthetic_setup  # noqa: F401  (fixture re-export)
from torch import nn
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, bag_loss, compute_class_weights, evaluate_bags, train_mil


def _bags(synthetic_setup):
    task, ds, split, processed = synthetic_setup
    sel = FeatureSelector(encoder_id="test_tiny_cnn")
    tr, _, _ = resolve_bags(processed, ds, split.train, sel)
    va, _, _ = resolve_bags(processed, ds, split.val, sel)
    return task, tr, va


def _mc():
    return ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4)


def test_bag_loss_scales_by_the_label_weight():
    logits = torch.tensor([0.3, -0.2])
    weights = torch.tensor([0.5, 3.0])
    plain = nn.functional.cross_entropy(logits.unsqueeze(0), torch.tensor([1]))
    assert float(bag_loss(logits, 1, None)) == pytest.approx(float(plain))
    assert float(bag_loss(logits, 1, weights)) == pytest.approx(3.0 * float(plain))
    assert float(bag_loss(logits, 0, weights)) != pytest.approx(float(bag_loss(logits, 0, None)))


def test_mean_bag_loss_over_training_labels_equals_full_batch_weighted_ce():
    # The paper weights have sample-weighted mean 1, so the per-bag mean is torch's weighted mean.
    labels = [0, 0, 0, 1]
    weights = compute_class_weights(labels, 2, "inverse_frequency")
    gen = torch.Generator().manual_seed(0)
    logits = torch.randn(len(labels), 2, generator=gen)
    per_bag = torch.stack([bag_loss(logits[i], y, weights) for i, y in enumerate(labels)]).mean()
    full = nn.CrossEntropyLoss(weight=weights)(logits, torch.tensor(labels))
    assert float(per_bag) == pytest.approx(float(full), rel=1e-6)


def test_evaluate_bags_val_loss_is_weighted_mean(synthetic_setup):
    task, tr, va = _bags(synthetic_setup)
    torch.manual_seed(0)
    from wsi_ai.models.factory import build_model

    model = build_model("abmil", _mc().to_dict())
    weights = torch.tensor([0.25, 4.0])
    ds = FeatureBagDataset(va)
    _, preds, unweighted = evaluate_bags(model, ds, "cpu", task.class_names, nn.CrossEntropyLoss())
    _, _, weighted = evaluate_bags(model, ds, "cpu", task.class_names, nn.CrossEntropyLoss(weight=weights))
    logits = torch.tensor([p["logits"] for p in preds])
    targets = torch.tensor([p["true_index"] for p in preds])
    assert unweighted == pytest.approx(float(nn.CrossEntropyLoss()(logits, targets)), rel=1e-5)
    assert weighted == pytest.approx(float(nn.CrossEntropyLoss(weight=weights)(logits, targets)), rel=1e-5)
    assert weighted != pytest.approx(unweighted, rel=1e-3)


def test_inverse_frequency_changes_training(synthetic_setup):
    task, tr, va = _bags(synthetic_setup)
    labels = FeatureBagDataset(tr).labels()
    assert labels.count(0) != labels.count(1), "fixture must be imbalanced for this check"

    def run(strategy):
        cfg = TrainingConfig(seed=4, epochs=2, device="cpu", class_weighting=strategy)
        return train_mil(_mc(), FeatureBagDataset(tr, training=True), FeatureBagDataset(va), cfg,
                         task.class_names, log=lambda s: None)

    weighted, plain = run("inverse_frequency"), run("none")
    assert weighted.class_weights is not None and plain.class_weights is None
    assert weighted.history[0]["train_loss"] != pytest.approx(plain.history[0]["train_loss"], rel=1e-6)
    w_state, p_state = weighted.model.state_dict(), plain.model.state_dict()
    assert any(not torch.allclose(w_state[k], p_state[k]) for k in w_state)
