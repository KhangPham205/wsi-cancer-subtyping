"""Statistics library: the single implementation of every interval and test (NumPy; SciPy inside functions).

Conventions (shared with ``metrics.py``):

* scalar functions return ``(value | None, reason | None)``;
* structured results are frozen dataclasses with ``reason: str | None`` and ``to_dict()``;
* an undefined quantity is ``None`` plus a reason, never 0 or 1;
* NumPy is imported at the top, SciPy only inside the functions that need it, and torch never.

This module returns numbers, labels and reasons only. It never phrases a result as a verdict about
which variant is preferred; wording for small-sample reporting belongs to the reporting layer.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

MAX_RESAMPLES = 100_000


def _check_resample_count(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an integer in 1..{MAX_RESAMPLES}, got {value!r}.")
    if not 1 <= int(value) <= MAX_RESAMPLES:
        raise ValueError(f"{name} must be in 1..{MAX_RESAMPLES}, got {value}.")
    return int(value)


def _check_confidence(confidence: float) -> float:
    if not 0.0 < float(confidence) < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}.")
    return float(confidence)


# --------------------------------------------------------------------------------------
# Cluster bootstrap
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BootstrapResult:
    """Percentile cluster-bootstrap summary of one statistic."""

    value: float | None
    ci_low: float | None
    ci_high: float | None
    n_boot: int
    n_undefined: int
    n_clusters: int
    n_samples: int
    seed: int
    method: str = "percentile"
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        has_ci = self.ci_low is not None and self.ci_high is not None
        return {
            "value": self.value,
            "ci95": [self.ci_low, self.ci_high] if has_ci else None,
            "ci_method": self.method,
            "n_clusters": self.n_clusters,
            "n_samples": self.n_samples,
            "undefined_resamples": self.n_undefined,
            "reason": self.reason,
        }


def _sort_key(key: Hashable) -> tuple[str, str]:
    return (str(key), type(key).__name__)


def cluster_bootstrap_indices(
    clusters: Sequence[Hashable],
    *,
    strata: Sequence[Hashable] | None = None,
    n_boot: int = 10000,
    seed: int = 1337,
) -> list[np.ndarray]:
    """Resample whole clusters (with replacement) within strata; return row-index arrays.

    Unique clusters are sorted by ``str(key)`` inside each stratum and strata are processed in sorted
    order, with one ``np.random.default_rng(seed)`` stream, so the result does not depend on the order of
    the input rows. Each replicate draws ``len(stratum clusters)`` clusters per stratum (``rng.integers``)
    and appends each drawn cluster's member rows in ascending index order. A stratum that varies within
    one cluster raises ``ValueError``.
    """
    n_boot = _check_resample_count(n_boot, "n_boot")
    cluster_list = list(clusters)
    n = len(cluster_list)
    if strata is None:
        strata_list: list[Hashable] = [None] * n
    else:
        strata_list = list(strata)
        if len(strata_list) != n:
            raise ValueError(f"strata has length {len(strata_list)} but clusters has length {n}.")
    if n == 0:
        return []

    members: dict[Hashable, list[int]] = {}
    cluster_stratum: dict[Hashable, Hashable] = {}
    for i, (cluster, stratum) in enumerate(zip(cluster_list, strata_list, strict=True)):
        if cluster in cluster_stratum and cluster_stratum[cluster] != stratum:
            raise ValueError(
                f"cluster {cluster!r} spans more than one stratum "
                f"({cluster_stratum[cluster]!r} and {stratum!r}); a stratum must be constant within a cluster."
            )
        cluster_stratum[cluster] = stratum
        members.setdefault(cluster, []).append(i)

    by_stratum: dict[Hashable, list[Hashable]] = {}
    for cluster, stratum in cluster_stratum.items():
        by_stratum.setdefault(stratum, []).append(cluster)
    plan: list[list[np.ndarray]] = []
    for stratum in sorted(by_stratum, key=_sort_key):
        ordered = sorted(by_stratum[stratum], key=_sort_key)
        plan.append([np.asarray(sorted(members[c]), dtype=np.int64) for c in ordered])

    rng = np.random.default_rng(seed)
    replicates: list[np.ndarray] = []
    for _ in range(n_boot):
        parts: list[np.ndarray] = []
        for stratum_members in plan:
            draws = rng.integers(0, len(stratum_members), size=len(stratum_members))
            parts.extend(stratum_members[j] for j in draws)
        replicates.append(np.concatenate(parts))
    return replicates


def cluster_bootstrap(
    statistic: Callable[[np.ndarray], float | None],
    clusters: Sequence[Hashable],
    *,
    strata: Sequence[Hashable] | None = None,
    n_boot: int = 10000,
    seed: int = 1337,
    confidence: float = 0.95,
) -> BootstrapResult:
    """Percentile CI of ``statistic(row_indices)`` under a cluster bootstrap.

    ``value`` is the statistic on all rows. A replicate whose statistic is ``None`` or non-finite is an
    undefined resample: it is counted in ``n_undefined`` and excluded from the percentile interval.
    """
    n_boot = _check_resample_count(n_boot, "n_boot")
    confidence = _check_confidence(confidence)
    cluster_list = list(clusters)
    n = len(cluster_list)
    n_clusters = len(set(cluster_list))
    if n == 0:
        return BootstrapResult(None, None, None, n_boot, 0, 0, 0, seed, reason="no clusters")

    raw = statistic(np.arange(n, dtype=np.int64))
    value = _finite_or_none(raw)
    if value is None:
        return BootstrapResult(
            None, None, None, n_boot, 0, n_clusters, n, seed,
            reason="statistic undefined on the full sample",
        )

    defined: list[float] = []
    n_undefined = 0
    for idx in cluster_bootstrap_indices(cluster_list, strata=strata, n_boot=n_boot, seed=seed):
        replicate = _finite_or_none(statistic(idx))
        if replicate is None:
            n_undefined += 1
        else:
            defined.append(replicate)
    if not defined:
        return BootstrapResult(
            value, None, None, n_boot, n_undefined, n_clusters, n, seed,
            reason="all resamples undefined",
        )
    alpha = 1.0 - confidence
    low, high = np.percentile(np.asarray(defined, dtype=np.float64), [100 * alpha / 2, 100 * (1 - alpha / 2)])
    reason = f"{n_undefined} of {n_boot} resamples undefined" if n_undefined else None
    return BootstrapResult(value, float(low), float(high), n_boot, n_undefined, n_clusters, n, seed, reason=reason)


def _finite_or_none(x: Any) -> float | None:
    if x is None:
        return None
    x = float(x)
    return x if np.isfinite(x) else None
