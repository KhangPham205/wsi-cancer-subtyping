"""Supervised ABMIL training with validation-based model selection.

* One bag (slide) per optimization step — bags have variable size.
* The validation set drives checkpoint selection and early stopping; the test
  set is never seen here (it is evaluated separately, once, by the caller).
* Optional inverse-frequency class weighting for imbalanced training sets.
* Seeds Python, NumPy, and PyTorch; the per-epoch training order is drawn from
  a seeded generator.
"""

from __future__ import annotations

import copy
import math
import random
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import torch
from torch import nn

from wsi_ai.evaluation.metrics import classification_metrics
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.runtime.device import resolve_device
from wsi_ai.training.bag_dataset import FeatureBagDataset

SELECTION_METRICS = {
    "val_macro_f1": "max",
    "val_accuracy": "max",
    "val_loss": "min",
}


@dataclass(frozen=True)
class TrainingConfig:
    seed: int = 1337
    epochs: int = 50
    learning_rate: float = 2e-4
    weight_decay: float = 1e-4
    early_stopping_patience: int = 10
    selection_metric: str = "val_macro_f1"
    class_weighting: str = "inverse_frequency"  # or "none"
    max_instances_train: int | None = None
    device: str = "auto"
    deterministic: bool = True

    def __post_init__(self) -> None:
        if self.selection_metric not in SELECTION_METRICS:
            raise ValueError(f"selection_metric must be one of {sorted(SELECTION_METRICS)}.")
        if self.class_weighting not in ("inverse_frequency", "none"):
            raise ValueError("class_weighting must be 'inverse_frequency' or 'none'.")
        if self.epochs < 1 or self.early_stopping_patience < 1:
            raise ValueError("epochs and early_stopping_patience must be >= 1.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrainingResult:
    model: ABMIL
    best_epoch: int
    best_value: float
    selection_metric: str
    history: list[dict[str, Any]]
    class_weights: list[float] | None
    device: dict[str, Any]
    stopped_early: bool
    val_predictions: list[dict[str, Any]] = field(default_factory=list)
    val_metrics: dict[str, Any] = field(default_factory=dict)


def set_seed(seed: int, deterministic: bool = True) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    if deterministic:
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def compute_class_weights(labels: list[int], num_classes: int, strategy: str) -> torch.Tensor | None:
    """Inverse-frequency weights normalized to mean 1 over present classes."""
    if strategy == "none":
        return None
    counts = np.bincount(np.asarray(labels, dtype=np.int64), minlength=num_classes).astype(np.float64)
    weights = np.zeros(num_classes, dtype=np.float64)
    present = counts > 0
    weights[present] = counts[present].sum() / (present.sum() * counts[present])
    return torch.tensor(weights, dtype=torch.float32)


def train_mil(
    model_config: ABMILConfig,
    train_ds: FeatureBagDataset,
    val_ds: FeatureBagDataset,
    config: TrainingConfig,
    class_names: list[str],
    log: Callable[[str], None] = print,
) -> TrainingResult:
    if len(train_ds) == 0 or len(val_ds) == 0:
        raise ValueError("Training and validation sets must both be non-empty.")
    set_seed(config.seed, config.deterministic)
    device = resolve_device(config.device)
    dev = torch.device(device.device)

    model = ABMIL(model_config).to(dev)
    weights = compute_class_weights(train_ds.labels(), model_config.num_classes, config.class_weighting)
    criterion = nn.CrossEntropyLoss(weight=weights.to(dev) if weights is not None else None)
    optimizer = torch.optim.AdamW(model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay)
    order_rng = np.random.default_rng(config.seed)

    mode = SELECTION_METRICS[config.selection_metric]
    best_value = -math.inf if mode == "max" else math.inf
    best_state: dict[str, torch.Tensor] | None = None
    best_epoch = 0
    best_val: tuple[dict[str, Any], list[dict[str, Any]]] = ({}, [])
    history: list[dict[str, Any]] = []
    epochs_without_improvement = 0
    stopped_early = False

    for epoch in range(1, config.epochs + 1):
        model.train()
        train_ds.set_epoch(epoch)
        losses = []
        correct = 0
        for i in order_rng.permutation(len(train_ds)):
            bag, label, _ = train_ds[int(i)]
            out = model(bag.to(dev))
            target = torch.tensor([label], device=dev)
            loss = criterion(out.logits.unsqueeze(0), target)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach()))
            correct += int(out.logits.argmax().item() == label)

        val_metrics, val_preds, val_loss = evaluate_bags(model, val_ds, dev, class_names, criterion)
        record = {
            "epoch": epoch,
            "train_loss": float(np.mean(losses)),
            "train_accuracy": correct / len(train_ds),
            "val_loss": val_loss,
            "val_accuracy": val_metrics.get("accuracy"),
            "val_macro_f1": val_metrics.get("macro_f1"),
            "val_macro_auroc": val_metrics.get("macro_auroc"),
        }
        history.append(record)
        value = record[config.selection_metric]
        value = (-math.inf if mode == "max" else math.inf) if value is None else float(value)
        improved = value > best_value if mode == "max" else value < best_value
        if improved or best_state is None:
            best_value, best_epoch = value, epoch
            best_state = copy.deepcopy({k: v.detach().cpu() for k, v in model.state_dict().items()})
            best_val = (val_metrics, val_preds)
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1
        log(
            f"epoch {epoch:3d} train_loss={record['train_loss']:.4f} val_loss={val_loss:.4f} "
            f"val_acc={_fmt(record['val_accuracy'])} val_macro_f1={_fmt(record['val_macro_f1'])}"
            + ("  *" if best_epoch == epoch else "")
        )
        if epochs_without_improvement >= config.early_stopping_patience:
            stopped_early = True
            log(f"Early stopping at epoch {epoch} (best epoch {best_epoch}).")
            break

    assert best_state is not None
    model.load_state_dict(best_state)
    model.eval()
    return TrainingResult(
        model=model,
        best_epoch=best_epoch,
        best_value=best_value,
        selection_metric=config.selection_metric,
        history=history,
        class_weights=weights.tolist() if weights is not None else None,
        device=device.to_dict(),
        stopped_early=stopped_early,
        val_metrics=best_val[0],
        val_predictions=best_val[1],
    )


@torch.inference_mode()
def evaluate_bags(
    model: ABMIL,
    dataset: FeatureBagDataset,
    device: torch.device,
    class_names: list[str],
    criterion: nn.Module | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], float]:
    """Full-bag evaluation. Returns ``(metrics, per_slide_predictions, mean_loss)``."""
    was_training = model.training
    model.eval()
    y_true: list[int] = []
    probs: list[list[float]] = []
    preds: list[dict[str, Any]] = []
    losses: list[float] = []
    for i in range(len(dataset)):
        bag, label, slide_id = dataset[i]
        out = model(bag.to(device))
        p = torch.softmax(out.logits.float(), dim=0).cpu().numpy()
        if criterion is not None:
            losses.append(float(criterion(out.logits.unsqueeze(0), torch.tensor([label], device=device))))
        y_true.append(int(label))
        probs.append(p.tolist())
        pred = int(p.argmax())
        preds.append({
            "slide_id": slide_id,
            "true_index": int(label),
            "true_label": class_names[int(label)],
            "predicted_index": pred,
            "predicted_label": class_names[pred],
            "probabilities": {name: float(p[j]) for j, name in enumerate(class_names)},
            "patch_count": int(bag.shape[0]),
        })
    if was_training:
        model.train()
    metrics = classification_metrics(np.array(y_true), np.array(probs), class_names)
    return metrics, preds, float(np.mean(losses)) if losses else float("nan")


def _fmt(v) -> str:
    return "n/a" if v is None else f"{v:.4f}"
