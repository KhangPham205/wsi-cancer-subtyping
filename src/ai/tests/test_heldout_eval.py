"""Held-out aggregation (16-05): hand-computed metrics, shared patient-cluster bootstrap, honest nulls.

Everything is synthetic: these tests verify arithmetic and the delegation to the Phase 5 owners, never model
quality. No real slide, patient or checkpoint is touched.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest
from wsi_ai.evaluation import heldout, stats
from wsi_ai.evaluation.metrics import binary_auroc

CLASSES = ["LUAD", "LUSC"]


def _row(member: str, key: str, true_index: int, p_lusc: float, *, slide: str | None = None) -> dict:
    """One synthetic prediction row; logits are the log-odds of ``p_lusc`` so softmax(logits) == probabilities."""
    logit = math.log(p_lusc / (1.0 - p_lusc))
    return {
        "member_id": member,
        "variant_id": member,
        "model_id": f"model_{member}",
        "weights_sha256_prefix": "0" * 12,
        "slide_id": slide or f"slide_{key}",
        "patient_key": key,
        "site_id": "site_00",
        "true_index": true_index,
        "true_label": CLASSES[true_index],
        "logits": [0.0, logit],
        "probabilities": {"LUAD": 1.0 - p_lusc, "LUSC": p_lusc},
        "temperature": None,
        "calibrated_probabilities": None,
        "predicted_label": CLASSES[int(p_lusc > 0.5)],
        "patch_count": 10,
        "bag_feature_key": "bag_x",
    }


# Three LUAD (true_index 0) and three LUSC (1) patients. Positives 0.35, 0.8, 0.9 against negatives
# 0.1, 0.4, 0.7: the pairs with positive > negative are 1 + 3 + 3 = 7 of 9, so AUC = 7/9.
TOY = [
    ("pat_a", 0, 0.10),
    ("pat_b", 0, 0.40),
    ("pat_c", 0, 0.70),
    ("pat_d", 1, 0.35),
    ("pat_e", 1, 0.80),
    ("pat_f", 1, 0.90),
]


def _toy_rows(member: str = "m0", order: list[int] | None = None) -> list[dict]:
    rows = [_row(member, key, t, p) for key, t, p in TOY]
    return [rows[i] for i in order] if order is not None else rows


def test_heldout_metrics_match_hand_computed_toy():
    rows = _toy_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=200, seed=11)
    result = heldout.heldout_metrics(rows, CLASSES, indices=indices)

    auc = result["roc_auc"]
    assert auc["value"] == pytest.approx(7.0 / 9.0, abs=1e-12)
    assert auc["n_patients"] == 6 and auc["n_slides"] == 6
    assert auc["ci_method"] == "patient-cluster stratified bootstrap, B=200, percentile"
    assert auc["ci95"] is not None and 0.0 <= auc["ci95"][0] <= auc["value"] <= auc["ci95"][1] <= 1.0

    # the interval is the Phase 5 percentile interval of the same statistic on the same replicates
    ordered = sorted(rows, key=lambda r: r["patient_key"])
    y = np.asarray([r["true_index"] for r in ordered])
    score = np.asarray([r["probabilities"]["LUSC"] for r in ordered])
    reference = stats.cluster_bootstrap(
        lambda idx: binary_auroc(y[idx], score[idx])[0],
        [r["patient_key"] for r in ordered],
        strata=y.tolist(),
        n_boot=200,
        seed=11,
    )
    assert auc["ci95"] == pytest.approx([reference.ci_low, reference.ci_high], abs=1e-12)
    assert auc["undefined_resamples"] == reference.n_undefined == 0

    # reproducible with the seed; the point value does not depend on it
    again = heldout.heldout_metrics(
        rows, CLASSES, indices=heldout.shared_bootstrap_indices(rows, B=200, seed=11)
    )
    assert again == result
    other = heldout.heldout_metrics(
        rows, CLASSES, indices=heldout.shared_bootstrap_indices(rows, B=200, seed=12)
    )
    assert other["roc_auc"]["value"] == auc["value"]


def test_bootstrap_indices_shared_across_members_and_seeded():
    order_a = [0, 1, 2, 3, 4, 5]
    order_b = [5, 3, 1, 4, 0, 2]
    member_a = _toy_rows("m_a", order_a)
    member_b = [_row("m_b", key, t, min(0.95, p + 0.02)) for key, t, p in TOY]
    member_b = [member_b[i] for i in order_b]

    idx_a = heldout.shared_bootstrap_indices(member_a, B=50, seed=7)
    idx_b = heldout.shared_bootstrap_indices(member_b, B=50, seed=7)
    assert len(idx_a) == len(idx_b) == 50
    for a, b in zip(idx_a, idx_b, strict=True):
        assert np.array_equal(a, b)

    idx_c = heldout.shared_bootstrap_indices(member_a, B=50, seed=8)
    assert any(not np.array_equal(a, c) for a, c in zip(idx_a, idx_c, strict=True))


def test_cluster_bootstrap_delegates_to_stats_keeps_patients_together_and_both_classes(monkeypatch):
    calls: list[dict] = []
    real = stats.cluster_bootstrap_indices

    def spy(clusters, **kwargs):
        calls.append({"clusters": list(clusters), **kwargs})
        return real(clusters, **kwargs)

    monkeypatch.setattr(stats, "cluster_bootstrap_indices", spy)
    rows = _toy_rows(order=[4, 1, 5, 0, 3, 2])
    indices = heldout.shared_bootstrap_indices(rows, B=100, seed=5)

    assert len(calls) == 1
    assert calls[0]["clusters"] == sorted(r["patient_key"] for r in rows)
    assert calls[0]["strata"] == [0, 0, 0, 1, 1, 1]
    assert calls[0]["n_boot"] == 100 and calls[0]["seed"] == 5

    y = np.asarray([0, 0, 0, 1, 1, 1])
    assert len(indices) == 100
    for rep in indices:
        assert len(rep) == 6  # whole patients: one slide each, six patients drawn
        assert set(y[rep].tolist()) == {0, 1}  # both classes in every replicate

    # scoring consumes the given indices and never resamples on its own
    heldout.heldout_metrics(rows, CLASSES, indices=indices)
    assert len(calls) == 1

    # a second slide of the same patient is refused instead of inflating the precision
    doubled = [*rows, _row("m0", "pat_a", 0, 0.2, slide="slide_second")]
    with pytest.raises(ValueError, match="one slide per patient"):
        heldout.shared_bootstrap_indices(doubled, B=10, seed=1)
    with pytest.raises(ValueError, match="one slide per patient"):
        heldout.heldout_metrics(doubled, CLASSES, indices=indices)


def test_heldout_module_is_torch_free():
    code = "import sys, wsi_ai.evaluation.heldout; assert 'torch' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_load_predictions_roundtrip_and_empty_file(tmp_path):
    path = tmp_path / "predictions.jsonl"
    rows = _toy_rows()
    path.write_text("\n".join(json.dumps({"schema": heldout.HELDOUT_PREDICTION_SCHEMA, **r}) for r in rows) + "\n")
    loaded = heldout.load_predictions(path)
    assert len(loaded) == 6 and loaded[0]["patient_key"] == "pat_a"

    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    with pytest.raises(ValueError, match="no prediction rows"):
        heldout.load_predictions(empty)

    wrong = tmp_path / "wrong.jsonl"
    wrong.write_text(json.dumps({"schema": "heldout-prediction/9.9", **rows[0]}) + "\n")
    with pytest.raises(ValueError, match="schema"):
        heldout.load_predictions(wrong)

    partial = tmp_path / "partial.jsonl"
    partial.write_text(json.dumps({k: v for k, v in rows[0].items() if k != "logits"}) + "\n")
    with pytest.raises(ValueError, match="missing required keys"):
        heldout.load_predictions(partial)

    nan_file = tmp_path / "nan.jsonl"
    nan_file.write_text(json.dumps({**rows[0], "logits": [0.0, float("nan")]}) + "\n")
    with pytest.raises(ValueError, match="non-finite"):
        heldout.load_predictions(nan_file)
