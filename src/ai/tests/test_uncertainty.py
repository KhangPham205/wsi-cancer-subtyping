"""Patient-cluster bootstrap and Wilson interval (analytic values, determinism, cluster integrity).

Bootstrap CI endpoints are never pinned as literals: tests assert analytic hand values, determinism,
order independence and cluster integrity only. Everything is synthetic.
"""

from __future__ import annotations

import numpy as np
import pytest
from wsi_ai.evaluation.metrics import binary_auroc
from wsi_ai.evaluation.stats import BootstrapResult
from wsi_ai.evaluation.uncertainty import patient_cluster_bootstrap, wilson_interval


def _cohort(n_patients: int = 40, slides_per_patient: int = 3, seed: int = 11):
    """Binary labels constant within a patient; scores weakly informative."""
    rng = np.random.default_rng(seed)
    labels = np.arange(n_patients) % 2
    y, s, keys = [], [], []
    for p in range(n_patients):
        for _ in range(slides_per_patient):
            y.append(labels[p])
            s.append(labels[p] * 0.8 + rng.normal(0.0, 1.0))
            keys.append(f"P{p:03d}")
    return np.asarray(y), np.asarray(s), keys


def test_patient_cluster_bootstrap_deterministic():
    y, s, keys = _cohort()
    a = patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=500, seed=5)
    b = patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=500, seed=5)
    c = patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=500, seed=6)
    assert a == b
    assert a.value == pytest.approx(binary_auroc(y, s)[0])
    assert (a.ci_low, a.ci_high) != (c.ci_low, c.ci_high)
    assert a.ci_low <= a.value <= a.ci_high
    assert a.n_clusters == 40 and a.n_samples == 120 and a.n_undefined == 0


def test_stratified_keeps_both_classes():
    y, s, keys = _cohort(n_patients=10)
    seen_pos_neg: list[tuple[int, int]] = []

    def metric(yt, ys):
        seen_pos_neg.append((int((yt == 1).sum()), int((yt == 0).sum())))
        return binary_auroc(yt, ys)

    result = patient_cluster_bootstrap(metric, y, s, keys, n_boot=300, seed=2, stratify_by_label=True)
    assert result.n_undefined == 0
    assert len(seen_pos_neg) == 301  # the full sample plus 300 resamples
    assert all(pos > 0 and neg > 0 for pos, neg in seen_pos_neg)


def test_clusters_move_together():
    y, _, keys = _cohort(n_patients=12, slides_per_patient=3)
    patient_id = np.asarray([int(k[1:]) for k in keys], dtype=np.float64)
    checked = 0

    def metric(yt, ys):
        # y_score carries the patient id here, so the resample composition can be inspected.
        nonlocal checked
        for p in np.unique(ys):
            assert int((ys == p).sum()) % 3 == 0  # all 3 slides of a drawn patient, possibly repeated
        checked += 1
        return float(len(np.unique(ys)))

    patient_cluster_bootstrap(metric, y, patient_id, keys, n_boot=200, seed=3)
    assert checked == 201


def test_undefined_resamples_counted():
    y, s, keys = _cohort(n_patients=6, slides_per_patient=1, seed=3)
    y = np.array([1, 0, 0, 0, 0, 0])  # a single positive patient: unstratified resamples often lose it
    result = patient_cluster_bootstrap(
        binary_auroc, y, s, keys, n_boot=400, seed=4, stratify_by_label=False
    )
    assert result.n_undefined > 0
    assert result.ci_low is not None and result.ci_high is not None
    assert result.reason is not None and "undefined" in result.reason
    assert result.to_dict()["undefined_resamples"] == result.n_undefined

    calls = {"n": 0}

    def defined_only_on_full_sample(yt, ys):
        calls["n"] += 1
        return 0.5 if calls["n"] == 1 else None

    all_undefined = patient_cluster_bootstrap(defined_only_on_full_sample, y, s, keys, n_boot=50, seed=4)
    assert all_undefined.value == 0.5
    assert all_undefined.ci_low is None and all_undefined.ci_high is None
    assert all_undefined.n_undefined == 50
    assert all_undefined.reason == "all resamples undefined"
    assert all_undefined.to_dict()["ci95"] is None


def test_to_dict_keys():
    y, s, keys = _cohort(n_patients=8)
    d = patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=100, seed=1).to_dict()
    assert set(d) == {"value", "ci95", "ci_method", "n_clusters", "n_samples", "undefined_resamples", "reason"}
    assert d["ci_method"] == "percentile"
    assert isinstance(d["ci95"], list) and len(d["ci95"]) == 2
    assert BootstrapResult(None, None, None, 1, 0, 0, 0, 0).to_dict()["ci95"] is None


def test_patient_with_two_labels_raises():
    y = np.array([0, 1, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.4])
    with pytest.raises(ValueError, match="stratum"):
        patient_cluster_bootstrap(binary_auroc, y, s, ["a", "a", "b", "c"], n_boot=10)


def test_metric_fn_tuple_is_unwrapped():
    y, s, keys = _cohort(n_patients=10)
    result = patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=50, seed=1)
    plain = patient_cluster_bootstrap(lambda a, b: binary_auroc(a, b)[0], y, s, keys, n_boot=50, seed=1)
    assert result == plain


def test_wilson_27_of_30():
    (low, high), reason = wilson_interval(27, 30)
    assert reason is None
    assert low == pytest.approx(0.743789, abs=1e-6)
    assert high == pytest.approx(0.965400, abs=1e-6)


def test_wilson_edges_and_zero_n():
    (low, high), _ = wilson_interval(0, 10)
    assert low == 0.0 and high == pytest.approx(0.277533, abs=1e-6)
    (low, high), _ = wilson_interval(10, 10)
    assert low == pytest.approx(0.722467, abs=1e-6) and high == 1.0
    assert wilson_interval(0, 0) == (None, "n = 0")
    with pytest.raises(ValueError):
        wilson_interval(11, 10)
    with pytest.raises(ValueError):
        wilson_interval(-1, 10)
    with pytest.raises(ValueError):
        wilson_interval(1, 10, confidence=1.0)


def test_wilson_width_shrinks_with_n():
    (l1, h1), _ = wilson_interval(5, 10)
    (l2, h2), _ = wilson_interval(500, 1000)
    assert (h2 - l2) < (h1 - l1)
    assert l1 < 0.5 < h1 and l2 < 0.5 < h2


def test_bootstrap_guards():
    y, s, keys = _cohort(n_patients=4)
    for bad in (0, 100001):
        with pytest.raises(ValueError):
            patient_cluster_bootstrap(binary_auroc, y, s, keys, n_boot=bad)
    with pytest.raises(ValueError):
        patient_cluster_bootstrap(binary_auroc, y, s[:-1], keys, n_boot=10)
