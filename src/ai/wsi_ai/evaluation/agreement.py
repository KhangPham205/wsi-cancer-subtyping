"""Agreement statistics and the pre-registered automatic-evaluator headline rule (Phase 17, D-31).

Cohen's kappa (binary), quadratic-weighted kappa (ordinal 1-5), raw agreement, prevalence, the
confusion matrix and an item-bootstrap interval. The interval is Phase 5's ``stats.cluster_bootstrap``
with one cluster per item (R-36): there is no resampling code here.

Pairs are ``(rater_1_label, rater_2_label)``; the confusion matrix has the first rater in the rows and
the second in the columns. Scalar functions return ``(value | None, reason | None)``: a kappa that is
undefined (no pairs, or both raters constant on one category) is ``None`` plus a reason, never 0. Floats
stay unrounded.

``headline_choice`` is the D-31 rule: an automatic evaluator is the headline for a (metric, language)
pair iff kappa >= 0.60 and n >= 30; otherwise the human-subset rate (with a Wilson CI) is the headline.
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from typing import Any

import numpy as np

from wsi_ai.evaluation import stats

__all__ = [
    "HEADLINE_MIN_KAPPA",
    "HEADLINE_MIN_N",
    "agreement_report",
    "cohen_kappa",
    "headline_choice",
    "quadratic_weighted_kappa",
]

HEADLINE_MIN_KAPPA = 0.60
HEADLINE_MIN_N = 30
ORDINAL_CATEGORIES: tuple[int, ...] = (1, 2, 3, 4, 5)
KAPPA_BOOTSTRAP_B = 2000
KAPPA_BOOTSTRAP_SEED = 1337

Pair = tuple[Hashable, Hashable]


def _sorted_categories(pairs: Sequence[Pair]) -> list[Hashable]:
    seen = {label for pair in pairs for label in pair}
    try:
        return sorted(seen)  # type: ignore[type-var]
    except TypeError:
        return sorted(seen, key=lambda label: (type(label).__name__, str(label)))


def _encode(pairs: Sequence[Pair], categories: Sequence[Hashable]) -> tuple[np.ndarray, np.ndarray]:
    index = {category: i for i, category in enumerate(categories)}
    first = np.empty(len(pairs), dtype=np.int64)
    second = np.empty(len(pairs), dtype=np.int64)
    for row, (a, b) in enumerate(pairs):
        for label in (a, b):
            if label not in index:
                raise ValueError(f"label {label!r} is not a declared category (declared: {list(categories)!r}).")
        first[row] = index[a]
        second[row] = index[b]
    return first, second


def _table(first: np.ndarray, second: np.ndarray, k: int) -> np.ndarray:
    """k x k integer confusion table (rows: rater 1, columns: rater 2)."""
    return np.bincount(first * k + second, minlength=k * k).reshape(k, k).astype(np.int64)


def _kappa_from_table(table: np.ndarray) -> tuple[float | None, str | None]:
    n = int(table.sum())
    if n == 0:
        return None, "no_pairs"
    agree = int(np.trace(table))
    chance = int((table.sum(axis=1) * table.sum(axis=0)).sum())
    denominator = n * n - chance
    if denominator == 0:  # chance agreement is 1: both raters used one and the same category throughout
        return None, "single_category"
    return (n * agree - chance) / denominator, None


def _weighted_kappa_from_table(table: np.ndarray) -> tuple[float | None, str | None]:
    n = int(table.sum())
    if n == 0:
        return None, "no_pairs"
    k = table.shape[0]
    gap = (np.arange(k)[:, None] - np.arange(k)[None, :]) ** 2  # integer squared distances
    observed = int((gap * table).sum())
    expected = int((gap * np.outer(table.sum(axis=1), table.sum(axis=0))).sum())
    if expected == 0:
        return None, "single_category"
    return 1.0 - n * observed / expected, None


def cohen_kappa(
    pairs: Sequence[Pair],
    *,
    categories: Sequence[Hashable] | None = None,
) -> tuple[float | None, str | None]:
    """Cohen's kappa of ``(rater_1, rater_2)`` label pairs.

    ``categories`` defaults to the sorted labels seen; a label outside a declared set raises
    ``ValueError``. An empty input gives ``(None, "no_pairs")`` and chance agreement of 1 (both raters
    on one category throughout) gives ``(None, "single_category")``.
    """
    pairs = list(pairs)
    cats = list(categories) if categories is not None else _sorted_categories(pairs)
    first, second = _encode(pairs, cats)
    return _kappa_from_table(_table(first, second, max(len(cats), 1)))


def quadratic_weighted_kappa(
    pairs: Sequence[Pair],
    *,
    categories: Sequence[int] = ORDINAL_CATEGORIES,
) -> tuple[float | None, str | None]:
    """Quadratic-weighted kappa over ordered ``categories`` (default the 1-5 scale).

    Weights are the squared rank distances, so the scale of the labels does not matter. The reason
    codes are those of :func:`cohen_kappa`.
    """
    pairs = list(pairs)
    cats = list(categories)
    first, second = _encode(pairs, cats)
    return _weighted_kappa_from_table(_table(first, second, max(len(cats), 1)))


def agreement_report(
    pairs: Sequence[Pair],
    *,
    kind: str,
    categories: Sequence[Hashable] | None = None,
    n_boot: int = KAPPA_BOOTSTRAP_B,
    seed: int = KAPPA_BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """One reliability record: kappa, raw agreement, prevalence, confusion, n and an item-bootstrap CI.

    ``kind`` is ``"binary"`` (Cohen's kappa) or ``"ordinal"`` (quadratic-weighted kappa, default scale
    1-5). Prevalence is each category's share of the labels given by each rater. The CI is the
    percentile interval from ``stats.cluster_bootstrap`` over items (one cluster per item, B = ``n_boot``,
    seed ``seed``); it is ``None`` with ``ci_reason`` when kappa is undefined.
    """
    if kind not in ("binary", "ordinal"):
        raise ValueError(f"kind must be 'binary' or 'ordinal', got {kind!r}.")
    pairs = list(pairs)
    if categories is not None:
        cats = list(categories)
    elif kind == "ordinal":
        cats = list(ORDINAL_CATEGORIES)
    else:
        cats = _sorted_categories(pairs)
    first, second = _encode(pairs, cats)
    k = max(len(cats), 1)
    n = len(pairs)
    table = _table(first, second, k)
    kappa_of = _weighted_kappa_from_table if kind == "ordinal" else _kappa_from_table
    kappa, kappa_reason = kappa_of(table)

    row_totals = table.sum(axis=1)
    column_totals = table.sum(axis=0)
    prevalence = {
        category: {
            "rater_1": float(row_totals[i] / n) if n else None,
            "rater_2": float(column_totals[i] / n) if n else None,
        }
        for i, category in enumerate(cats)
    }

    def statistic(idx: np.ndarray) -> float | None:
        return kappa_of(_table(first[idx], second[idx], k))[0]

    boot = stats.cluster_bootstrap(statistic, list(range(n)), n_boot=n_boot, seed=seed)
    has_ci = boot.ci_low is not None and boot.ci_high is not None
    return {
        "kind": kind,
        "n": n,
        "kappa": kappa,
        "kappa_reason": kappa_reason,
        "raw_agreement": float(np.trace(table) / n) if n else None,
        "categories": cats,
        "prevalence": prevalence,
        "confusion": table.tolist(),
        "ci95": [boot.ci_low, boot.ci_high] if has_ci else None,
        "ci_method": f"item bootstrap, percentile, cluster=item, B={n_boot}",
        "ci_reason": boot.reason,
    }


def headline_choice(kappa: float | None, n: int) -> str:
    """D-31: ``"automatic"`` iff kappa is defined, kappa >= 0.60 and n >= 30, else ``"human"``."""
    if kappa is not None and kappa >= HEADLINE_MIN_KAPPA and n >= HEADLINE_MIN_N:
        return "automatic"
    return "human"
