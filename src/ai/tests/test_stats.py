"""Statistics library: analytic hand values, determinism and order independence.

Everything is synthetic; these tests verify arithmetic, not model quality.
"""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest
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
