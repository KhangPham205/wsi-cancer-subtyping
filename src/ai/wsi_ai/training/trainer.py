"""Supervised ABMIL training with validation-based model selection.

* One bag (slide) per optimization step — bags have variable size.
* The validation set drives checkpoint selection and early stopping; the test
  set is never seen here (it is evaluated separately, once, by the caller).
* Optional inverse-frequency class weighting for imbalanced training sets.
* ``restore_best=False`` (opt-in, protocol v3 refit) keeps the final epoch's weights.
* Seeds Python, NumPy, and PyTorch; the per-epoch training order is drawn from
  a seeded generator.
"""

from __future__ import annotations

import copy
import math
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import torch
from torch import nn

from wsi_ai.evaluation.metrics import classification_metrics
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.models.factory import build_model
from wsi_ai.runtime.device import resolve_device
from wsi_ai.training.bag_dataset import FeatureBagDataset

SELECTION_METRICS = {
    "val_macro_f1": "max",
    "val_accuracy": "max",
    "val_loss": "min",
}


class TrainingConfigError(ValueError):
    """Invalid training / scheduler configuration."""


LR_SCHEDULER_TYPES = ("none", "reduce_on_plateau")


@dataclass(frozen=True)
class LRSchedulerConfig:
    """Learning-rate schedule. ``reduce_on_plateau`` steps on the validation loss."""

    type: str = "none"
    factor: float = 0.5
    patience: int = 2
    min_lr: float = 1e-6
    threshold: float = 1e-4
    cooldown: int = 0

    def __post_init__(self) -> None:
        if self.type not in LR_SCHEDULER_TYPES:
            raise TrainingConfigError(f"lr_scheduler.type must be one of {list(LR_SCHEDULER_TYPES)}, got {self.type!r}.")
        if not (isinstance(self.factor, (int, float)) and 0 < self.factor < 1):
            raise TrainingConfigError(f"lr_scheduler.factor must satisfy 0 < factor < 1, got {self.factor!r}.")
        for name in ("patience", "cooldown"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise TrainingConfigError(f"lr_scheduler.{name} must be an integer >= 0, got {v!r}.")
        if not (isinstance(self.min_lr, (int, float)) and self.min_lr >= 0):
            raise TrainingConfigError(f"lr_scheduler.min_lr must be >= 0, got {self.min_lr!r}.")
        if not (isinstance(self.threshold, (int, float)) and self.threshold >= 0):
            raise TrainingConfigError(f"lr_scheduler.threshold must be >= 0, got {self.threshold!r}.")

    @classmethod
    def coerce(cls, value: LRSchedulerConfig | Mapping[str, Any] | str | None) -> LRSchedulerConfig:
        if value is None:
            return cls()
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls(type=value)
        if isinstance(value, Mapping):
            known = {f for f in cls.__dataclass_fields__}
            unknown = sorted(set(value) - known)
            if unknown:
                raise TrainingConfigError(f"Unknown lr_scheduler keys: {unknown}.")
            return cls(**value)
        raise TrainingConfigError(f"Cannot interpret lr_scheduler value {value!r}.")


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
    lr_scheduler: LRSchedulerConfig | Mapping[str, Any] | str | None = None
    grad_accum_bags: int = 1
    restore_best: bool = True  # False: keep the final epoch's weights (07-24, XR-03 exception)

    def __post_init__(self) -> None:
        if self.selection_metric not in SELECTION_METRICS:
            raise ValueError(f"selection_metric must be one of {sorted(SELECTION_METRICS)}.")
        if self.class_weighting not in ("inverse_frequency", "none"):
            raise ValueError("class_weighting must be 'inverse_frequency' or 'none'.")
        if self.epochs < 1 or self.early_stopping_patience < 1:
            raise ValueError("epochs and early_stopping_patience must be >= 1.")
        if isinstance(self.grad_accum_bags, bool) or not isinstance(self.grad_accum_bags, int) or self.grad_accum_bags < 1:
            raise TrainingConfigError(f"grad_accum_bags must be an integer >= 1, got {self.grad_accum_bags!r}.")
        if not isinstance(self.restore_best, bool):
            raise TrainingConfigError(f"restore_best must be a bool, got {self.restore_best!r}.")
        object.__setattr__(self, "lr_scheduler", LRSchedulerConfig.coerce(self.lr_scheduler))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrainingResult:
    model: nn.Module
    best_epoch: int  # epoch whose weights the model carries (the last epoch when restore_best=False)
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
    """Inverse-frequency class weights, w_c = N/(K·n_c) over the K present classes.

    This is the paper formula; the sample-weighted mean is 1 (sum_c n_c·w_c = N), so the
    per-bag mean of :func:`bag_loss` over the training fold equals the full-batch weighted
    cross-entropy. Absent classes get weight 0.
    """
    if strategy == "none":
        return None
    counts = np.bincount(np.asarray(labels, dtype=np.int64), minlength=num_classes).astype(np.float64)
    weights = np.zeros(num_classes, dtype=np.float64)
    present = counts > 0
    weights[present] = counts[present].sum() / (present.sum() * counts[present])
    return torch.tensor(weights, dtype=torch.float32)


def bag_loss(logits: torch.Tensor, label: int, weights: torch.Tensor | None) -> torch.Tensor:
    """Cross-entropy of one bag scaled by its class weight, ``w_y · CE``.

    ``nn.CrossEntropyLoss(weight=...)`` with mean reduction divides by the target weight, so at
    one bag per step the weight cancels; this applies it explicitly.
    """
    target = torch.tensor([label], device=logits.device)
    loss = nn.functional.cross_entropy(logits.unsqueeze(0), target)
    return loss if weights is None else loss * weights[label]


def train_mil(
    model_config: ABMILConfig | Mapping[str, Any],
    train_ds: FeatureBagDataset,
    val_ds: FeatureBagDataset,
    config: TrainingConfig,
    class_names: list[str],
    log: Callable[[str], None] = print,
    *,
    architecture: str = "abmil",
) -> TrainingResult:
    if len(train_ds) == 0 or len(val_ds) == 0:
        raise ValueError("Training and validation sets must both be non-empty.")
    set_seed(config.seed, config.deterministic)
    device = resolve_device(config.device)
    dev = torch.device(device.device)

    cfg_dict = model_config.to_dict() if hasattr(model_config, "to_dict") else dict(model_config)
    model = build_model(architecture, cfg_dict).to(dev)
    weights = compute_class_weights(train_ds.labels(), int(cfg_dict["num_classes"]), config.class_weighting)
    criterion = nn.CrossEntropyLoss(weight=weights.to(dev) if weights is not None else None)
    optimizer = torch.optim.AdamW(model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay)
    sched_cfg = config.lr_scheduler
    scheduler = None
    if sched_cfg.type == "reduce_on_plateau":
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer,
            mode="min",
            factor=sched_cfg.factor,
            patience=sched_cfg.patience,
            threshold=sched_cfg.threshold,
            threshold_mode="rel",
            cooldown=sched_cfg.cooldown,
            min_lr=sched_cfg.min_lr,
        )
    accum = config.grad_accum_bags
    order_rng = np.random.default_rng(config.seed)

    mode = SELECTION_METRICS[config.selection_metric]
    best_value = -math.inf if mode == "max" else math.inf
    best_state: dict[str, torch.Tensor] | None = None
    best_epoch = 0
    best_val: tuple[dict[str, Any], list[dict[str, Any]]] = ({}, [])
    last_value = best_value
    last_val = best_val
    history: list[dict[str, Any]] = []
    epochs_without_improvement = 0
    stopped_early = False

    for epoch in range(1, config.epochs + 1):
        epoch_start = time.perf_counter()
        epoch_lr = float(optimizer.param_groups[0]["lr"])
        load_seconds = 0.0
        model.train()
        train_ds.set_epoch(epoch)
        losses = []
        correct = 0
        order = order_rng.permutation(len(train_ds))
        n_bags = len(order)
        if accum > 1:
            optimizer.zero_grad(set_to_none=True)
        for pos, i in enumerate(order):
            t0 = time.perf_counter()
            bag, coords, label, _ = train_ds[int(i)]
            load_seconds += time.perf_counter() - t0
            out = model(bag.to(dev), coords=None if coords is None else coords.to(dev))
            loss = bag_loss(out.logits, label, criterion.weight)
            if accum == 1:
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
            else:
                group_start = (pos // accum) * accum
                group_size = min(accum, n_bags - group_start)
                (loss / group_size).backward()
                if (pos + 1) % accum == 0 or pos + 1 == n_bags:
                    optimizer.step()
                    optimizer.zero_grad(set_to_none=True)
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
            "lr": epoch_lr,
        }
        if scheduler is not None and math.isfinite(val_loss):
            scheduler.step(val_loss)
            new_lr = float(optimizer.param_groups[0]["lr"])
            if new_lr != epoch_lr:
                log(f"lr {epoch_lr:.2e} -> {new_lr:.2e}")
        record["load_seconds"] = load_seconds
        record["epoch_seconds"] = time.perf_counter() - epoch_start
        history.append(record)
        value = record[config.selection_metric]
        value = (-math.inf if mode == "max" else math.inf) if value is None else float(value)
        last_value, last_val = value, (val_metrics, val_preds)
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
    if config.restore_best:
        model.load_state_dict(best_state)
    else:  # keep the last epoch's weights and report that epoch's values
        best_epoch, best_value, best_val = history[-1]["epoch"], last_value, last_val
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
    model: nn.Module,
    dataset: FeatureBagDataset,
    device: torch.device,
    class_names: list[str],
    criterion: nn.Module | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], float]:
    """Full-bag evaluation. Returns ``(metrics, per_slide_predictions, mean_loss)``.

    ``mean_loss`` uses ``criterion.weight`` (the training-fold class weights) as a weighted mean.
    """
    was_training = model.training
    model.eval()
    y_true: list[int] = []
    probs: list[list[float]] = []
    preds: list[dict[str, Any]] = []
    losses: list[float] = []
    loss_weights: list[float] = []
    weights = getattr(criterion, "weight", None)
    for i in range(len(dataset)):
        bag, coords, label, slide_id = dataset[i]
        out = model(bag.to(device), coords=None if coords is None else coords.to(device))
        p = torch.softmax(out.logits.float(), dim=0).cpu().numpy()
        if criterion is not None:
            losses.append(float(bag_loss(out.logits, int(label), weights)))
            loss_weights.append(1.0 if weights is None else float(weights[int(label)]))
        y_true.append(int(label))
        probs.append(p.tolist())
        pred = int(p.argmax())
        preds.append({
            "slide_id": slide_id,
            "true_index": int(label),
            "true_label": class_names[int(label)],
            "predicted_index": pred,
            "predicted_label": class_names[pred],
            "logits": [float(v) for v in out.logits.float().cpu().tolist()],
            "probabilities": {name: float(p[j]) for j, name in enumerate(class_names)},
            "patch_count": int(bag.shape[0]),
        })
    if was_training:
        model.train()
    metrics = classification_metrics(np.array(y_true), np.array(probs), class_names)
    # Weighted mean sum(w_i·l_i)/sum(w_i), i.e. full-batch nn.CrossEntropyLoss(weight=...).
    total_weight = float(np.sum(loss_weights)) if loss_weights else 0.0
    mean_loss = float(np.sum(losses)) / total_weight if total_weight > 0 else float("nan")
    return metrics, preds, mean_loss


def _fmt(v) -> str:
    return "n/a" if v is None else f"{v:.4f}"
