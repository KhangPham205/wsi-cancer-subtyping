"""Slide-level classification metrics (NumPy only).

Undefined quantities are reported as ``None`` with a reason instead of being
silently replaced by 0 or 1:

* precision is undefined for a class that is never predicted;
* recall is undefined for a class with no true samples;
* one-vs-rest AUROC is undefined unless the evaluation set contains at least
  one positive and one negative sample for that class.

Macro averages are computed over the classes whose value is defined, and the
classes included are reported alongside.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def classification_metrics(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    class_names: list[str],
) -> dict[str, Any]:
    """Compute accuracy, macro-F1, confusion matrix, per-class P/R/F1/AUROC."""
    y_true = np.asarray(y_true, dtype=np.int64)
    y_prob = np.asarray(y_prob, dtype=np.float64)
    num_classes = len(class_names)
    n = int(y_true.shape[0])
    if y_prob.ndim != 2 or y_prob.shape != (n, num_classes):
        raise ValueError(f"y_prob must have shape ({n}, {num_classes}), got {y_prob.shape}.")
    if n and (y_true.min() < 0 or y_true.max() >= num_classes):
        raise ValueError("y_true contains labels outside [0, num_classes).")
    if n == 0:
        return {"n_samples": 0, "accuracy": None, "macro_f1": None, "note": "empty evaluation set"}

    y_pred = y_prob.argmax(axis=1)
    cm = confusion_matrix(y_true, y_pred, num_classes)

    per_class: list[dict[str, Any]] = []
    f1_values: list[float] = []
    f1_classes: list[str] = []
    auroc_values: list[float] = []
    auroc_classes: list[str] = []
    for c, name in enumerate(class_names):
        tp = int(cm[c, c])
        fp = int(cm[:, c].sum() - tp)
        fn = int(cm[c, :].sum() - tp)
        support = int(cm[c, :].sum())
        predicted = tp + fp
        precision = tp / predicted if predicted > 0 else None
        recall = tp / support if support > 0 else None
        if support == 0 and predicted == 0:
            f1 = None
        else:
            f1 = 2 * tp / (2 * tp + fp + fn)
            f1_values.append(f1)
            f1_classes.append(name)
        auroc, reason = binary_auroc((y_true == c).astype(np.int64), y_prob[:, c])
        if auroc is not None:
            auroc_values.append(auroc)
            auroc_classes.append(name)
        per_class.append({
            "class_name": name,
            "class_index": c,
            "support": support,
            "predicted": predicted,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "auroc": auroc,
            "auroc_undefined_reason": reason,
        })

    return {
        "n_samples": n,
        "accuracy": float((y_pred == y_true).mean()),
        "macro_f1": float(np.mean(f1_values)) if f1_values else None,
        "macro_f1_classes": f1_classes,
        "macro_auroc": float(np.mean(auroc_values)) if auroc_values else None,
        "macro_auroc_classes": auroc_classes,
        "confusion_matrix": cm.tolist(),
        "confusion_matrix_axes": "rows=true class, columns=predicted class",
        "class_names": list(class_names),
        "per_class": per_class,
    }


def confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray, num_classes: int) -> np.ndarray:
    cm = np.zeros((num_classes, num_classes), dtype=np.int64)
    np.add.at(cm, (np.asarray(y_true, dtype=np.int64), np.asarray(y_pred, dtype=np.int64)), 1)
    return cm


def binary_auroc(y_binary: np.ndarray, scores: np.ndarray) -> tuple[float | None, str | None]:
    """AUROC via the Mann-Whitney U statistic with average ranks for ties."""
    y_binary = np.asarray(y_binary, dtype=np.int64)
    scores = np.asarray(scores, dtype=np.float64)
    n_pos = int(y_binary.sum())
    n_neg = int(len(y_binary) - n_pos)
    if n_pos == 0:
        return None, "no positive samples"
    if n_neg == 0:
        return None, "no negative samples"
    ranks = _average_ranks(scores)
    rank_sum_pos = float(ranks[y_binary == 1].sum())
    u = rank_sum_pos - n_pos * (n_pos + 1) / 2.0
    return u / (n_pos * n_neg), None


def _average_ranks(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    ranks = np.empty(len(values), dtype=np.float64)
    i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and sorted_vals[j + 1] == sorted_vals[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0  # 1-based average rank
        i = j + 1
    return ranks
