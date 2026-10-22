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

from wsi_ai.evaluation import heldout, stats, wording
from wsi_ai.evaluation.cv_analysis import MODEL_SELECTION_LABEL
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


# --------------------------------------------------------------------------------------
# 16-12 Task 2: strata, descriptive paired comparisons, CV versus test (D-19, D-20, D-21)
# --------------------------------------------------------------------------------------

def _metadata(levels: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """``{slide_id: {site_id, scanner_id, ...}}`` as ``bias.load_acquisition_metadata`` returns it."""
    return {f"slide_{key}": dict(values) for key, values in levels.items()}


def test_strata_single_class_auc_undefined_with_reason():
    specs = [  # site S1 holds LUAD slides only; S2 mixes; S3 holds one slide
        ("pat_01", 0, 0.20), ("pat_02", 0, 0.60), ("pat_03", 0, 0.30),
        ("pat_04", 1, 0.80), ("pat_05", 1, 0.40), ("pat_06", 0, 0.10),
        ("pat_07", 1, 0.90),
    ]
    rows = [_row("m0", key, t, p) for key, t, p in specs]
    sites = {"pat_01": "S1", "pat_02": "S1", "pat_03": "S1", "pat_04": "S2", "pat_05": "S2", "pat_06": "S2",
             "pat_07": "S3"}
    metadata = _metadata(
        {key: {"site_id": site, "scanner_id": "scanner_a", "mag_class": "X_MAG40", "compression": "jpeg"}
         for key, site in sites.items()}
    )
    result = heldout.strata_metrics(
        rows, metadata, strata=["site_id", "scanner_id", "mag_class"], class_names=CLASSES
    )

    assert result["label"] == "descriptive; too small for inference"
    site = result["strata"]["site_id"]
    assert site["single_level"] is False and site["n_levels"] == 3

    s1 = site["levels"]["S1"]  # three LUAD slides, 0.60 is a wrong prediction
    assert s1["n"] == 3 and s1["class_counts"] == {"LUAD": 3, "LUSC": 0}
    assert s1["roc_auc"] is None and s1["roc_auc_reason"] == "single-class stratum"
    assert s1["accuracy"] == pytest.approx(2 / 3, abs=1e-12) and s1["n_correct"] == 2
    assert s1["accuracy_wilson95"] is not None
    assert s1["brier"] == pytest.approx(np.mean([0.2**2, 0.6**2, 0.3**2]), abs=1e-12)

    s2 = site["levels"]["S2"]  # LUSC 0.80, LUSC 0.40 (wrong), LUAD 0.10: both classes present
    assert s2["class_counts"] == {"LUAD": 1, "LUSC": 2}
    assert s2["roc_auc"] == pytest.approx(1.0, abs=1e-12)  # both positives (0.8, 0.4) rank above the one negative (0.1)
    assert s2["n_correct"] == 2 and s2["accuracy"] == pytest.approx(2 / 3, abs=1e-12)
    assert s2["roc_auc_reason"] is None

    s3 = site["levels"]["S3"]  # a one-slide level
    assert s3["n"] == 1 and s3["accuracy"] == 1.0 and s3["accuracy_wilson95"] is not None
    assert s3["roc_auc"] is None and s3["roc_auc_reason"] == "single-class stratum"

    scanner = result["strata"]["scanner_id"]
    assert scanner["single_level"] is True and scanner["n_levels"] == 1
    assert result["strata"]["mag_class"]["single_level"] is True
    json.dumps(result, allow_nan=False)


def _paired_rows(correct_a: list[bool], correct_b: list[bool], *, member_a="m_a", member_b="m_b"):
    """Rows of two members over the same patients; ``correct_x[i]`` says whether member x gets patient i right."""
    rows_a, rows_b = [], []
    for i, (ok_a, ok_b) in enumerate(zip(correct_a, correct_b, strict=True)):
        truth = i % 2
        for rows, member, ok in ((rows_a, member_a, ok_a), (rows_b, member_b, ok_b)):
            confident = 0.85 + 0.002 * i if truth == 1 else 0.15 - 0.002 * i
            p = confident if ok else 1.0 - confident
            rows.append(_row(member, f"pat_{i:02d}", truth, p))
    return rows_a, rows_b


def test_mcnemar_exact_six_discordant_one_direction(monkeypatch):
    calls: list[tuple[int, int]] = []
    real = stats.mcnemar_exact

    def spy(b, c):
        calls.append((b, c))
        return real(b, c)

    monkeypatch.setattr(stats, "mcnemar_exact", spy)
    correct_a = [True] * 12
    correct_b = [False] * 6 + [True] * 6  # a right and b wrong on six patients, never the other way
    rows_a, rows_b = _paired_rows(correct_a, correct_b)
    indices = heldout.shared_bootstrap_indices(rows_a, B=60, seed=4)

    result = heldout.paired_comparison(rows_a, rows_b, indices=indices, a="V4", b="V3")

    assert calls == [(6, 0)]  # delegated to the Phase 5 owner
    assert result["mcnemar"]["b"] == 6 and result["mcnemar"]["c"] == 0
    assert result["mcnemar"]["n_discordant"] == 6
    assert result["mcnemar"]["p_exact"] == 0.03125
    assert result["min_discordant_one_direction_for_p05"] == 6
    assert result["multiplicity"] == "none — descriptive"
    assert result["delta_accuracy"]["value"] == pytest.approx(0.5, abs=1e-12)
    assert result["a"] == "V4" and result["b"] == "V3" and result["n_patients"] == 12
    assert result["wording"]["code"] == "descriptive"
    assert real(5, 0).p_value == 0.0625  # five discordant pairs in one direction never reach 0.05


def test_paired_delta_auc_identical_models_is_zero():
    rows_a, _ = _paired_rows([True, False] * 6, [True, False] * 6)
    rows_b = [{**r, "member_id": "m_b", "variant_id": "m_b"} for r in rows_a]
    indices = heldout.shared_bootstrap_indices(rows_a, B=80, seed=8)

    result = heldout.paired_comparison(rows_a, rows_b, indices=indices, a="V1", b="V2")

    assert result["delta_auc"]["value"] == 0.0 and result["delta_auc"]["ci95"] == [0.0, 0.0]
    assert result["delta_accuracy"]["value"] == 0.0 and result["delta_balanced_accuracy"]["value"] == 0.0
    assert result["mcnemar"]["n_discordant"] == 0
    assert result["mcnemar"]["p_exact"] == stats.mcnemar_exact(0, 0).p_value is None
    assert result["mcnemar"]["reason"] == stats.mcnemar_exact(0, 0).reason
    assert result["wording"]["code"] == "descriptive"
    assert "+0.000" in result["wording"]["text"]
    json.dumps(result, allow_nan=False)


def test_paired_comparison_refuses_different_patients():
    rows_a, rows_b = _paired_rows([True] * 8, [True] * 8)
    renamed = [{**r, "patient_key": r["patient_key"] + "x"} for r in rows_b]
    indices = heldout.shared_bootstrap_indices(rows_a, B=10, seed=1)
    with pytest.raises(ValueError, match="same patients"):
        heldout.paired_comparison(rows_a, renamed, indices=indices, a="V1", b="V2")


def _variant_rows(quality: float, member: str) -> list[dict]:
    """Twelve patients; the larger ``quality`` is, the more LUSC patients score above the LUAD ones."""
    rows = []
    for i in range(12):
        truth = i % 2
        score = 0.5 + (0.4 * quality + 0.01 * i) * (1 if truth else -1)
        rows.append(_row(member, f"pat_{i:02d}", truth, min(0.97, max(0.03, score))))
    return rows


PHASE9_COMPARISONS = {
    "comparisons": [
        {"id": "H1", "a": "V4", "b": "V3", "family": "confirmatory",
         "wording": "No detectable difference at this sample size between V4 and V3 (Δ = +0.011, 95 % CI [-0.053, 0.075], Holm-adjusted p = 1.00)."},
        {"id": "H2", "a": "V3", "b": "V2", "family": "confirmatory",
         "wording": "No detectable difference at this sample size between V3 and V2 (Δ = +0.006, 95 % CI [-0.046, 0.057], Holm-adjusted p = 1.00)."},
        {"id": "H3", "a": "V4", "b": "V0", "family": "confirmatory",
         "wording": "No detectable difference at this sample size between V4 and V0 (Δ = +0.087, 95 % CI [-0.016, 0.189], Holm-adjusted p = 0.273). " + wording.R24_CONFOUND_NOTE},
        {"id": "X1", "a": "V1", "b": "V2", "family": "descriptive",
         "wording": "Descriptive only: V1 versus V2 on ROC-AUC (Δ = +0.005, 95 % CI [-0.084, 0.093]); no significance claim is made."},
    ],
    "h2_comparator": {"variant": "V2", "rule": "V1 or V2 with higher CV mean ROC-AUC"},
}
PLAN_PAIRS = [
    {"id": "T-H1", "a": "V4", "b": "V3"},
    {"id": "T-H2", "a": "V3", "b": "from_phase9_h2_comparator"},
    {"id": "T-H3", "a": "V4", "b": "V0"},
    {"id": "T-D1", "a": "V1", "b": "V2"},
    {"id": "T-D2", "a": "V5", "b": "V4"},
]


def _by_variant() -> dict[str, list[dict]]:
    qualities = {"V0": 0.30, "V1": 0.50, "V2": 0.60, "V3": 0.70, "V4": 0.90, "V5": 0.80}
    return {variant: _variant_rows(q, variant) for variant, q in qualities.items()}


def test_descriptive_wording_never_claims_better():
    by_variant = _by_variant()
    indices = heldout.shared_bootstrap_indices(by_variant["V4"], B=60, seed=6)
    result = heldout.build_comparisons(by_variant, PLAN_PAIRS, PHASE9_COMPARISONS, indices=indices)

    assert result["family"] == "descriptive" and result["multiplicity"] == "none — descriptive"
    pairs = {p["id"]: p for p in result["pairs"]}
    assert list(pairs) == ["T-H1", "T-H2", "T-H3", "T-D1", "T-D2"]
    for pair in pairs.values():
        assert pair["wording"]["code"] in {"descriptive", "undefined"}
        wording.check_heldout_text(pair["wording"]["text"])
        assert pair["min_discordant_one_direction_for_p05"] == 6

    # T-H2's comparator is the Phase 9 h2_comparator ("V2" here, never "V1"), not re-chosen on the test
    assert pairs["T-H2"]["b"] == "V2" == PHASE9_COMPARISONS["h2_comparator"]["variant"]
    assert result["h2_comparator"]["variant"] == "V2"
    # every pair that involves V0 ends with the verbatim R-24 note
    assert pairs["T-H3"]["wording"]["text"].endswith(wording.R24_CONFOUND_NOTE)
    for pair in pairs.values():
        assert wording.R24_CONFOUND_NOTE in pair["wording"]["text"] if "V0" in (pair["a"], pair["b"]) else True
    # H1-H3 carry the Phase 9 confirmatory wording verbatim; the descriptive pairs have none
    for test_id, phase9_id in (("T-H1", "H1"), ("T-H2", "H2"), ("T-H3", "H3")):
        expected = next(r["wording"] for r in PHASE9_COMPARISONS["comparisons"] if r["id"] == phase9_id)
        assert pairs[test_id]["cv_confirmatory_wording"] == expected
    assert pairs["T-D1"]["cv_confirmatory_wording"] is None and pairs["T-D2"]["cv_confirmatory_wording"] is None

    text = json.dumps(result, ensure_ascii=False).lower()
    for banned in ("better", "worse", "outperform", "no difference", "equivalent"):
        assert banned not in text, banned
    json.dumps(result, allow_nan=False)


def test_build_comparisons_refuses_unresolvable_or_inconsistent_comparators():
    by_variant = _by_variant()
    indices = heldout.shared_bootstrap_indices(by_variant["V4"], B=20, seed=6)
    no_comparator = {key: value for key, value in PHASE9_COMPARISONS.items() if key != "h2_comparator"}
    with pytest.raises(ValueError, match="h2_comparator"):
        heldout.build_comparisons(by_variant, PLAN_PAIRS, no_comparator, indices=indices)

    other = {**PHASE9_COMPARISONS, "h2_comparator": {"variant": "V1"}}
    with pytest.raises(ValueError, match="T-H2"):  # the Phase 9 H2 row compares V3 with V2, not V1
        heldout.build_comparisons(by_variant, PLAN_PAIRS, other, indices=indices)

    without_v3 = {k: v for k, v in by_variant.items() if k != "V3"}
    with pytest.raises(ValueError, match="V3"):
        heldout.build_comparisons(without_v3, PLAN_PAIRS, PHASE9_COMPARISONS, indices=indices)


def _cv_row() -> dict:
    return {
        "variant": "V4",
        "roc_auc": {"mean": 0.824, "sd": 0.081, "ci95_corrected": [0.759, 0.889], "n_units": 15, "reason": None},
        "pooled_oof_roc_auc": {
            "rep_0": {"value": 0.81, "ci95": [0.72, 0.89]},
            "rep_1": {"value": 0.80, "ci95": [0.71, 0.88]},
        },
    }


def _test_metrics(auc: float) -> dict:
    return {
        "n_patients": 30,
        "n_slides": 30,
        "roc_auc": {"value": auc, "ci95": [auc - 0.1, min(1.0, auc + 0.04)], "ci_method": "bootstrap", "reason": None},
    }


def test_cv_vs_test_labels_and_shortcut_trigger():
    result = heldout.cv_vs_test(_cv_row(), _test_metrics(0.80), n_institutions=5, test_access_count=1)

    assert result["variant"] == "V4"
    assert result["cv"]["label"] == MODEL_SELECTION_LABEL
    assert result["cv"]["roc_auc"] == {
        "mean": 0.824, "sd": 0.081, "ci95_corrected": [0.759, 0.889], "n_units": 15, "reason": None,
    }
    assert result["cv"]["pooled_oof_roc_auc"]["rep_0"] == {"value": 0.81, "ci95": [0.72, 0.89]}
    assert result["test"]["label"] == wording.held_out_label(30, 5, 1)
    assert result["test"]["roc_auc"]["value"] == 0.80 and result["test"]["roc_auc"]["ci95"] == pytest.approx([0.70, 0.84])
    assert result["delta_cv_minus_test"]["value"] == pytest.approx(0.024, abs=1e-12)
    assert result["delta_cv_minus_test"]["label"].startswith("descriptive")
    assert result["shortcut_review_required"] is False

    # the trigger is strict: exactly 0.95 does not fire, 0.951 does (DATASET 7.3)
    assert heldout.cv_vs_test(_cv_row(), _test_metrics(0.95), n_institutions=5, test_access_count=1)[
        "shortcut_review_required"
    ] is False
    assert heldout.cv_vs_test(_cv_row(), _test_metrics(0.951), n_institutions=5, test_access_count=1)[
        "shortcut_review_required"
    ] is True
    # a member that is not the deployed one never raises the review flag
    assert heldout.cv_vs_test(
        _cv_row(), _test_metrics(0.99), n_institutions=5, test_access_count=1, deployed=False
    )["shortcut_review_required"] is False
    # a repeated access is counted in the label, never worded as a single access
    again = heldout.cv_vs_test(_cv_row(), _test_metrics(0.80), n_institutions=5, test_access_count=2)
    assert "2 time(s)" in again["test"]["label"]
    json.dumps(result, allow_nan=False)


def test_cv_vs_test_undefined_test_auc_gives_null_delta_with_reason():
    metrics = {"n_patients": 30, "n_slides": 30, "roc_auc": {"value": None, "ci95": None, "ci_method": "b", "reason": "no positive samples"}}
    result = heldout.cv_vs_test(_cv_row(), metrics, n_institutions=5, test_access_count=1)
    assert result["delta_cv_minus_test"]["value"] is None and result["delta_cv_minus_test"]["reason"]
    assert result["shortcut_review_required"] is False


# --------------------------------------------------------------------------------------
# 16-12 Task 3: selective prediction, the card block and the pseudonymity check (D-18, D-33, R-27)
# --------------------------------------------------------------------------------------

BANDS = [
    {"label": "low", "min": 0.5},
    {"label": "moderate", "min": 0.75},
    {"label": "high", "min": 0.85},
]


def test_selective_prediction_null_without_bands():
    rows = _toy_rows()
    for absent in (None, [], [{"label": "unknown", "min": 0.5}, {"label": "low"}, "low"], "low"):
        result = heldout.selective_prediction(absent, rows)
        assert result["bands"] is None and result["reason"] == "no bands defined", absent
        json.dumps(result, allow_nan=False)

    # confidence is max(p): 0.9, 0.6, 0.7 (wrong), 0.65 (wrong), 0.8, 0.9; correct for a, b, e, f only
    result = heldout.selective_prediction(BANDS, rows)
    assert result["reason"] is None and result["n"] == 6 and result["confidence_kind"] == "uncalibrated"
    low, moderate, high = result["bands"]
    assert [b["label"] for b in result["bands"]] == ["low", "moderate", "high"]
    assert [b["min"] for b in result["bands"]] == [0.5, 0.75, 0.85]  # the card's own thresholds, none chosen here
    assert (low["n"], moderate["n"], high["n"]) == (3, 1, 2)
    assert low["coverage"] == 3 / 6 and moderate["coverage"] == 1 / 6 and high["coverage"] == 2 / 6
    assert (low["n_correct"], moderate["n_correct"], high["n_correct"]) == (1, 1, 2)
    assert low["accuracy"] == 1 / 3 and high["accuracy"] == 1.0
    assert high["wilson95"] is not None and high["wilson95"][1] == pytest.approx(1.0, abs=1e-9)
    # abstaining below a band: the slides at or above it, and their accuracy
    assert (low["n_at_or_above"], moderate["n_at_or_above"], high["n_at_or_above"]) == (6, 3, 2)
    assert low["accuracy_at_or_above"] == 4 / 6 and moderate["accuracy_at_or_above"] == 1.0
    assert moderate["coverage_at_or_above"] == 0.5
    assert result["n_below_lowest_band"] == 0
    assert "threshold" not in json.dumps(result).replace("thresholds", "")  # no threshold is searched or reported

    below = heldout.selective_prediction([{"label": "low", "min": 0.62}], rows)
    assert below["n_below_lowest_band"] == 1 and below["bands"][0]["n"] == 5

    # calibrated probabilities decide the confidence when every row has them
    calibrated = [{**r, "calibrated_probabilities": {"LUAD": 0.5, "LUSC": 0.5}} for r in rows]
    again = heldout.selective_prediction([{"label": "low", "min": 0.5}], calibrated)
    assert again["confidence_kind"] == "calibrated" and again["bands"][0]["n"] == 6


def _thirty_rows(member: str = "m0", *, errors=(3, 8, 14, 21)) -> list[dict]:
    rows = []
    for i in range(30):
        truth = i % 2
        confidence = 0.62 + 0.012 * i
        p_lusc = confidence if truth == 1 else 1.0 - confidence
        if i in errors:
            p_lusc = 1.0 - p_lusc
        rows.append(_row(member, f"pat_{i:02d}", truth, p_lusc))
    return rows


ACCESS = {
    "test_access_count": 1,
    "rerun_count": 0,
    "evaluated_at": "2026-11-01T12:00:00Z",
    "test_run_id": "20261101-1200_heldout_0123abcd",
    "subject_sha256": "0123456789ab" + "c" * 52,
    "lock_file_sha256_after": "fedcba987654" + "d" * 52,
}
N30 = {"n_patients": 30, "n_slides": 30, "n_institutions": 5, "class_counts": {"LUAD": 15, "LUSC": 15}}


def _attention_summary(weights_sha: str) -> dict:
    return {
        "member_weights_sha256_prefix": weights_sha[:12],
        "randomisation_median_rho": {"value": 0.12, "ci95": [0.05, 0.2]},
        "deletion_d_q10": {"value": 0.03, "ci95": [0.0, 0.07]},
        "fold_stability_median_rho": {"value": 0.4, "ci95": [0.3, 0.5]},
        "caveat": "Attention is an association with the model output, not a localisation of tissue.",
    }


def _block_inputs(temperature=1.3, *, B=60):
    rows = _thirty_rows()
    indices = heldout.shared_bootstrap_indices(rows, B=B, seed=17)
    metrics = heldout.heldout_metrics(rows, CLASSES, indices=indices, ece_bins=ECE_BINS, temperature=temperature)
    calibration = heldout.calibration_on_test(rows, temperature, ece_bins=ECE_BINS, indices=indices)
    return metrics, calibration


def test_held_out_card_block_validates_with_model_card_1_2(tmp_path):
    from test_model_card import saved_dual_card

    from wsi_ai.models.model_card import (
        apply_held_out_results,
        load_model_card,
        validate_model_card,
    )
    from wsi_ai.privacy import scan_public_payload

    contract, card, directory = saved_dual_card(tmp_path)
    metrics, calibration = _block_inputs()
    block = heldout.held_out_card_block(
        metrics, calibration, _attention_summary(contract.weights_sha256), ACCESS, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
    )

    label = wording.held_out_label(30, 5, 1)
    assert block["status"] == "evaluated" and block["label"] == label
    auc = metrics["roc_auc"]
    assert block["text"] == (
        f"Held-out test (site-disjoint; 30 patients, 5 institutions; test accessed 1 time(s)): "
        f"ROC-AUC {auc['value']:.2f} (95 % CI {auc['ci95'][0]:.2f}–{auc['ci95'][1]:.2f})"
    )
    assert block["subject_sha256_prefix"] == "0123456789ab" and block["lock_file_sha256_after_prefix"] == "fedcba987654"
    assert block["member_weights_sha256_prefix"] == contract.weights_sha256[:12]
    assert block["member_id"] == "V4" and block["test_run_id"] == ACCESS["test_run_id"]
    assert block["test_access_count"] == 1 and block["rerun_count"] == 0
    assert (block["n_patients"], block["n_slides"], block["n_institutions"]) == (30, 30, 5)
    assert block["class_counts"] == {"LUAD": 15, "LUSC": 15}
    assert block["calibration_note"] == "T fitted on pooled CV out-of-fold logits, never on the test"
    for sentence in (block["text"], block["comparison_note"], block["small_n_note"]):
        wording.check_heldout_text(sentence)
    assert block["shortcut_review"] is None
    assert block["metrics"]["brier"]["after_t"]["value"] == calibration["brier"]["after_t"]["value"]
    assert block["metrics"]["accuracy"]["wilson95"] == metrics["accuracy"]["wilson95"]
    assert set(block["metrics"]["pr_auc"]) == {"LUAD", "LUSC"}
    assert set(block["metrics"]) == {
        "roc_auc", "balanced_accuracy", "accuracy", "macro_f1", "pr_auc", "brier", "nll", "ece_em5", "ece_ew10",
    }
    assert block["attention_checks"]["randomisation_median_rho"]["value"] == 0.12
    assert set(block["attention_checks"]) == {
        "randomisation_median_rho", "deletion_d_q10", "fold_stability_median_rho", "caveat",
    }
    assert "attention_checks_reason" not in block
    assert scan_public_payload(block, forbid_internal_ids=True) == []
    json.dumps(block, allow_nan=False)

    updated = apply_held_out_results(card, block)
    assert validate_model_card(updated, contract=contract) == []
    (directory / "model_card.json").write_text(json.dumps(updated))
    loaded = load_model_card(directory)
    assert loaded is not None and loaded["held_out_test"]["status"] == "evaluated"

    # an attention summary of other weights is never attached to this card
    other = heldout.held_out_card_block(
        metrics, calibration, _attention_summary("9" * 64), ACCESS, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
    )
    assert other["attention_checks"] is None and other["attention_checks_reason"]
    assert validate_model_card(apply_held_out_results(card, other), contract=contract) == []
    none_at_all = heldout.held_out_card_block(
        metrics, calibration, None, ACCESS, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
    )
    assert none_at_all["attention_checks"] is None and none_at_all["attention_checks_reason"]

    # a second access is counted in label and text, never worded as a single access
    second = heldout.held_out_card_block(
        metrics, calibration, None, {**ACCESS, "test_access_count": 2, "rerun_count": 1}, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
        shortcut_review_note="reviewed: no site or scanner pattern found",
    )
    assert "2 time(s)" in second["text"] and "2 time(s)" in second["label"]
    assert second["shortcut_review"] == {"note": "reviewed: no site or scanner pattern found"}
    assert validate_model_card(apply_held_out_results(card, second), contract=contract) == []


def _level_keys() -> dict:
    return {
        "randomisation_stage": "instance_encoder",
        "randomisation_level": "encoder_and_head",
        "attention_uv_median_rho": {"value": 0.55, "ci95": [0.45, 0.66], "reason": None},
        "attention_uv_level": "attention_head",
    }


def test_held_out_card_block_carries_randomisation_level_and_attention_uv(tmp_path):
    from test_model_card import saved_dual_card

    from wsi_ai.models.model_card import apply_held_out_results, load_model_card, validate_model_card

    contract, card, directory = saved_dual_card(tmp_path)
    metrics, calibration = _block_inputs()
    summary = {**_attention_summary(contract.weights_sha256), **_level_keys()}
    block = heldout.held_out_card_block(
        metrics, calibration, summary, ACCESS, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
    )
    checks = block["attention_checks"]
    assert checks["randomisation_stage"] == "instance_encoder" and checks["randomisation_level"] == "encoder_and_head"
    assert checks["attention_uv_level"] == "attention_head"
    assert checks["attention_uv_median_rho"] == {"value": 0.55, "ci95": [0.45, 0.66], "reason": None}
    assert checks["randomisation_median_rho"]["value"] == 0.12
    assert set(checks) == {
        "randomisation_median_rho", "deletion_d_q10", "fold_stability_median_rho", "caveat", *_level_keys(),
    }
    updated = apply_held_out_results(card, block)
    assert validate_model_card(updated, contract=contract) == []
    (directory / "model_card.json").write_text(json.dumps(updated))
    assert load_model_card(directory) == updated

    # an attention summary of other weights attaches nothing, new keys included
    other = heldout.held_out_card_block(
        metrics, calibration, {**summary, "member_weights_sha256_prefix": "9" * 12}, ACCESS, N30,
        member_id="V4", member_weights_sha256_prefix=contract.weights_sha256[:12],
    )
    assert other["attention_checks"] is None and other["attention_checks_reason"]


def test_held_out_card_block_partial_attention_keys_raise():
    from wsi_ai.models.model_card import HELD_OUT_RANDOMISATION_FLAG_LEVEL, HELD_OUT_RANDOMISATION_LEVELS

    assert HELD_OUT_RANDOMISATION_LEVELS == {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}
    assert HELD_OUT_RANDOMISATION_FLAG_LEVEL == "encoder_and_head"
    metrics, calibration = _block_inputs()
    weights = "a" * 64

    def build(extra):
        return heldout.held_out_card_block(
            metrics, calibration, {**_attention_summary(weights), **extra}, ACCESS, N30,
            member_id="V4", member_weights_sha256_prefix=weights[:12],
        )

    full = _level_keys()
    for count in (1, 2, 3):
        partial = dict(list(full.items())[:count])
        with pytest.raises(ValueError, match="only some"):
            build(partial)
    for key, value in (
        ("randomisation_level", "attention_head"), ("randomisation_stage", "attention_uv"), ("attention_uv_level", "encoder_and_head"),
    ):
        with pytest.raises(ValueError):
            build({**full, key: value})
    assert set(build({})["attention_checks"]) == {
        "randomisation_median_rho", "deletion_d_q10", "fold_stability_median_rho", "caveat",
    }


def test_held_out_card_block_refuses_inconsistent_inputs():
    metrics, calibration = _block_inputs()
    common = {"member_id": "V4", "member_weights_sha256_prefix": "a" * 12}

    def build(**changes):
        arguments = {"attention": None, "access": ACCESS, "n": N30, **common, **changes}
        return heldout.held_out_card_block(
            metrics, calibration, arguments.pop("attention"), arguments.pop("access"), arguments.pop("n"), **arguments
        )

    build()  # the baseline is valid
    with pytest.raises(ValueError, match="n_patients"):
        build(n={**N30, "n_patients": 29})
    with pytest.raises(ValueError, match="class_counts"):
        build(n={**N30, "class_counts": {"LUAD": 14, "LUSC": 16}})
    with pytest.raises(ValueError, match="test_access_count"):
        build(access={**ACCESS, "test_access_count": 0})
    with pytest.raises(ValueError, match="evaluated_at"):
        build(access={key: v for key, v in ACCESS.items() if key != "evaluated_at"})
    with pytest.raises(ValueError, match="hex"):
        build(access={**ACCESS, "subject_sha256": "not-hex-at-all-0000"})
    with pytest.raises(ValueError, match="hex"):
        build(member_weights_sha256_prefix="zz" * 6)
    with pytest.raises(ValueError, match="test_run_id"):
        build(access={**ACCESS, "test_run_id": "20261101_heldout"})
    with pytest.raises(ValueError, match="banned"):
        build(shortcut_review_note="this was evaluated once and validated")


def test_outputs_carry_patient_key_never_barcode_or_path(tmp_path):
    from gdc_fixtures import PRESET_SMALL, make_cohort

    from wsi_ai.evaluation.cv_analysis import scan_run_dir
    from wsi_ai.privacy import scan_public_payload
    from wsi_ai.tasks.labels import patient_key

    gdc = make_cohort(PRESET_SMALL)
    barcodes = [case["submitter_id"] for case in gdc.cases[:30]]
    assert all(code.startswith("TCGA-Z") for code in barcodes)
    keys = [patient_key("tcga_nsclc_luad_lusc", code) for code in barcodes]
    assert all(key.startswith("pat_") for key in keys)

    def rows_for(member: str, errors) -> list[dict]:
        rows = _thirty_rows(member, errors=errors)
        return [
            {**row, "patient_key": keys[i], "slide_id": f"slide_{i:02d}", "site_id": f"site_{i % 5:02d}"}
            for i, row in enumerate(rows)
        ]

    by_variant = {"V3": rows_for("V3", (3, 8, 14, 21)), "V4": rows_for("V4", (3, 8)), "V0": rows_for("V0", (1, 2, 3, 4))}
    metadata = {
        f"slide_{i:02d}": {
            "site_id": f"site_{i % 5:02d}", "scanner_id": f"scanner_{i % 2}", "mag_class": "X_MAG40",
            "compression": "jpeg",
        }
        for i in range(30)
    }
    indices = heldout.shared_bootstrap_indices(by_variant["V4"], B=40, seed=3)
    outputs = {
        "metrics.json": heldout.heldout_metrics(by_variant["V4"], CLASSES, indices=indices, ece_bins=ECE_BINS),
        "calibration.json": heldout.calibration_on_test(by_variant["V4"], 1.2, ece_bins=ECE_BINS, indices=indices),
        "strata.json": heldout.strata_metrics(
            by_variant["V4"], metadata, strata=["site_id", "scanner_id", "mag_class", "compression"], class_names=CLASSES
        ),
        "comparisons.json": heldout.build_comparisons(
            by_variant,
            [{"id": "T-H1", "a": "V4", "b": "V3"}, {"id": "T-H3", "a": "V4", "b": "V0"}],
            {"comparisons": [
                {"id": "H1", "a": "V4", "b": "V3", "wording": "No detectable difference at this sample size between V4 and V3."},
                {"id": "H3", "a": "V4", "b": "V0", "wording": "No detectable difference at this sample size between V4 and V0."},
            ]},
            indices=indices,
        ),
    }
    run = tmp_path / "run" / "test"
    run.mkdir(parents=True)
    for name, payload in outputs.items():
        (run / name).write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
        assert scan_public_payload(payload) == [], name

    report = scan_run_dir(tmp_path / "run", check_test_ids=False)
    assert report["files_scanned"] == 4 and report["clean"] is True and report["identifier_hits"] == []
    for name in outputs:
        text = (run / name).read_text(encoding="utf-8")
        assert not any(code in text for code in barcodes), name
        assert "TCGA" not in text, name

    # the scan is not vacuous: a barcode written next to them is found
    (run / "leak.json").write_text(json.dumps({"patient": barcodes[0]}), encoding="utf-8")
    assert scan_run_dir(tmp_path / "run", check_test_ids=False)["clean"] is False

    # a barcode used as the patient key is refused by every new aggregate, and never echoed
    leaky = [{**row, "patient_key": barcodes[i]} for i, row in enumerate(by_variant["V4"])]
    for call in (
        lambda: heldout.strata_metrics(leaky, metadata, strata=["site_id"], class_names=CLASSES),
        lambda: heldout.paired_comparison(leaky, leaky, indices=indices, a="V4", b="V3"),
        lambda: heldout.calibration_on_test(leaky, 1.0, ece_bins=ECE_BINS, indices=indices),
    ):
        with pytest.raises(ValueError, match="pseudonymous") as error:
            call()
        assert not any(code in str(error.value) for code in barcodes)
