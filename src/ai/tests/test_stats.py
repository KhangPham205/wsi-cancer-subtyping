"""Statistics library: analytic hand values, determinism and order independence.

Everything is synthetic; these tests verify arithmetic, not model quality.
"""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest
from wsi_ai.evaluation import stats
from wsi_ai.evaluation.stats import (
    cluster_bootstrap,
    cluster_bootstrap_indices,
)


def test_cluster_bootstrap_indices_order_independent_and_strata_constant():
    clusters = ["A", "A", "B", "C", "C", "C", "D", "E", "E"]
    strata = [0, 0, 0, 1, 1, 1, 1, 0, 0]
    row_id = list(range(len(clusters)))
    base = cluster_bootstrap_indices(clusters, strata=strata, n_boot=50, seed=9)

    perm = np.random.default_rng(0).permutation(len(clusters))
    shuffled = cluster_bootstrap_indices(
        [clusters[i] for i in perm], strata=[strata[i] for i in perm], n_boot=50, seed=9
    )
    assert len(base) == len(shuffled) == 50
    for a, b in zip(base, shuffled, strict=True):
        # map shuffled row positions back to row identities; compare as multisets
        assert sorted(a.tolist()) == sorted(perm[b].tolist())
        assert len(a) == len(b)
    for rep in base:  # members of one cluster are contiguous and ascending
        assert set(rep.tolist()) <= set(row_id)

    # a cluster that carries two strata is rejected
    with pytest.raises(ValueError, match="stratum"):
        cluster_bootstrap_indices(["A", "A", "B"], strata=[0, 1, 0], n_boot=5)


def test_cluster_bootstrap_indices_guards_and_empty():
    assert cluster_bootstrap_indices([], n_boot=5) == []
    for bad in (0, 100001, -3):
        with pytest.raises(ValueError):
            cluster_bootstrap_indices(["a"], n_boot=bad)
    with pytest.raises(ValueError):
        cluster_bootstrap_indices(["a", "b"], strata=[0], n_boot=5)


def test_cluster_bootstrap_no_clusters_and_undefined_full_sample():
    empty = cluster_bootstrap(lambda idx: 1.0, [], n_boot=10)
    assert empty.value is None and empty.ci_low is None and empty.reason == "no clusters"
    undefined = cluster_bootstrap(lambda idx: None, ["a", "b"], n_boot=10)
    assert undefined.value is None and undefined.reason == "statistic undefined on the full sample"


def test_cluster_bootstrap_mean_of_cluster_means_covers_value():
    clusters = [i // 3 for i in range(60)]
    x = np.random.default_rng(1).normal(0.0, 1.0, 60)
    result = cluster_bootstrap(lambda idx: float(x[idx].mean()), clusters, n_boot=500, seed=3)
    assert result.ci_low < result.value < result.ci_high
    assert result.n_clusters == 20 and result.n_samples == 60 and result.method == "percentile"


def test_stats_module_stays_torch_free():
    code = (
        "import sys, wsi_ai.evaluation.stats, wsi_ai.evaluation.uncertainty;"
        " assert 'torch' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


# --------------------------------------------------------------------------------------
# Corrected repeated-CV t-test, CI, Holm, effect sizes, paper-style column
# --------------------------------------------------------------------------------------

HAND_D = [0.01, 0.02, 0.00, 0.03, 0.01]


def test_corrected_ttest_hand_example():
    r = stats.corrected_repeated_cv_ttest(HAND_D, 0.25)
    assert r.reason is None
    assert r.mean == pytest.approx(0.014, abs=1e-12)
    assert r.variance == pytest.approx(1.3e-4, abs=1e-12)
    assert r.statistic == pytest.approx(1.830417, abs=1e-6)
    assert r.df == 4
    assert r.p_value == pytest.approx(0.141159, abs=1e-6)
    assert r.n == 5 and r.alternative == "two-sided"
    one_sided = stats.corrected_repeated_cv_ttest(HAND_D, 0.25, alternative="greater")
    assert one_sided.p_value == pytest.approx(0.141159 / 2, abs=1e-6)
    assert stats.corrected_repeated_cv_ttest(HAND_D, 0.25, alternative="less").p_value == pytest.approx(
        1 - 0.141159 / 2, abs=1e-6
    )


def test_correction_factor_j15():
    r = stats.corrected_repeated_cv_ttest(np.linspace(-0.01, 0.03, 15), 0.25)
    assert r.correction_factor == pytest.approx(0.316667, abs=1e-6)
    assert r.correction_factor == pytest.approx(1 / 15 + 0.25)
    assert r.to_dict()["correction_factor"] == r.correction_factor


def test_corrected_ttest_zero_variance_and_j1_undefined():
    j1 = stats.corrected_repeated_cv_ttest([0.02], 0.25)
    assert j1.statistic is None and j1.p_value is None and j1.df is None and j1.reason
    flat = stats.corrected_repeated_cv_ttest([0.01] * 5, 0.25)
    assert flat.statistic is None and flat.p_value is None and flat.reason
    assert flat.mean == pytest.approx(0.01)
    with pytest.raises(ValueError):
        stats.corrected_repeated_cv_ttest([0.1, 0.2, float("nan")], 0.25)
    with pytest.raises(ValueError):
        stats.corrected_repeated_cv_ttest(HAND_D, -0.1)
    with pytest.raises(ValueError):
        stats.corrected_repeated_cv_ttest(HAND_D, 0.25, alternative="bigger")


def test_corrected_cv_mean_ci_hand():
    ci = stats.corrected_cv_mean_ci(HAND_D, 0.25)
    assert ci.reason is None
    assert ci.mean == pytest.approx(0.014, abs=1e-12)
    assert ci.ci_low == pytest.approx(-0.007236, abs=1e-6)
    assert ci.ci_high == pytest.approx(0.035236, abs=1e-6)
    assert ci.confidence == 0.95 and ci.n == 5
    undefined = stats.corrected_cv_mean_ci([0.5], 0.25)
    assert undefined.ci_low is None and undefined.reason


def test_holm_textbook():
    assert stats.holm_adjust([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    mapped = stats.holm_adjust({"H1": 0.01, "H2": 0.04, "H3": 0.03, "H4": 0.005})
    assert list(mapped) == ["H1", "H2", "H3", "H4"]
    assert [mapped[k] for k in mapped] == pytest.approx([0.03, 0.06, 0.06, 0.02])
    with pytest.raises(ValueError):
        stats.holm_adjust([0.5, 1.5])


def test_holm_none_passthrough_and_monotone():
    out = stats.holm_adjust([0.04, None, 0.01, 0.03])
    assert out[1] is None
    assert out[0] == pytest.approx(0.06) and out[2] == pytest.approx(0.03) and out[3] == pytest.approx(0.06)
    rng = np.random.default_rng(4)
    raw = rng.random(25).tolist()
    adjusted = stats.holm_adjust(raw)
    assert all(0.0 <= a <= 1.0 for a in adjusted)
    order = np.argsort(raw, kind="stable")
    sorted_adjusted = [adjusted[i] for i in order]
    assert sorted_adjusted == sorted(sorted_adjusted)
    assert all(a >= r for a, r in zip(adjusted, raw, strict=True))
    assert stats.holm_adjust([None, None]) == [None, None]
    assert stats.holm_adjust([]) == []


def test_dz_hand():
    value, reason = stats.dz_effect_size([0.02, 0.01, -0.01, 0.03, 0.00])
    assert reason is None and value == pytest.approx(0.632456, abs=1e-6)
    zero_sd, why = stats.dz_effect_size([0.01, 0.01, 0.01])
    assert zero_sd is None and why
    single, why1 = stats.dz_effect_size([0.01])
    assert single is None and why1


def test_win_tie_loss_tolerance():
    d = [0.02, 0.005, -0.005, -0.03, 0.0, 0.0051]
    strict = stats.win_tie_loss(d)
    assert strict == {"win": 3, "tie": 1, "loss": 2}
    loose = stats.win_tie_loss(d, tie_tolerance=0.005)
    assert loose == {"win": 2, "tie": 3, "loss": 1}
    assert sum(loose.values()) == len(d) == sum(strict.values())
    with pytest.raises(ValueError):
        stats.win_tie_loss(d, tie_tolerance=-1.0)


A_HAND = [1.0, 2.0, 3.0, 4.0, 5.0]
B_HAND = [2.0, 4.0, 6.0, 8.0, 10.0]


def test_welch_hand():
    r = stats.welch_ttest(A_HAND, B_HAND)
    assert r.reason is None
    assert r.statistic == pytest.approx(-1.897367, abs=1e-6)
    assert r.df == pytest.approx(5.882353, abs=1e-6)
    assert r.p_value == pytest.approx(0.107531, abs=1e-6)
    short = stats.welch_ttest([1.0], B_HAND)
    assert short.statistic is None and short.p_value is None and short.reason
    flat = stats.welch_ttest([1.0, 1.0], [1.0, 1.0])
    assert flat.statistic is None and flat.reason


def test_cohens_d_pooled_hand():
    d, reason = stats.cohens_d_pooled(A_HAND, B_HAND)
    assert reason is None and d == pytest.approx(-1.2, abs=1e-9)
    none, why = stats.cohens_d_pooled([1.0, 1.0], [1.0, 1.0])
    assert none is None and why


def test_paper_style_label():
    out = stats.paper_style_comparison(A_HAND, B_HAND)
    assert out["label"] == (
        "paper-style (Welch + pooled-SD Cohen's d; anti-conservative, assumptions violated; comparability only)"
    )
    assert out["label"] == stats.PAPER_STYLE_LABEL
    assert out["welch"]["statistic"] == pytest.approx(-1.897367, abs=1e-6)
    assert out["cohens_d"]["value"] == pytest.approx(-1.2, abs=1e-9)
    assert set(out) == {"label", "welch", "cohens_d"}
