"""Group aggregation delegating every inferential statistic to Phase 5 (Phase 17, R-36; 17-07 Task 1).

Synthetic toys only: no gold content, index or held-out item is read. Resample counts stay small.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from wsi_ai.evaluation import rag_stats, stats, uncertainty

AI_ROOT = Path(__file__).resolve().parents[1]
RAG_STATS_SOURCE = AI_ROOT / "wsi_ai" / "evaluation" / "rag_stats.py"


def _rows() -> list[dict]:
    return [
        {"group_id": "g1", "lang": "en", "ndcg": 1.0},
        {"group_id": "g1", "lang": "en", "ndcg": 0.5},
        {"group_id": "g1", "lang": "vi", "ndcg": 0.0},
        {"group_id": "g2", "lang": "en", "ndcg": 0.2},
        {"group_id": "g2", "lang": "en", "ndcg": None},
        {"group_id": "g3", "lang": "vi", "ndcg": None},
    ]


def test_group_mean_scores_language_split_and_exclusions() -> None:
    pooled, excluded = rag_stats.group_mean_scores(_rows(), value_key="ndcg")
    assert pooled == {"g1": pytest.approx(0.5), "g2": pytest.approx(0.2)}  # g3 has no defined item
    assert excluded == 2
    en, en_excluded = rag_stats.group_mean_scores(_rows(), value_key="ndcg", lang="en")
    assert en == {"g1": pytest.approx(0.75), "g2": pytest.approx(0.2)}
    assert en_excluded == 1  # the vi rows are a split, not an exclusion
    vi, vi_excluded = rag_stats.group_mean_scores(_rows(), value_key="ndcg", lang="vi")
    assert vi == {"g1": 0.0}
    assert vi_excluded == 1


def test_group_average_before_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """Items are averaged per group first: n is the number of groups and the delta uses group means."""
    seen: dict[str, object] = {}
    real_permutation = stats.paired_permutation_test

    def spy_permutation(a, b=None, **kwargs):
        seen["perm_a"] = list(a)
        seen["perm_b"] = list(b)
        return real_permutation(a, b, **kwargs)

    monkeypatch.setattr(stats, "paired_permutation_test", spy_permutation)
    rows_a = [  # group g1 has four items, g2 one item: an item-level mean would be 0.7, a group mean 0.5
        {"group_id": "g1", "lang": "en", "s": 1.0},
        {"group_id": "g1", "lang": "en", "s": 1.0},
        {"group_id": "g1", "lang": "en", "s": 1.0},
        {"group_id": "g1", "lang": "en", "s": 1.0},
        {"group_id": "g2", "lang": "en", "s": 0.0},
    ]
    rows_b = [{"group_id": "g1", "lang": "en", "s": 0.5}, {"group_id": "g2", "lang": "en", "s": 0.0}]
    a, _ = rag_stats.group_mean_scores(rows_a, value_key="s")
    b, _ = rag_stats.group_mean_scores(rows_b, value_key="s")
    out = rag_stats.paired_group_delta(
        a, b, n_boot=50, seed=1337, exact_max_n=16, n_permutations=50
    )
    assert out["n_groups"] == 2  # not 5 items
    assert seen["perm_a"] == [1.0, 0.0] and seen["perm_b"] == [0.5, 0.0]
    assert out["delta"] == pytest.approx(0.25)  # mean over the two groups of (0.5, 0.0)
    assert out["p_method"] == "exact"


def test_permutation_delegated_to_phase5_exact_n5_min_p_0625(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    real = stats.paired_permutation_test

    def spy(a, b=None, **kwargs):
        calls.append(kwargs)
        return real(a, b, **kwargs)

    monkeypatch.setattr(stats, "paired_permutation_test", spy)
    groups = [f"g{i}" for i in range(5)]
    a = {g: 0.8 for g in groups}
    b = {g: 0.5 for g in groups}
    out = rag_stats.paired_group_delta(a, b, n_boot=100, seed=1337, exact_max_n=16, n_permutations=100)
    assert out["p_value"] == pytest.approx(0.0625)  # 2 of 2**5 sign vectors
    assert out["p_method"] == "exact"
    assert out["n_groups"] == 5
    assert len(calls) == 1
    assert calls[0]["exact_max_n"] == 16 and calls[0]["n_permutations"] == 100
    assert calls[0]["alternative"] == "two-sided"


def test_permutation_mc_plus_one_via_phase5() -> None:
    """Twenty groups exceed exact_max_n 16: Phase 5's Monte-Carlo path with the +1 correction."""
    groups = [f"g{i:02d}" for i in range(20)]
    a = {g: 0.9 for g in groups}
    b = {g: 0.4 for g in groups}
    out = rag_stats.paired_group_delta(a, b, n_boot=50, seed=1337, exact_max_n=16, n_permutations=1000)
    assert out["p_method"] == "monte_carlo"
    assert out["n_permutations"] == 1000
    # all-positive deltas: only the all-plus sign vector reaches the observed mean, so (1 + 0) / (1 + 1000)
    assert out["p_value"] == pytest.approx(1 / 1001)
    assert out["p_value"] > 0


def test_cluster_bootstrap_delegated_group_id_seeded(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list, dict]] = []
    real = stats.cluster_bootstrap

    def spy(statistic, clusters, **kwargs):
        calls.append((list(clusters), kwargs))
        return real(statistic, clusters, **kwargs)

    monkeypatch.setattr(stats, "cluster_bootstrap", spy)
    groups = [f"g{i}" for i in range(8)]
    a = {g: 0.5 + 0.05 * i for i, g in enumerate(groups)}
    b = {g: 0.45 + 0.02 * i for i, g in enumerate(groups)}
    first = rag_stats.paired_group_delta(a, b, n_boot=200, seed=7, exact_max_n=16, n_permutations=100)
    second = rag_stats.paired_group_delta(a, b, n_boot=200, seed=7, exact_max_n=16, n_permutations=100)
    assert calls[0][0] == sorted(groups)  # one cluster per group_id
    assert calls[0][1]["seed"] == 7 and calls[0][1]["n_boot"] == 200
    assert first["ci95"] == second["ci95"] and first["ci95"] is not None
    assert first["ci_method"] == "paired cluster bootstrap, percentile, cluster=group_id, B=200"
    low, high = first["ci95"]
    assert low <= first["delta"] <= high
    other = rag_stats.paired_group_delta(a, b, n_boot=200, seed=8, exact_max_n=16, n_permutations=100)
    assert other["ci95"] != first["ci95"]  # the seed is really passed through


def test_unpaired_groups_are_counted_and_no_common_groups_is_undefined() -> None:
    out = rag_stats.paired_group_delta(
        {"g1": 1.0, "g2": 0.0, "g3": 0.5},
        {"g1": 0.0, "g2": 0.0, "g4": 0.5},
        n_boot=20, seed=1, exact_max_n=16, n_permutations=20,
    )
    assert out["n_groups"] == 2 and out["n_excluded"] == 2
    empty = rag_stats.paired_group_delta(
        {"g1": 1.0}, {"g2": 1.0}, n_boot=20, seed=1, exact_max_n=16, n_permutations=20
    )
    assert empty["delta"] is None and empty["p_value"] is None
    assert empty["ci95"] is None and empty["reason"] == "no_common_groups"


def test_holm_wilson_mcnemar_delegated(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    real_holm, real_wilson, real_mcnemar = stats.holm_adjust, uncertainty.wilson_interval, stats.mcnemar_exact

    def spy_holm(p_values):
        seen["holm"] = dict(p_values)
        return real_holm(p_values)

    def spy_wilson(successes, n, **kwargs):
        seen["wilson"] = (successes, n)
        return real_wilson(successes, n, **kwargs)

    def spy_mcnemar(b, c):
        seen["mcnemar"] = (b, c)
        return real_mcnemar(b, c)

    monkeypatch.setattr(stats, "holm_adjust", spy_holm)
    monkeypatch.setattr(uncertainty, "wilson_interval", spy_wilson)
    monkeypatch.setattr(stats, "mcnemar_exact", spy_mcnemar)

    adjusted = rag_stats.holm_family({"R3-R1": 0.01, "R3-R2": 0.04, "R1-R2": None})
    assert seen["holm"] == {"R3-R1": 0.01, "R3-R2": 0.04, "R1-R2": None}
    assert adjusted == {"R3-R1": pytest.approx(0.02), "R3-R2": pytest.approx(0.04), "R1-R2": None}

    interval, reason = rag_stats.wilson95(0, 150)
    assert seen["wilson"] == (0, 150) and reason is None
    assert interval[0] == 0.0 and interval[1] == pytest.approx(0.02497, abs=1e-5)
    assert rag_stats.wilson95(0, 0) == (None, "n = 0")

    pairs = [(True, False)] * 6 + [(False, True)] * 1 + [(True, True)] * 4 + [(False, False)] * 2
    result = rag_stats.mcnemar_paired(pairs)
    assert seen["mcnemar"] == (6, 1)
    assert result.b == 6 and result.c == 1
    assert result.p_value == pytest.approx(0.125)  # 2 * P(X <= 1 | n = 7, p = 0.5) = 2 * 8/128
    none = rag_stats.mcnemar_paired([(True, True), (False, False)])
    assert none.p_value is None and none.reason is not None


def test_phase5_kwargs_maps_config_names_in_one_place() -> None:
    cfg = {
        "bootstrap_B": 10000,
        "permutation": {"exact_max_groups": 16, "mc_flips": 10000},
        "seeds": {"pool": 1337, "bootstrap": 11, "permutation": 22},
    }
    assert rag_stats.phase5_kwargs(cfg) == {
        "n_boot": 10000,
        "exact_max_n": 16,
        "n_permutations": 10000,
        "seed": 11,
        "permutation_seed": 22,
    }
    with pytest.raises(KeyError):
        rag_stats.phase5_kwargs({"bootstrap_B": 10})


_FORBIDDEN_CALLS = frozenset(
    {"choice", "choices", "permutation", "permutations", "shuffle", "default_rng", "RandomState", "randint", "integers", "sample", "resample"}
)


def test_rag_stats_contains_no_resampling_code() -> None:
    tree = ast.parse(RAG_STATS_SOURCE.read_text(encoding="utf-8"))
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            problems += [a.name for a in node.names if a.name == "random" or a.name.startswith(("random.", "numpy.random"))]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module == "random" or node.module.startswith(("random.", "numpy.random")):
                problems.append(node.module)
            elif node.module == "numpy" and any(a.name == "random" for a in node.names):
                problems.append("numpy.random")
        elif isinstance(node, ast.Attribute) and node.attr == "random":
            problems.append("attribute .random")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in _FORBIDDEN_CALLS:
                problems.append(f"call {name}")
    assert problems == []


def test_ast_check_detects_the_forbidden_forms() -> None:
    """The scan above would fail on each form below, so a green result means something."""
    for bad in (
        "import random",
        "from numpy import random",
        "import numpy.random as r",
        "rng = np.random.default_rng(1)",
        "x = rng.choice(v)",
        "x = np.permutation(v)",
        "random.shuffle(v)",
    ):
        tree = ast.parse(bad)
        hits = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                hits += sum(a.name == "random" or a.name.startswith("numpy.random") for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module == "numpy":
                hits += sum(a.name == "random" for a in node.names)
            elif isinstance(node, ast.Attribute) and node.attr == "random":
                hits += 1
            elif isinstance(node, ast.Call):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                hits += name in _FORBIDDEN_CALLS
        assert hits, bad
