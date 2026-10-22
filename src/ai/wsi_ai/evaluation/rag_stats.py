"""Group aggregation for the Phase 17 RAG comparisons; every inferential statistic is Phase 5's (R-36).

This module only builds per-group scores and hands them over: an item score is averaged to its
``group_id`` first (D-21 and D-27: the unit is the group), and then

* the interval is ``stats.cluster_bootstrap`` (percentile, cluster = ``group_id``),
* the p-value is ``stats.paired_permutation_test`` (exact enumeration up to ``exact_max_n`` groups,
  Monte Carlo with the +1 correction above that),
* the multiplicity correction is ``stats.holm_adjust``,
* the paired binary comparison is ``stats.mcnemar_exact`` and the proportion interval is
  ``uncertainty.wilson_interval``.

There is no resampling code here, and a test parses this file to keep it that way. The functions are
called through their module (``stats.cluster_bootstrap(...)``), so a spy placed on the Phase 5 module
sees every call.

Undefined quantities are ``None`` plus a reason, never 0 (the convention of ``metrics.py``).
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Iterable, Mapping
from typing import Any

import numpy as np

from wsi_ai.evaluation import stats, uncertainty

__all__ = [
    "group_mean_scores",
    "holm_family",
    "mcnemar_paired",
    "paired_group_delta",
    "phase5_kwargs",
    "wilson95",
]


def phase5_kwargs(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Map the eval-rag config names to the Phase 5 parameter names (F-05), in one place.

    ``permutation.exact_max_groups`` becomes ``exact_max_n``, ``permutation.mc_flips`` becomes
    ``n_permutations``, ``bootstrap_B`` becomes ``n_boot``, ``seeds.bootstrap`` becomes ``seed`` and
    ``seeds.permutation`` becomes ``permutation_seed``. The result can be passed to
    :func:`paired_group_delta` as ``**phase5_kwargs(cfg)``. A missing key raises ``KeyError``: there
    is no silent default for a pre-registered number.
    """
    return {
        "n_boot": int(cfg["bootstrap_B"]),
        "exact_max_n": int(cfg["permutation"]["exact_max_groups"]),
        "n_permutations": int(cfg["permutation"]["mc_flips"]),
        "seed": int(cfg["seeds"]["bootstrap"]),
        "permutation_seed": int(cfg["seeds"]["permutation"]),
    }


def group_mean_scores(
    rows: Iterable[Mapping[str, Any]],
    *,
    value_key: str,
    lang: str | None = None,
) -> tuple[dict[str, float], int]:
    """Average item scores per ``group_id``; return ``(group_id -> mean, n_excluded)``.

    ``rows`` are mappings with ``group_id``, ``lang`` and ``value_key``. With ``lang`` given only the
    items of that language are used (the language split is not an exclusion); with ``lang=None`` the
    groups are pooled over languages. An item whose value is ``None`` or not finite is excluded and
    counted in ``n_excluded``; a group that has no defined item does not appear in the result.
    """
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    excluded = 0
    for row in rows:
        if lang is not None and row.get("lang") != lang:
            continue
        value = row.get(value_key)
        if value is None or not math.isfinite(float(value)):
            excluded += 1
            continue
        group_id = row["group_id"]
        sums[group_id] = sums.get(group_id, 0.0) + float(value)
        counts[group_id] = counts.get(group_id, 0) + 1
    return {g: sums[g] / counts[g] for g in sorted(sums)}, excluded


def paired_group_delta(
    a_by_group: Mapping[str, float],
    b_by_group: Mapping[str, float],
    *,
    n_boot: int,
    seed: int,
    exact_max_n: int,
    n_permutations: int,
    confidence: float = 0.95,
    permutation_seed: int | None = None,
) -> dict[str, Any]:
    """Paired difference ``a - b`` over the groups both systems scored, with Phase 5 CI and p-value.

    ``a_by_group`` and ``b_by_group`` are already group means (see :func:`group_mean_scores`), so n is
    the number of groups and never the number of items. Groups present on one side only are not
    compared and are counted in ``n_excluded``. The interval is a percentile cluster bootstrap with
    one cluster per ``group_id``; the p-value is the two-sided paired permutation test. The CI key is
    ``ci95`` for the default confidence (``ci<percent>`` otherwise). ``permutation_seed`` defaults to
    ``seed``.
    """
    common = sorted(set(a_by_group) & set(b_by_group))
    n_excluded = len(set(a_by_group) ^ set(b_by_group))
    ci_key = f"ci{round(float(confidence) * 100)}"
    ci_method = f"paired cluster bootstrap, percentile, cluster=group_id, B={n_boot}"
    if not common:
        return {
            "delta": None,
            ci_key: None,
            "ci_method": ci_method,
            "p_value": None,
            "p_method": None,
            "n_groups": 0,
            "n_excluded": n_excluded,
            "reason": "no_common_groups",
        }

    a_vec = np.asarray([a_by_group[g] for g in common], dtype=np.float64)
    b_vec = np.asarray([b_by_group[g] for g in common], dtype=np.float64)
    d = a_vec - b_vec

    boot = stats.cluster_bootstrap(
        lambda idx: float(d[idx].mean()),
        common,
        n_boot=n_boot,
        seed=seed,
        confidence=confidence,
    )
    perm = stats.paired_permutation_test(
        a_vec,
        b_vec,
        alternative="two-sided",
        exact_max_n=exact_max_n,
        n_permutations=n_permutations,
        seed=seed if permutation_seed is None else permutation_seed,
    )
    has_ci = boot.ci_low is not None and boot.ci_high is not None
    reasons = [r for r in (boot.reason, perm.reason) if r]
    return {
        "delta": boot.value,
        ci_key: [boot.ci_low, boot.ci_high] if has_ci else None,
        "ci_method": ci_method,
        "p_value": perm.p_value,
        "p_method": perm.method,
        "n_permutations": perm.n_permutations,
        "n_groups": len(common),
        "n_excluded": n_excluded,
        "reason": "; ".join(reasons) if reasons else None,
    }


def holm_family(p_by_name: Mapping[str, float | None]) -> dict[str, float | None]:
    """Holm step-down adjustment of one family of named p-values (Phase 5 ``holm_adjust``)."""
    return stats.holm_adjust(p_by_name)


def wilson95(successes: int, n: int) -> tuple[tuple[float, float] | None, str | None]:
    """95 % Wilson interval of a proportion; ``(None, reason)`` when ``n == 0`` (Phase 5)."""
    return uncertainty.wilson_interval(successes, n)


def mcnemar_paired(pairs: Iterable[tuple[Hashable, Hashable]]) -> stats.McNemarResult:
    """Exact McNemar test on paired correctness flags ``(a_correct, b_correct)`` (Phase 5).

    ``b`` counts the pairs where only the first system is right and ``c`` those where only the second
    is right; the p-value and the reason for ``b + c == 0`` come from ``stats.mcnemar_exact``.
    """
    only_a = 0
    only_b = 0
    for a_correct, b_correct in pairs:
        if a_correct and not b_correct:
            only_a += 1
        elif b_correct and not a_correct:
            only_b += 1
    return stats.mcnemar_exact(only_a, only_b)
