"""Slide-level classification metrics (NumPy only).

Undefined quantities are reported as ``None`` with a reason instead of being
silently replaced by 0 or 1:

* precision is undefined for a class that is never predicted;
* recall is undefined for a class with no true samples;
* one-vs-rest AUROC is undefined unless the evaluation set contains at least
  one positive and one negative sample for that class.

Macro averages are computed over the classes whose value is defined, and the
classes included are reported alongside.

Non-finite probabilities are refused with :class:`NonFiniteProbabilitiesError` (a
``ValueError`` subclass, so existing ``ValueError`` handlers keep working); the training seam
maps it to ``TrainingDivergedError`` (05-REVIEW WR-02).
"""

from __future__ import annotations

from typing import Any

import numpy as np


class NonFiniteProbabilitiesError(ValueError):
    """``y_prob`` holds NaN or infinity: the model diverged, the metrics are undefined."""


def classification_metrics(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    class_names: list[str],
) -> dict[str, Any]:
    """Compute accuracy, macro-F1, confusion matrix, per-class P/R/F1/AUROC/AP.

    Also reports balanced accuracy, Brier score and NLL (all additive keys).
    """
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

    if not np.isfinite(y_prob).all():
        raise NonFiniteProbabilitiesError("y_prob contains non-finite values (NaN/inf); refusing to compute metrics.")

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
        ap, ap_reason = average_precision((y_true == c).astype(np.int64), y_prob[:, c])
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
            "average_precision": ap,
            "average_precision_undefined_reason": ap_reason,
            "prevalence": support / n,
        })

    balanced, balanced_reason = balanced_accuracy(y_true, y_pred, num_classes)
    if np.isfinite(y_prob).all():
        brier, _ = brier_score(y_true, y_prob)
        nll, _ = negative_log_likelihood(y_true, y_prob)
        prob_reason = None
    else:
        brier, nll, prob_reason = None, None, "non-finite probabilities"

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
        "balanced_accuracy": balanced,
        "balanced_accuracy_undefined_reason": balanced_reason,
        "brier": brier,
        "nll": nll,
        "brier_nll_undefined_reason": prob_reason,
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


def balanced_accuracy(
    y_true: np.ndarray | list[int],
    y_pred: np.ndarray | list[int],
    num_classes: int,
) -> tuple[float | None, str | None]:
    """Mean per-class recall over classes ``0..num_classes-1``.

    Undefined (``None`` plus a reason) for an empty set or when any class has
    no true sample: a missing class is never counted as recall 0 or 1.
    """
    y_true = np.asarray(y_true, dtype=np.int64)
    y_pred = np.asarray(y_pred, dtype=np.int64)
    if y_true.shape[0] == 0:
        return None, "no samples"
    if y_true.shape != y_pred.shape:
        raise ValueError(f"y_pred must have shape {y_true.shape}, got {y_pred.shape}.")
    recalls: list[float] = []
    for c in range(num_classes):
        mask = y_true == c
        support = int(mask.sum())
        if support == 0:
            return None, f"class {c} absent from y_true"
        recalls.append(float((y_pred[mask] == c).sum() / support))
    return float(np.mean(recalls)), None


def average_precision(
    y_binary: np.ndarray | list[int],
    scores: np.ndarray | list[float],
) -> tuple[float | None, str | None]:
    """Step-wise average precision ``sum_t (R_t - R_{t-1}) * P_t`` (no interpolation).

    Tied scores form a single threshold. Undefined (``None`` plus a reason)
    for an empty set or when there is no positive sample.
    """
    y_binary = np.asarray(y_binary, dtype=np.int64)
    scores = np.asarray(scores, dtype=np.float64)
    n = int(y_binary.shape[0])
    if n == 0:
        return None, "no samples"
    if scores.shape != y_binary.shape:
        raise ValueError(f"scores must have shape {y_binary.shape}, got {scores.shape}.")
    n_pos = int(y_binary.sum())
    if n_pos == 0:
        return None, "no positive samples"
    order = np.argsort(-scores, kind="mergesort")
    sorted_scores = scores[order]
    tp_cum = np.cumsum(y_binary[order])
    # last index of every group of tied scores = one threshold each
    ends = np.r_[np.flatnonzero(np.diff(sorted_scores) != 0), n - 1]
    tp = tp_cum[ends].astype(np.float64)
    precision = tp / (ends + 1)
    recall = tp / n_pos
    delta_recall = np.diff(np.r_[0.0, recall])
    return float((delta_recall * precision).sum()), None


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


def _prepare_probs(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Validate ``(y_true, y_prob)``; the third item is True for an empty set."""
    y = np.asarray(y_true, dtype=np.int64)
    p = np.asarray(y_prob, dtype=np.float64)
    n = int(y.shape[0]) if y.ndim else 0
    if n == 0 and p.size == 0:
        return np.zeros(0, dtype=np.int64), np.zeros((0, 1), dtype=np.float64), True
    if y.ndim != 1:
        raise ValueError(f"y_true must be 1-D, got shape {y.shape}.")
    if p.ndim != 2 or p.shape[0] != n or p.shape[1] < 1:
        raise ValueError(f"y_prob must have shape ({n}, num_classes), got {p.shape}.")
    if not np.isfinite(p).all():
        raise ValueError("y_prob contains non-finite values.")
    if y.min() < 0 or y.max() >= p.shape[1]:
        raise ValueError("y_true contains labels outside [0, num_classes).")
    return y, p, False


def brier_score(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    *,
    scale_by_half: bool | None = None,
) -> tuple[float | None, str | None]:
    """Mean over samples of ``sum_c (p_c - 1[y = c])**2``.

    ``scale_by_half=None`` halves the score only when there are two classes, so
    the binary Brier score is the familiar mean ``(p - y)**2`` in ``[0, 1]``;
    the multi-class score is the unscaled sum form. Pass ``True``/``False`` to
    force either convention. Returns ``(None, "no samples")`` for an empty set.
    """
    y, p, empty = _prepare_probs(y_true, y_prob)
    if empty:
        return None, "no samples"
    n, num_classes = p.shape
    onehot = np.zeros_like(p)
    onehot[np.arange(n), y] = 1.0
    per_sample = ((p - onehot) ** 2).sum(axis=1)
    halve = (num_classes == 2) if scale_by_half is None else bool(scale_by_half)
    if halve:
        per_sample = per_sample / 2.0
    return float(per_sample.mean()), None


def negative_log_likelihood(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    *,
    eps: float = 1e-15,
) -> tuple[float | None, str | None]:
    """Mean ``-log(clip(p_true, eps, 1))``; finite even for a zero probability."""
    y, p, empty = _prepare_probs(y_true, y_prob)
    if empty:
        return None, "no samples"
    p_true = np.clip(p[np.arange(p.shape[0]), y], eps, 1.0)
    return float(-np.log(p_true).mean()), None


def nll_from_logits(
    y_true: np.ndarray | list[int],
    logits: np.ndarray | list[list[float]],
    temperature: float = 1.0,
) -> tuple[float | None, str | None]:
    """Mean NLL of ``softmax(logits / temperature)`` via a stable log-softmax.

    Large logits (e.g. +-1000) stay finite. ``temperature`` must be a finite
    number greater than zero. Returns ``(None, "no samples")`` for an empty set.
    """
    from scipy.special import log_softmax

    t = float(temperature)
    if not np.isfinite(t) or t <= 0.0:
        raise ValueError(f"temperature must be a finite number > 0, got {temperature!r}.")
    y = np.asarray(y_true, dtype=np.int64)
    z = np.asarray(logits, dtype=np.float64)
    n = int(y.shape[0]) if y.ndim else 0
    if n == 0 and z.size == 0:
        return None, "no samples"
    if y.ndim != 1 or z.ndim != 2 or z.shape[0] != n or z.shape[1] < 1:
        raise ValueError(f"logits must have shape ({n}, num_classes), got {z.shape}.")
    if not np.isfinite(z).all():
        raise ValueError("logits contain non-finite values.")
    if y.min() < 0 or y.max() >= z.shape[1]:
        raise ValueError("y_true contains labels outside [0, num_classes).")
    log_p = log_softmax(z / t, axis=1)
    return float(-log_p[np.arange(n), y].mean()), None
