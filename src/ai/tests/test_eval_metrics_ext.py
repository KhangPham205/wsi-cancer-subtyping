"""Metric additions pinned to hand values (D-32).

Functions are reached through the module so a missing function fails only the
tests that need it. Everything is synthetic arithmetic, not model quality.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy.special import softmax
from wsi_ai.evaluation import metrics as M

# classification_metrics keys that existed before plan 05-12 (must all remain).
PRE_PLAN_TOP_KEYS = {
    "n_samples", "accuracy", "macro_f1", "macro_f1_classes", "macro_auroc",
    "macro_auroc_classes", "confusion_matrix", "confusion_matrix_axes",
    "class_names", "per_class",
}
PRE_PLAN_PER_CLASS_KEYS = {
    "class_name", "class_index", "support", "predicted", "precision", "recall",
    "f1", "auroc", "auroc_undefined_reason",
}


def test_balanced_accuracy_hand():
    value, reason = M.balanced_accuracy([0, 0, 0, 1], [0, 0, 1, 1], 2)
    assert reason is None
    assert value == pytest.approx(0.833333, abs=1e-6)
    missing, why = M.balanced_accuracy([0, 0, 0, 0], [0, 0, 1, 1], 2)
    assert missing is None
    assert "class 1 absent from y_true" in why


def test_average_precision_stepwise_hand():
    ap, reason = M.average_precision([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1])
    assert reason is None
    assert ap == pytest.approx(0.833333, abs=1e-6)
    ap2, _ = M.average_precision([0, 1, 1, 0, 1], [0.1, 0.4, 0.35, 0.8, 0.9])
    assert ap2 == pytest.approx(0.805556, abs=1e-6)


def test_average_precision_ties_grouped():
    ap, reason = M.average_precision([1, 0], [0.5, 0.5])
    assert reason is None
    assert ap == pytest.approx(0.5)
    none, why = M.average_precision([0, 0, 0], [0.1, 0.2, 0.3])
    assert none is None and why == "no positive samples"


def test_brier_binary_and_multiclass():
    binary, _ = M.brier_score([0, 1], [[0.8, 0.2], [0.3, 0.7]])
    assert binary == pytest.approx(0.065)
    multi, _ = M.brier_score([0, 2], [[0.7, 0.2, 0.1], [0.1, 0.3, 0.6]])
    assert multi == pytest.approx(0.2)
    unhalved, _ = M.brier_score([0, 1], [[0.8, 0.2], [0.3, 0.7]], scale_by_half=False)
    assert unhalved == pytest.approx(0.13)


def test_nll_hand_and_clipping():
    value, _ = M.negative_log_likelihood([0, 1], [[0.8, 0.2], [0.4, 0.6]])
    assert value == pytest.approx(0.366985, abs=1e-6)
    clipped, _ = M.negative_log_likelihood([0], [[0.0, 1.0]])
    assert np.isfinite(clipped) and clipped > 0.0


def test_nll_from_logits_matches_probs():
    rng = np.random.default_rng(3)
    z = rng.normal(0.0, 2.0, (40, 3))
    y = rng.integers(0, 3, 40)
    a, _ = M.nll_from_logits(y, z, 1.0)
    b, _ = M.negative_log_likelihood(y, softmax(z, axis=1))
    assert a == pytest.approx(b, abs=1e-12)
    big, _ = M.nll_from_logits([0, 1], [[1000.0, -1000.0], [-1000.0, 1000.0]], 1.0)
    assert np.isfinite(big)


def test_classification_metrics_additive_keys():
    y = np.array([0, 1, 2, 1, 0, 2])
    prob = np.array([
        [0.7, 0.2, 0.1], [0.2, 0.6, 0.2], [0.1, 0.2, 0.7],
        [0.3, 0.4, 0.3], [0.5, 0.3, 0.2], [0.2, 0.5, 0.3],
    ])
    m = M.classification_metrics(y, prob, ["a", "b", "c"])
    assert PRE_PLAN_TOP_KEYS <= set(m)
    for entry in m["per_class"]:
        assert PRE_PLAN_PER_CLASS_KEYS <= set(entry)
    # unchanged values
    assert m["accuracy"] == pytest.approx(5 / 6)
    assert m["confusion_matrix"] == [[2, 0, 0], [0, 2, 0], [0, 1, 1]]
    # additive keys
    assert m["balanced_accuracy"] == pytest.approx((1.0 + 1.0 + 0.5) / 3)
    assert m["brier"] == pytest.approx(M.brier_score(y, prob)[0])
    assert m["nll"] == pytest.approx(M.negative_log_likelihood(y, prob)[0])
    for entry in m["per_class"]:
        assert "average_precision" in entry and "prevalence" in entry
        assert entry["prevalence"] == pytest.approx(entry["support"] / 6)
    assert m["per_class"][0]["average_precision"] == pytest.approx(
        M.average_precision((y == 0).astype(int), prob[:, 0])[0]
    )


def test_classification_metrics_absent_class_reports_reason():
    y = np.array([0, 0, 1, 1])
    prob = np.array([[0.9, 0.1, 0.0], [0.6, 0.4, 0.0], [0.2, 0.8, 0.0], [0.3, 0.7, 0.0]])
    m = M.classification_metrics(y, prob, ["a", "b", "c"])
    assert m["balanced_accuracy"] is None
    assert "class 2 absent from y_true" in m["balanced_accuracy_undefined_reason"]
    absent = m["per_class"][2]
    assert absent["average_precision"] is None
    assert absent["average_precision_undefined_reason"] == "no positive samples"
    assert absent["prevalence"] == 0.0


def test_undefined_returns_none_with_reason():
    empty_p = np.zeros((0, 2))
    empty_y = np.zeros(0, dtype=np.int64)
    results = [
        M.balanced_accuracy(empty_y, empty_y, 2),
        M.average_precision(empty_y, np.zeros(0)),
        M.brier_score(empty_y, empty_p),
        M.negative_log_likelihood(empty_y, empty_p),
        M.nll_from_logits(empty_y, empty_p, 1.0),
    ]
    for value, reason in results:
        assert value is None
        assert isinstance(reason, str) and reason


def test_classification_metrics_rejects_non_finite_probs():
    y_true = np.array([0, 1])
    y_prob = np.array([[0.5, 0.5], [np.nan, 0.5]])
    with pytest.raises(ValueError, match="non-finite"):
        M.classification_metrics(y_true, y_prob, ["a", "b"])
