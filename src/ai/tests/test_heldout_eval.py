"""Held-out aggregation (16-05): hand-computed metrics, shared patient-cluster bootstrap, honest nulls.

Everything is synthetic: these tests verify arithmetic and the delegation to the Phase 5 owners, never model
quality. No real slide, patient or checkpoint is touched.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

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


# --------------------------------------------------------------------------------------
# Task 2: the full D-16 metric set, Wilson intervals, undefined values, auxiliary members
# --------------------------------------------------------------------------------------

ECE_BINS = {"equal_mass": 5, "equal_width": 10}


def _full(rows, *, B=60, seed=3, temperature=None, positive_class="LUSC"):
    indices = heldout.shared_bootstrap_indices(rows, B=B, seed=seed)
    return heldout.heldout_metrics(
        rows,
        CLASSES,
        indices=indices,
        wilson_alpha=0.05,
        ece_bins=ECE_BINS,
        temperature=temperature,
        positive_class=positive_class,
    )


def _walk_metric_dicts(node, path=""):
    """Yield (path, dict) for every ``{value, ci95, ...}`` metric dict in a result tree."""
    if isinstance(node, dict):
        if "value" in node and "ci_method" in node:
            yield path, node
        for key, child in node.items():
            yield from _walk_metric_dicts(child, f"{path}/{key}")


def test_heldout_metrics_full_set_hand_computed_toy():
    result = _full(_toy_rows(), temperature=1.7)

    assert result["accuracy"]["value"] == 4 / 6  # unrounded float64, not a rounded literal
    assert result["balanced_accuracy"]["value"] == pytest.approx(2 / 3, abs=1e-12)
    assert result["macro_f1"]["value"] == pytest.approx(2 / 3, abs=1e-12)
    for name in CLASSES:  # confusion [[2, 1], [1, 2]] gives 2/3 everywhere
        per_class = result["per_class"][name]
        assert per_class["support"] == 3
        assert per_class["precision"]["value"] == pytest.approx(2 / 3, abs=1e-12)
        assert per_class["recall"]["value"] == pytest.approx(2 / 3, abs=1e-12)
        assert per_class["f1"]["value"] == pytest.approx(2 / 3, abs=1e-12)
    assert result["confusion_matrix"]["matrix"] == [[2, 1], [1, 2]]
    assert result["confusion_matrix"]["axes"] == "rows=true class, columns=predicted class"

    # step-wise average precision: LUSC positives rank 1, 2, 5 -> (1 + 1 + 3/5) / 3; LUAD ranks 1, 3, 4
    assert result["pr_auc"]["LUSC"]["value"] == pytest.approx((1 + 1 + 3 / 5) / 3, abs=1e-12)
    assert result["pr_auc"]["LUAD"]["value"] == pytest.approx((1 + 2 / 3 + 3 / 4) / 3, abs=1e-12)

    assert result["brier"]["value"] == pytest.approx(
        np.mean([0.1**2, 0.4**2, 0.7**2, 0.65**2, 0.2**2, 0.1**2]), abs=1e-12
    )
    assert result["nll"]["value"] == pytest.approx(
        -np.mean([math.log(p) for p in (0.9, 0.6, 0.3, 0.35, 0.8, 0.9)]), abs=1e-12
    )
    # equal-mass 5 bins of 6 samples (sizes 2, 1, 1, 1, 1) and equal-width 10 bins, by hand
    assert result["ece_em5"]["value"] == pytest.approx((2 * 0.125 + 0.7 + 0.2 + 0.1 + 0.1) / 6, abs=1e-12)
    assert result["ece_ew10"]["value"] == pytest.approx((0.4 + 2 * 0.675 + 0.2 + 2 * 0.1) / 6, abs=1e-12)

    for path, metric in _walk_metric_dicts(result):
        assert metric["n_patients"] == 6 and metric["n_slides"] == 6, path
        assert metric["ci_method"] == "patient-cluster stratified bootstrap, B=60, percentile", path
    assert result["temperature"] == 1.7  # recorded, never fitted
    assert result["wilson_alpha"] == 0.05 and result["ece_bins"] == ECE_BINS


def test_auc_symmetric_and_pr_auc_per_positive_class_with_prevalence():
    specs = [  # 5 LUAD, 3 LUSC: prevalence 5/8 and 3/8
        ("pat_01", 0, 0.05), ("pat_02", 0, 0.25), ("pat_03", 0, 0.45), ("pat_04", 0, 0.60),
        ("pat_05", 0, 0.15), ("pat_06", 1, 0.55), ("pat_07", 1, 0.85), ("pat_08", 1, 0.35),
    ]
    rows = [_row("m0", key, t, p) for key, t, p in specs]
    as_lusc = _full(rows, positive_class="LUSC")
    as_luad = _full(rows, positive_class="LUAD")

    assert as_lusc["roc_auc"]["value"] == pytest.approx(as_luad["roc_auc"]["value"], abs=1e-12)
    assert as_lusc["roc_auc"]["ci95"] == pytest.approx(as_luad["roc_auc"]["ci95"], abs=1e-12)
    assert as_lusc["positive_class"] == "LUSC" and as_luad["positive_class"] == "LUAD"
    for result in (as_lusc, as_luad):
        assert result["pr_auc"]["LUAD"]["prevalence"] == pytest.approx(5 / 8, abs=1e-12)
        assert result["pr_auc"]["LUSC"]["prevalence"] == pytest.approx(3 / 8, abs=1e-12)
        assert result["pr_auc"]["LUAD"]["value"] != result["pr_auc"]["LUSC"]["value"]


def test_wilson_interval_reference_27_of_30():
    rows = []
    for i in range(30):
        true_index = i % 2
        wrong = i in (0, 5, 11)  # 27 correct of 30
        correct_p = 0.9 if true_index == 1 else 0.1
        p = 1.0 - correct_p if wrong else correct_p
        rows.append(_row("m0", f"pat_{i:02d}", true_index, p + 0.001 * i))
    result = _full(rows)

    accuracy = result["accuracy"]
    assert accuracy["value"] == 27 / 30
    assert accuracy["wilson95"] == pytest.approx([0.744, 0.965], abs=1e-3)
    for name in CLASSES:
        recall = result["per_class"][name]["recall"]
        assert recall["wilson95"] is not None and recall["wilson95"][0] < recall["value"] < recall["wilson95"][1]
    assert "wilson95" not in result["roc_auc"]


def test_metrics_invariant_to_row_order():
    rows = _toy_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=40, seed=9)
    kwargs = {"indices": indices, "wilson_alpha": 0.05, "ece_bins": ECE_BINS, "temperature": None}
    base = heldout.heldout_metrics(rows, CLASSES, **kwargs)
    rng = np.random.default_rng(0)
    for _ in range(5):
        shuffled = [rows[i] for i in rng.permutation(len(rows))]
        assert heldout.heldout_metrics(shuffled, CLASSES, **kwargs) == base
        again = heldout.shared_bootstrap_indices(shuffled, B=40, seed=9)
        assert all(np.array_equal(a, b) for a, b in zip(indices, again, strict=True))


def test_undefined_values_are_null_with_reason_and_json_safe():
    single = [_row("m0", f"pat_{i}", 0, 0.1 + 0.05 * i) for i in range(5)]  # LUAD only
    result = _full(single)

    assert result["roc_auc"]["value"] is None
    assert result["roc_auc"]["ci95"] is None
    assert result["roc_auc"]["reason"] == binary_auroc(np.zeros(5), np.zeros(5))[1] == "no positive samples"
    json.dumps(result, allow_nan=False)  # raises on NaN or Infinity
    undefined = [(path, m) for path, m in _walk_metric_dicts(result) if m["value"] is None]
    assert undefined, "a single-class set must produce undefined values"
    for path, metric in undefined:
        assert metric["ci95"] is None and metric["reason"], path
    assert result["per_class"]["LUSC"]["recall"]["value"] is None
    assert result["per_class"]["LUSC"]["recall"]["wilson95"] is None
    assert result["per_class"]["LUSC"]["precision"]["value"] is None
    assert result["balanced_accuracy"]["value"] is None
    for path, metric in _walk_metric_dicts(result):
        if metric["value"] is not None:
            assert math.isfinite(metric["value"]), path

    # a replicate-level undefined value is counted and explained, not dropped silently
    rows = [_row("m0", key, t, p) for key, t, p in TOY]
    rows[0] = _row("m0", "pat_a", 0, 0.9)  # the only LUSC prediction is a false positive
    rows[3] = _row("m0", "pat_d", 1, 0.2)
    rows[4] = _row("m0", "pat_e", 1, 0.3)
    rows[5] = _row("m0", "pat_f", 1, 0.4)
    rows[2] = _row("m0", "pat_c", 0, 0.1)
    rows[1] = _row("m0", "pat_b", 0, 0.2)
    sparse = _full(rows, B=100, seed=2)
    precision = sparse["per_class"]["LUSC"]["precision"]
    assert precision["value"] == 0.0 and precision["undefined_resamples"] > 0
    assert precision["reason"] == f"{precision['undefined_resamples']} of 100 resamples undefined"
    json.dumps(sparse, allow_nan=False)


def test_aux_metrics_roc_auc_and_accuracy_only_labelled():
    rows = _toy_rows("aux_fold0")
    indices = heldout.shared_bootstrap_indices(rows, B=30, seed=4)
    aux = heldout.aux_metrics(rows, CLASSES, indices=indices)

    assert set(aux) == {"roc_auc", "accuracy", "label"}
    assert aux["label"] == heldout.AUX_LABEL == "auxiliary model; not an estimate of any deployed model"
    assert aux["roc_auc"]["value"] == pytest.approx(7 / 9, abs=1e-12)
    assert aux["accuracy"]["value"] == 4 / 6


def test_temperature_is_recorded_not_fitted_and_bca_is_omitted_with_reason():
    result = _full(_toy_rows(), temperature=2.0)
    assert result["temperature"] == 2.0
    assert result["bca"] == {"value": None, "ci95": None, "reason": "not provided by wsi_ai.evaluation.stats"}
    assert not hasattr(heldout, "fit_temperature")
    source = Path(heldout.__file__).read_text(encoding="utf-8")
    assert "fit_temperature(" not in source and "import fit_temperature" not in source


# --------------------------------------------------------------------------------------
# 16-12 Task 1: calibration on the test with the checkpoint temperature, never fitted (D-17)
# --------------------------------------------------------------------------------------


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def test_calibration_applies_checkpoint_temperature_and_never_fits(monkeypatch):
    from wsi_ai.evaluation import calibration as calibration_module

    def refuse(*args, **kwargs):
        raise AssertionError("the held-out test must never fit a temperature")

    monkeypatch.setattr(calibration_module, "fit_temperature", refuse)

    rows = _toy_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=80, seed=21)
    result = heldout.calibration_on_test(rows, 2.0, ece_bins=ECE_BINS, indices=indices)

    # the toy logits are [0, logit(p)], so after T = 2 the LUSC probability is sigmoid(logit / 2)
    after_lusc = [_sigmoid(math.log(p / (1 - p)) / 2.0) for _, _, p in TOY]
    truth = [t for _, t, _ in TOY]
    brier_after = np.mean([(q - y) ** 2 for q, y in zip(after_lusc, truth, strict=True)])
    nll_after = -np.mean([math.log(q if y == 1 else 1 - q) for q, y in zip(after_lusc, truth, strict=True)])
    brier_before = np.mean([0.1**2, 0.4**2, 0.7**2, 0.65**2, 0.2**2, 0.1**2])
    assert result["brier"]["after_t"]["value"] == pytest.approx(brier_after, abs=1e-12)
    assert result["nll"]["after_t"]["value"] == pytest.approx(nll_after, abs=1e-12)
    assert result["brier"]["before_t"]["value"] == pytest.approx(brier_before, abs=1e-12)
    assert result["brier"]["after_t"]["value"] != result["brier"]["before_t"]["value"]
    assert result["temperature"] == 2.0 and result["argmax_unchanged"] is True
    assert result["headline_note"] == "Brier is the headline; ECE at n≈30 is noisy and biased upward"

    # before-T is the member's own softmax: same value and same shared-index interval as heldout_metrics
    own = heldout.heldout_metrics(rows, CLASSES, indices=indices, ece_bins=ECE_BINS)
    for name in ("brier", "nll", "ece_em5", "ece_ew10"):
        before = result[name]["before_t"]
        assert before["value"] == pytest.approx(own[name]["value"], abs=1e-12), name
        assert before["ci95"] == pytest.approx(own[name]["ci95"], abs=1e-12), name
        after = result[name]["after_t"]
        assert after["ci95"] is not None and after["ci95"][0] <= after["ci95"][1], name
        assert after["ci_method"] == before["ci_method"]
        assert after["n_patients"] == 6 and after["n_slides"] == 6

    # reliability bins {count, mean_confidence, accuracy} before and after, both over all six slides
    for key in ("ece_em5", "ece_ew10"):
        for stage in ("before_t", "after_t"):
            bins = result["reliability"][key][stage]
            assert sum(b["count"] for b in bins) == 6
            assert all({"count", "mean_confidence", "accuracy"} <= set(b) for b in bins)
    json.dumps(result, allow_nan=False)

    # the member's own predictions are unchanged by T: the argmax of before and after agree row by row
    assert heldout.heldout_metrics(rows, CLASSES, indices=indices, temperature=2.0)["accuracy"]["value"] == 4 / 6


def test_missing_temperature_gives_null_after_with_reason():
    rows = _toy_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=40, seed=2)
    result = heldout.calibration_on_test(rows, None, ece_bins=ECE_BINS, indices=indices)

    assert result["temperature"] is None
    for name in ("brier", "nll", "ece_em5", "ece_ew10"):
        after = result[name]["after_t"]
        assert after["value"] is None and after["ci95"] is None
        assert after["reason"] == "no temperature in checkpoint"
        assert result[name]["before_t"]["value"] is not None
    assert result["reliability"]["ece_em5"]["after_t"] is None
    assert result["reliability"]["ece_ew10"]["after_t"] is None
    assert result["reliability"]["ece_em5"]["before_t"]
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_calibration_refuses_a_non_positive_or_non_finite_temperature(bad):
    rows = _toy_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=10, seed=1)
    with pytest.raises(ValueError, match="temperature"):
        heldout.calibration_on_test(rows, bad, ece_bins=ECE_BINS, indices=indices)
